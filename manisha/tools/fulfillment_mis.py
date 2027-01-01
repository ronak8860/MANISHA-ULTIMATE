"""Read-only courier performance, period MIS and RTO reason analysis."""
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill

_MAX_ROWS = 100_000
_MAX_COLUMNS = 512
_MAX_DETAILS = 1_000
_RTO_MARKERS = ("rto", "return to origin", "returned to origin")
_EXCEPTION_MARKERS = ("ndr", "exception", "failed", "failure", "lost", "damaged", "undelivered", "not delivered", "rto", "return to origin", "returned to origin")


def _parse_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value.strip() or value.strip().startswith("="):
        return None
    raw = value.strip()
    parsers = (
        date.fromisoformat,
        lambda text: datetime.fromisoformat(text.replace("Z", "+00:00")).date(),
        lambda text: datetime.strptime(text, "%d-%m-%Y").date(),
        lambda text: datetime.strptime(text, "%d/%m/%Y").date(),
        lambda text: datetime.strptime(text, "%Y/%m/%d").date(),
    )
    for parser in parsers:
        try:
            return parser(raw)
        except ValueError:
            continue
    return None


def analyze_courier_mis(
    source, *, sheet, order_id_column, courier_column, order_date_column,
    status_column, rto_reason_column, as_of_date, max_rows=_MAX_ROWS,
):
    """Analyze one shipment register without modifying it or recalculating formulas."""
    path = Path(source).expanduser()
    if not path.is_file() or path.suffix.casefold() not in {".xlsx", ".xlsm"}:
        raise ValueError("Select an existing .xlsx or .xlsm shipment workbook.")
    if not isinstance(sheet, str) or not sheet.strip():
        raise ValueError("An exact worksheet name is required.")
    columns = {
        "order_id": order_id_column, "courier": courier_column,
        "order_date": order_date_column, "status": status_column,
        "rto_reason": rto_reason_column,
    }
    if any(not isinstance(value, str) or not value.strip() for value in columns.values()):
        raise ValueError("All five exact column headers are required.")
    normalized = [value.strip() for value in columns.values()]
    if len(set(normalized)) != len(normalized):
        raise ValueError("Selected column headers must be distinct.")
    if isinstance(max_rows, bool) or not isinstance(max_rows, int) or not 1 <= max_rows <= _MAX_ROWS:
        raise ValueError(f"max_rows must be an integer between 1 and {_MAX_ROWS}.")
    cutoff = _parse_date(as_of_date)
    if cutoff is None:
        raise ValueError("as_of_date must be a valid explicit date.")

    workbook = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    try:
        if sheet not in workbook.sheetnames:
            raise ValueError(f"Worksheet not found: {sheet}")
        worksheet = workbook[sheet]
        header_row = next(worksheet.iter_rows(min_row=1, max_row=1), ())
        headers = [str(cell.value).strip() if cell.value is not None else "" for cell in header_row]
        if len(headers) > _MAX_COLUMNS:
            raise ValueError(f"Worksheet exceeds the {_MAX_COLUMNS}-column limit.")
        nonblank_headers = [header.casefold() for header in headers if header]
        if len(nonblank_headers) != len(set(nonblank_headers)):
            raise ValueError("Worksheet contains duplicate column headers.")
        missing = [value for value in normalized if value not in headers]
        if missing:
            raise ValueError("Missing required column headers: " + ", ".join(missing))
        positions = {key: headers.index(value.strip()) for key, value in columns.items()}

        periods = {name: defaultdict(Counter) for name in ("daily_mis", "weekly_mis", "monthly_mis")}
        courier_metrics = defaultdict(Counter)
        rto_reasons = Counter()
        totals = Counter({
            "total_shipments": 0,
            "delivered_count": 0,
            "rto_count": 0,
            "exception_count": 0,
            "blank_order_id_count": 0,
            "invalid_order_date_count": 0,
        })
        detail_sample = []

        for row_number, row in enumerate(worksheet.iter_rows(min_row=2, max_col=len(headers)), start=2):
            if not any(cell.value is not None for cell in row):
                continue
            totals["total_shipments"] += 1
            if totals["total_shipments"] > max_rows:
                raise ValueError(f"Worksheet exceeds the {max_rows}-row analysis limit.")
            values = {key: row[index].value if index < len(row) else None for key, index in positions.items()}
            order_id = str(values["order_id"]).strip() if values["order_id"] is not None else ""
            courier = str(values["courier"]).strip() if values["courier"] is not None else ""
            courier = courier or "Unspecified"
            status = str(values["status"]).strip() if values["status"] is not None else ""
            status_folded = status.casefold()
            reason = str(values["rto_reason"]).strip() if values["rto_reason"] is not None else ""
            order_date = _parse_date(values["order_date"])
            invalid_date = values["order_date"] not in (None, "") and order_date is None
            future_date = bool(order_date and order_date > cutoff)
            if not order_id:
                totals["blank_order_id_count"] += 1
            if invalid_date or future_date:
                totals["invalid_order_date_count"] += 1

            is_rto = any(marker in status_folded for marker in _RTO_MARKERS)
            is_delivered = (
                "delivered" in status_folded
                and not is_rto
                and not any(marker in status_folded for marker in (
                    "undelivered", "not delivered", "not yet delivered",
                    "delivery failed", "failed delivery",
                ))
            )
            is_exception = any(marker in status_folded for marker in _EXCEPTION_MARKERS)
            if is_rto:
                totals["rto_count"] += 1
                rto_reasons[reason or "Unspecified"] += 1
            if is_delivered:
                totals["delivered_count"] += 1
            if is_exception:
                totals["exception_count"] += 1

            metrics = courier_metrics[courier]
            metrics["shipments"] += 1
            metrics["delivered"] += int(is_delivered)
            metrics["rto"] += int(is_rto)
            metrics["exceptions"] += int(is_exception)

            if order_date and not invalid_date and not future_date:
                iso = order_date.isocalendar()
                for group_name, period_key in (
                    ("daily_mis", order_date.isoformat()),
                    ("weekly_mis", f"{iso.year}-W{iso.week:02d}"),
                    ("monthly_mis", order_date.strftime("%Y-%m")),
                ):
                    period = periods[group_name][period_key]
                    period["orders"] += 1
                    period["delivered"] += int(is_delivered)
                    period["rto"] += int(is_rto)
                    period["exceptions"] += int(is_exception)

            if len(detail_sample) < _MAX_DETAILS:
                detail_sample.append({
                    "source_row": row_number, "order_id": order_id or None,
                    "courier": courier, "order_date": order_date.isoformat() if order_date else None,
                    "status": status, "delivered": is_delivered, "rto": is_rto,
                    "exception": is_exception,
                    "rto_reason": (reason or "Unspecified") if is_rto else None,
                    "date_exception": invalid_date or future_date,
                })

        ranking = []
        for name, metrics in courier_metrics.items():
            count = metrics["shipments"]
            ranking.append({
                "courier": name, **dict(metrics),
                "delivery_rate_pct": round(metrics["delivered"] * 100 / count, 2),
                "rto_rate_pct": round(metrics["rto"] * 100 / count, 2),
                "exception_rate_pct": round(metrics["exceptions"] * 100 / count, 2),
            })
        ranking.sort(key=lambda item: (item["rto_rate_pct"], -item["delivery_rate_pct"], item["courier"].casefold()))
        result = {
            "source_file": path.name, "worksheet": sheet, "as_of_date": cutoff.isoformat(),
            **dict(totals), "courier_ranking": ranking,
            "rto_reasons": [
                {"reason": reason, "count": count}
                for reason, count in sorted(rto_reasons.items(), key=lambda item: (-item[1], item[0].casefold()))
            ],
            "records": detail_sample, "records_truncated": totals["total_shipments"] > len(detail_sample),
            "detail_limit": _MAX_DETAILS, "read_only": True,
        }
        for group_name, grouped in periods.items():
            result[group_name] = [
                {"period": period, **dict(metrics)} for period, metrics in sorted(grouped.items())
            ]
        return result
    finally:
        workbook.close()


