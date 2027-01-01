"""Read-only date-wise SLA, shipment ageing, courier exception and RTO analytics."""
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill

_MAX_ROWS = 100_000
_MAX_COLUMNS = 512
_MAX_DETAILS = 1_000
_AGE_BUCKETS = (("0-2", 0, 2), ("3-5", 3, 5), ("6-7", 6, 7), ("8+", 8, None))
_RTO_TERMS = ("rto", "return to origin", "returned to origin")
_EXCEPTION_TERMS = (
    "ndr", "exception", "failed", "failure", "lost", "damaged",
    "undelivered", "not delivered", "rto", "return to origin",
    "returned to origin",
)


def _as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value.strip() or value.startswith("="):
        return None
    raw = value.strip()
    try:
        return date.fromisoformat(raw)
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _text(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def _safe_count_limit(value, name, maximum):
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise ValueError(f"{name} must be an integer between 1 and {maximum}.")
    return value


def analyze_fulfillment_operations(
    source,
    *,
    sheet,
    order_id_column,
    awb_column,
    courier_column,
    order_date_column,
    sla_due_column,
    dispatch_date_column,
    delivered_date_column,
    status_column,
    as_of_date,
    max_rows=_MAX_ROWS,
):
    """Analyze one shipment register without changing it or recalculating formulas."""
    path = Path(source).expanduser()
    if not path.is_file() or path.suffix.casefold() not in {".xlsx", ".xlsm"}:
        raise ValueError("Select an existing .xlsx or .xlsm shipment workbook.")
    if not isinstance(sheet, str) or not sheet.strip():
        raise ValueError("Worksheet name is required.")
    columns = {
        "order_id": order_id_column, "awb": awb_column, "courier": courier_column,
        "order_date": order_date_column, "sla_due": sla_due_column,
        "dispatch_date": dispatch_date_column, "delivered_date": delivered_date_column,
        "status": status_column,
    }
    if any(not isinstance(value, str) or not value.strip() for value in columns.values()):
        raise ValueError("All eight exact column headers are required.")
    if len({value.strip() for value in columns.values()}) != len(columns):
        raise ValueError("Each selected column header must be distinct.")
    limit = _safe_count_limit(max_rows, "max_rows", _MAX_ROWS)
    cutoff = _as_date(as_of_date)
    if cutoff is None:
        raise ValueError("as_of_date must be a valid date (YYYY-MM-DD or date value).")

    workbook = load_workbook(path, read_only=True, data_only=False)
    try:
        if sheet not in workbook.sheetnames:
            raise ValueError(f"Worksheet not found: {sheet}")
        worksheet = workbook[sheet]
        header_cells = next(worksheet.iter_rows(min_row=1, max_row=1), ())
        headers = [_text(cell.value) for cell in header_cells]
        if len(headers) > _MAX_COLUMNS:
            raise ValueError(f"Worksheet exceeds the {_MAX_COLUMNS}-column limit.")
        populated_headers = [header for header in headers if header]
        if len(populated_headers) != len(set(populated_headers)):
            raise ValueError("Worksheet contains duplicate column headers.")
        missing = [name for name in columns.values() if name.strip() not in headers]
        if missing:
            raise ValueError("Missing required column headers: " + ", ".join(missing))
        indices = {key: headers.index(value.strip()) for key, value in columns.items()}
        records = []
        order_counts = Counter()
        awb_counts = Counter()
        daily = defaultdict(lambda: {
            "date": None, "orders": 0, "delivered": 0, "sla_breaches": 0,
            "rto": 0, "exceptions": 0,
        })
        couriers = defaultdict(lambda: {
            "courier": None, "shipments": 0, "exceptions": 0, "rto": 0,
            "sla_breaches": 0, "delivered": 0,
        })
        aging = Counter()
        aging_rto = Counter()
        aging_breaches = Counter()
        totals = {
            "delivered_count": 0, "sla_breach_count": 0, "rto_count": 0,
            "exception_count": 0, "open_within_sla_count": 0,
            "unknown_sla_count": 0, "invalid_date_count": 0,
            "blank_order_id_count": 0, "blank_awb_count": 0,
        }
        row_count = 0
        for row_number, row in enumerate(
            worksheet.iter_rows(min_row=2, max_col=len(headers)), start=2
        ):
            if not any(cell.value is not None for cell in row):
                continue
            row_count += 1
            if row_count > limit:
                raise ValueError(f"Worksheet exceeds the {limit}-row analysis limit.")
            values = {
                key: row[index].value if index < len(row) else None
                for key, index in indices.items()
            }
            order_id, awb = _text(values["order_id"]), _text(values["awb"])
            courier = _text(values["courier"]) or "Unspecified"
            status = _text(values["status"])
            normalized_status = status.casefold()
            if order_id:
                order_counts[order_id] += 1
            else:
                totals["blank_order_id_count"] += 1
            if awb:
                awb_counts[awb] += 1
            else:
                totals["blank_awb_count"] += 1

            parsed_dates = {}
            for field in ("order_date", "sla_due", "dispatch_date", "delivered_date"):
                raw = values[field]
                parsed = _as_date(raw)
                parsed_dates[field] = parsed
                if raw not in (None, "") and parsed is None:
                    totals["invalid_date_count"] += 1
            order_date = parsed_dates["order_date"]
            due_date = parsed_dates["sla_due"]
            dispatch_date = parsed_dates["dispatch_date"]
            delivered_date = parsed_dates["delivered_date"]
            date_exception = any(
                values[field] not in (None, "") and parsed_dates[field] is None
                for field in ("order_date", "sla_due", "dispatch_date", "delivered_date")
            )
            date_sequence_exception = bool(
                (order_date and order_date > cutoff)
                or (dispatch_date and dispatch_date > cutoff)
                or (delivered_date and delivered_date > cutoff)
                or (order_date and due_date and due_date < order_date)
                or (order_date and dispatch_date and dispatch_date < order_date)
                or (dispatch_date and delivered_date and delivered_date < dispatch_date)
            )
            if date_sequence_exception:
                date_exception = True
                totals["invalid_date_count"] += 1

            is_rto = any(term in normalized_status for term in _RTO_TERMS)
            is_exception = any(term in normalized_status for term in _EXCEPTION_TERMS)
            if due_date is None or date_exception:
                sla_status = "UNKNOWN"
            else:
                completion_date = delivered_date if delivered_date and not is_rto else cutoff
                sla_status = "BREACHED" if completion_date > due_date else (
                    "ON_TIME" if delivered_date and not is_rto else "OPEN"
                )
            sla_breached = sla_status == "BREACHED"
            delivered_to_customer = bool(delivered_date) and not is_rto
            if delivered_to_customer:
                totals["delivered_count"] += 1
            if sla_breached:
                totals["sla_breach_count"] += 1
            elif sla_status == "OPEN":
                totals["open_within_sla_count"] += 1
            elif sla_status == "UNKNOWN":
                totals["unknown_sla_count"] += 1
            if is_rto:
                totals["rto_count"] += 1
            if is_exception:
                totals["exception_count"] += 1

            if order_date:
                day = order_date.isoformat()
                daily[day]["date"] = day
                daily[day]["orders"] += 1
                daily[day]["delivered"] += int(delivered_to_customer)
                daily[day]["sla_breaches"] += int(sla_breached)
                daily[day]["rto"] += int(is_rto)
                daily[day]["exceptions"] += int(is_exception)
            courier_row = couriers[courier]
            courier_row["courier"] = courier
            courier_row["shipments"] += 1
            courier_row["exceptions"] += int(is_exception)
            courier_row["rto"] += int(is_rto)
            courier_row["sla_breaches"] += int(sla_breached)
            courier_row["delivered"] += int(delivered_to_customer)

            age_start = dispatch_date or order_date
            age_end = delivered_date or cutoff
            age_days = (age_end - age_start).days if age_start else None
            if age_days is not None and age_days < 0:
                if not date_exception:
                    totals["invalid_date_count"] += 1
                date_exception = True
                age_days = None
            if age_days is not None:
                bucket = next(
                    label for label, lower, upper in _AGE_BUCKETS
                    if age_days >= lower and (upper is None or age_days <= upper)
                )
                aging[bucket] += 1
                aging_rto[bucket] += int(is_rto)
                aging_breaches[bucket] += int(sla_breached)

            record = {
                "source_row": row_number, "order_id": order_id or None,
                "awb": awb or None, "courier": courier, "status": status,
                "order_date": order_date.isoformat() if order_date else None,
                "sla_due_date": due_date.isoformat() if due_date else None,
                "dispatch_date": dispatch_date.isoformat() if dispatch_date else None,
                "delivered_date": delivered_date.isoformat() if delivered_date else None,
                "delivered_to_customer": delivered_to_customer,
                "sla_status": sla_status, "sla_breached": sla_breached,
                "age_days": age_days, "age_bucket": bucket if age_days is not None else None,
                "is_rto": is_rto, "is_exception": is_exception,
                "date_exception": date_exception,
            }
            records.append(record)

        duplicate_order_ids = {key for key, count in order_counts.items() if count > 1}
        duplicate_awbs = {key for key, count in awb_counts.items() if count > 1}
        for record in records:
            record["duplicate_order_id"] = record["order_id"] in duplicate_order_ids if record["order_id"] else False
            record["duplicate_awb"] = record["awb"] in duplicate_awbs if record["awb"] else False

        all_records = records
        return {
            "source_file": path.name, "worksheet": sheet, "as_of_date": cutoff.isoformat(),
            "total_shipments": row_count, **totals,
            "duplicate_order_id_count": len(duplicate_order_ids),
            "duplicate_awb_count": len(duplicate_awbs),
            "aging_buckets": [
                {
                    "bucket": label, "count": aging.get(label, 0),
                    "rto_count": aging_rto.get(label, 0),
                    "sla_breach_count": aging_breaches.get(label, 0),
                }
                for label, _, _ in _AGE_BUCKETS
            ],
            "daily_sla": [daily[key] for key in sorted(daily)],
            "courier_summary": [couriers[key] for key in sorted(couriers, key=str.casefold)],
            "records": all_records[:_MAX_DETAILS],
            "records_truncated": len(all_records) > _MAX_DETAILS,
            "detail_limit": _MAX_DETAILS,
            "read_only": True,
        }
    finally:
        workbook.close()


def export_fulfillment_operations_dashboard(source, **options):
    """Export the operations analysis to a new five-sheet, collision-safe XLSX."""
    result = analyze_fulfillment_operations(source, **options)
    source_path = Path(source).expanduser()
    base = source_path.with_name(f"{source_path.stem}_Fulfillment_Operations.xlsx")
    output = base
    suffix = 2
    while True:
        try:
            handle = output.open("xb")
            break
        except FileExistsError:
            output = source_path.with_name(
                f"{source_path.stem}_Fulfillment_Operations ({suffix}).xlsx"
            )
            suffix += 1

    workbook = Workbook()
    try:
        summary = workbook.active
        summary.title = "Summary"
        daily = workbook.create_sheet("Daily SLA")
        courier = workbook.create_sheet("Courier Exceptions")
        aging = workbook.create_sheet("Aging & RTO")
        details = workbook.create_sheet("Shipment Details")

        def append_row(target, values):
            row_index = target.max_row + 1
            for column_index, value in enumerate(values, start=1):
                if isinstance(value, str):
                    value = ILLEGAL_CHARACTERS_RE.sub("", value)
                cell = target.cell(row=row_index, column=column_index, value=value)
                if isinstance(value, str):
                    cell.data_type = "s"

        def prepare_sheet(target, headers):
            for index, header in enumerate(headers, start=1):
                target.cell(row=1, column=index, value=header)
            target.freeze_panes = "A2"
            target.auto_filter.ref = target.dimensions
            for cell in target[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="26364A")
                cell.alignment = Alignment(vertical="center")
            for column_cells in target.columns:
                width = min(max(
                    max((len(str(cell.value)) for cell in column_cells if cell.value is not None), default=10) + 2,
                    12,
                ), 42)
                target.column_dimensions[column_cells[0].column_letter].width = width

        prepare_sheet(summary, ["Metric", "Value"])
        summary_rows = [
            ("Source file", result["source_file"]),
            ("Worksheet", result["worksheet"]),
            ("As-of date", result["as_of_date"]),
            ("Total shipments", result["total_shipments"]),
            ("Delivered to customer", result["delivered_count"]),
            ("SLA breaches", result["sla_breach_count"]),
            ("Open within SLA", result["open_within_sla_count"]),
            ("Unknown SLA dates", result["unknown_sla_count"]),
            ("Courier exceptions", result["exception_count"]),
            ("RTO shipments", result["rto_count"]),
            ("Duplicate Order IDs", result["duplicate_order_id_count"]),
            ("Duplicate AWBs", result["duplicate_awb_count"]),
            ("Blank Order IDs", result["blank_order_id_count"]),
            ("Blank AWBs", result["blank_awb_count"]),
            ("Invalid date cells / sequences", result["invalid_date_count"]),
            ("Detail sample truncated", result["records_truncated"]),
            ("Source modified", False),
        ]
        for item in summary_rows:
            append_row(summary, item)

        prepare_sheet(daily, ["Order Date", "Orders", "Delivered", "SLA Breaches", "RTO", "Exceptions"])
        for item in result["daily_sla"]:
            append_row(daily, [item["date"], item["orders"], item["delivered"],
                               item["sla_breaches"], item["rto"], item["exceptions"]])

        prepare_sheet(courier, ["Courier", "Shipments", "Delivered", "SLA Breaches", "Exceptions", "RTO"])
        for item in result["courier_summary"]:
            append_row(courier, [item["courier"], item["shipments"], item["delivered"],
                                 item["sla_breaches"], item["exceptions"], item["rto"]])

        prepare_sheet(aging, ["Age Bucket", "Shipments", "RTO Shipments", "SLA Breaches"])
        for item in result["aging_buckets"]:
            append_row(aging, [
                item["bucket"], item["count"], item["rto_count"],
                item["sla_breach_count"],
            ])

        detail_headers = [
            "Order ID", "AWB", "Courier", "Status", "Order Date", "SLA Due Date",
            "Dispatch Date", "Delivered Date", "Delivered to Customer", "SLA Status", "Age Days",
            "Age Bucket", "RTO", "Exception", "Duplicate Order ID", "Duplicate AWB",
            "Date Exception",
        ]
        prepare_sheet(details, detail_headers)
        fields = [
            "order_id", "awb", "courier", "status", "order_date", "sla_due_date",
            "dispatch_date", "delivered_date", "delivered_to_customer", "sla_status", "age_days",
            "age_bucket", "is_rto", "is_exception", "duplicate_order_id",
            "duplicate_awb", "date_exception",
        ]
        for item in result["records"]:
            append_row(details, [item[field] for field in fields])

        kpi_chart = BarChart()
        kpi_chart.type = "bar"
        kpi_chart.style = 10
        kpi_chart.title = "Fulfillment KPIs"
        kpi_chart.y_axis.title = "Metric"
        kpi_chart.x_axis.title = "Shipments"
        kpi_chart.height = 7
        kpi_chart.width = 14
        kpi_chart.add_data(
            Reference(summary, min_col=2, min_row=5, max_row=11),
            titles_from_data=False,
        )
        kpi_chart.set_categories(Reference(summary, min_col=1, min_row=5, max_row=11))
        summary.add_chart(kpi_chart, "D2")

        if courier.max_row > 1:
            courier_chart = BarChart()
            courier_chart.type = "bar"
            courier_chart.style = 10
            courier_chart.title = "Courier Exceptions"
            courier_chart.y_axis.title = "Courier"
            courier_chart.x_axis.title = "Exceptions"
            courier_chart.height = 7
            courier_chart.width = 14
            courier_chart.add_data(
                Reference(courier, min_col=5, min_row=1, max_row=courier.max_row),
                titles_from_data=True,
            )
            courier_chart.set_categories(
                Reference(courier, min_col=1, min_row=2, max_row=courier.max_row)
            )
            courier.add_chart(courier_chart, "H2")

        for target in (summary, daily, courier, aging, details):
            target.auto_filter.ref = target.dimensions
            for column_cells in target.columns:
                width = min(max(
                    max((len(str(cell.value)) for cell in column_cells if cell.value is not None), default=10) + 2,
                    12,
                ), 42)
                target.column_dimensions[column_cells[0].column_letter].width = width

        with handle:
            workbook.save(handle)
    except Exception:
        try:
            handle.close()
            output.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    finally:
        workbook.close()

    result["report_path"] = str(output)
    result["report_sheets"] = [
        "Summary", "Daily SLA", "Courier Exceptions", "Aging & RTO", "Shipment Details"
    ]
    result["report_created_without_overwriting"] = True
    return result