def export_courier_mis_report(source, **options):
    """Export a separate collision-safe courier MIS workbook with bounded detail rows."""
    result = analyze_courier_mis(source, **options)
    source_path = Path(source).expanduser()
    output = source_path.with_name(f"{source_path.stem}_Courier_MIS.xlsx")
    suffix = 2
    while True:
        try:
            handle = output.open("xb")
            break
        except FileExistsError:
            output = source_path.with_name(f"{source_path.stem}_Courier_MIS ({suffix}).xlsx")
            suffix += 1

    workbook = Workbook()
    try:
        summary = workbook.active
        summary.title = "Summary"
        daily = workbook.create_sheet("Daily MIS")
        weekly = workbook.create_sheet("Weekly MIS")
        monthly = workbook.create_sheet("Monthly MIS")
        courier = workbook.create_sheet("Courier Ranking")
        reasons = workbook.create_sheet("RTO Reasons")
        details = workbook.create_sheet("Shipment Details")

        def append_literal(sheet_obj, values):
            safe_values = [
                ILLEGAL_CHARACTERS_RE.sub("", value) if isinstance(value, str) else value
                for value in values
            ]
            sheet_obj.append(safe_values)
            for cell in sheet_obj[sheet_obj.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"

        def prepare(sheet_obj, headers, rows):
            append_literal(sheet_obj, headers)
            for row in rows:
                append_literal(sheet_obj, row)
            sheet_obj.freeze_panes = "A2"
            sheet_obj.auto_filter.ref = sheet_obj.dimensions
            for cell in sheet_obj[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="26364A")
                cell.alignment = Alignment(vertical="center")
            for column in sheet_obj.columns:
                width = min(max(max((len(str(cell.value)) for cell in column if cell.value is not None), default=10) + 2, 12), 42)
                sheet_obj.column_dimensions[column[0].column_letter].width = width

        prepare(summary, ["Metric", "Value"], [
            ["Source file", result["source_file"]], ["Worksheet", result["worksheet"]],
            ["As-of date", result["as_of_date"]], ["Total shipments", result["total_shipments"]],
            ["Delivered", result["delivered_count"]], ["RTO shipments", result["rto_count"]],
            ["Exceptions", result["exception_count"]], ["Blank Order IDs", result["blank_order_id_count"]],
            ["Invalid/future order dates", result["invalid_order_date_count"]],
            ["Detail sample truncated", result["records_truncated"]], ["Source modified", False],
        ])
        period_headers = ["Period", "Orders", "Delivered", "RTO", "Exceptions"]
        for sheet_obj, key in ((daily, "daily_mis"), (weekly, "weekly_mis"), (monthly, "monthly_mis")):
            prepare(sheet_obj, period_headers, [
                [item["period"], item["orders"], item["delivered"], item["rto"], item["exceptions"]]
                for item in result[key]
            ])
        prepare(courier, [
            "Courier", "Shipments", "Delivered", "RTO", "Exceptions",
            "Delivery Rate %", "RTO Rate %", "Exception Rate %",
        ], [
            [item["courier"], item["shipments"], item["delivered"], item["rto"], item["exceptions"],
             item["delivery_rate_pct"], item["rto_rate_pct"], item["exception_rate_pct"]]
            for item in result["courier_ranking"]
        ])
        prepare(reasons, ["RTO Reason", "Count"], [
            [item["reason"], item["count"]] for item in result["rto_reasons"]
        ])
        fields = ("source_row", "order_id", "courier", "order_date", "status", "delivered", "rto", "exception", "rto_reason", "date_exception")
        prepare(details, list(fields), [[item.get(field) for field in fields] for item in result["records"]])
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
        "Summary", "Daily MIS", "Weekly MIS", "Monthly MIS",
        "Courier Ranking", "RTO Reasons", "Shipment Details",
    ]
    result["report_created_without_overwriting"] = True
    return result
