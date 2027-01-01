"""Read-only order → dispatch → delivery reconciliation for selected workbooks."""
from decimal import Decimal, InvalidOperation
import math
from pathlib import Path

from openpyxl import load_workbook


_MAX_WORKBOOKS = 6
_MAX_ROWS = 100_000
_MAX_DETAILS = 1_000
_MAX_COLUMNS = 512
_DEFAULT_DELIVERED_STATUSES = {
    "delivered", "delivered successfully", "completed", "complete",
}
_DEFAULT_CANCELLED_DISPATCH_STATUSES = {
    "cancelled", "canceled", "void", "failed", "rejected",
}


def _paths(sources):
    if not isinstance(sources, (list, tuple)) or not 3 <= len(sources) <= _MAX_WORKBOOKS:
        raise ValueError("Select 3 to 6 Excel workbooks for the three fulfillment stages.")
    result = []
    identities = set()
    for source in sources:
        path = Path(source).expanduser().resolve()
        if path.suffix.casefold() not in {".xlsx", ".xlsm"}:
            raise ValueError("Only .xlsx and .xlsm workbooks are supported.")
        if not path.is_file():
            raise FileNotFoundError(f"Workbook not found: {path}")
        identity = str(path).casefold()
        if identity in identities:
            raise ValueError("The same workbook cannot be selected more than once.")
        identities.add(identity)
        result.append(path)
    return result


def _index(value, count, label):
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < count:
        raise ValueError(f"{label} file index is out of range.")
    return value


def _column_name(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Provide an exact {label} column header.")
    return value.strip()


def _read_unique_rows(path, sheet_name, key_column, value_columns, max_rows, role):
    if not isinstance(sheet_name, str) or not sheet_name.strip():
        raise ValueError(f"Provide an exact {role} worksheet name.")
    requested = [_column_name(key_column, f"{role} key")]
    requested.extend(_column_name(name, f"{role} data") for name in value_columns)
    if len(set(requested)) != len(requested):
        raise ValueError(f"{role} column headers must be distinct.")

    workbook = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    try:
        if sheet_name not in workbook.sheetnames:
            raise KeyError(f"Worksheet {sheet_name!r} does not exist in {path.name}.")
        worksheet = workbook[sheet_name]
        if worksheet.max_row is not None and worksheet.max_row - 1 > max_rows:
            raise ValueError(f"{path.name} exceeds the {max_rows} data row limit.")
        if worksheet.max_column is not None and worksheet.max_column > _MAX_COLUMNS:
            raise ValueError(f"{path.name} exceeds the {_MAX_COLUMNS} column limit.")
        rows = worksheet.iter_rows(values_only=True)
        try:
            header_values = next(rows)
        except StopIteration:
            raise ValueError(f"{path.name} has no header row.") from None
        headers = [str(value).strip() if value is not None else "" for value in header_values]
        if any(not header for header in headers):
            raise ValueError(f"{path.name} has a blank column header.")
        folded = [header.casefold() for header in headers]
        if len(set(folded)) != len(folded):
            raise ValueError(f"{path.name} column headers must be unique.")
        missing = [name for name in requested if name not in headers]
        if missing:
            raise ValueError(
                f"Unknown column(s) in {path.name}: " + ", ".join(missing)
            )
        positions = {name: headers.index(name) for name in requested}
        records = {}
        duplicate_keys = set()
        blank_key_count = 0
        blank_rows = 0
        row_count = 0
        for row_number, row in enumerate(rows, start=2):
            if row_number - 1 > max_rows:
                raise ValueError(f"{path.name} exceeds the {max_rows} data row limit.")
            if all(value is None for value in row):
                blank_rows += 1
                continue
            row_count += 1
            raw_key = row[positions[requested[0]]] if positions[requested[0]] < len(row) else None
            key = raw_key.strip() if isinstance(raw_key, str) else raw_key
            if key is None or (isinstance(key, str) and not key):
                blank_key_count += 1
                continue
            try:
                hash(key)
            except TypeError:
                key = str(key)
            item = {"key": key, "source_row": row_number}
            for name in requested[1:]:
                index = positions[name]
                item[name] = row[index] if index < len(row) else None
            if key in records:
                duplicate_keys.add(key)
            elif key not in duplicate_keys:
                records[key] = item
        return {
            "records": records,
            "duplicate_keys": duplicate_keys,
            "duplicate_count": len(duplicate_keys),
            "blank_key_count": blank_key_count,
            "blank_rows": blank_rows,
            "row_count": row_count,
            "file_name": path.name,
        }
    finally:
        workbook.close()


def _quantity(value):
    if isinstance(value, bool) or value is None:
        return None
    if not isinstance(value, (int, float, Decimal)):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite() or number < 0:
        return None
    try:
        as_float = float(number)
    except (OverflowError, ValueError):
        return None
    return number if math.isfinite(as_float) else None


def _number(value):
    if value is None:
        return None
    return float(value)


def _status(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def reconcile_fulfillment_flow(
    sources, *,
    orders_file_index=0, dispatch_file_index=1, delivery_file_index=2,
    orders_sheet, orders_key_column, orders_quantity_column,
    dispatch_sheet, dispatch_order_column, dispatch_awb_column,
    dispatch_quantity_column, dispatch_status_column,
    delivery_sheet, delivery_awb_column, delivery_quantity_column,
    delivery_status_column, tolerance=0, max_rows=_MAX_ROWS,
):
    """Match one row per order and one row per AWB through three fulfillment files.

    Duplicate keys are excluded from matching. Quantity formulas are never
    evaluated. The function only reads source workbooks and returns bounded
    details with complete aggregate counts.
    """
    paths = _paths(sources)
    if (isinstance(max_rows, bool) or not isinstance(max_rows, int)
            or not 1 <= max_rows <= _MAX_ROWS):
        raise ValueError("The row limit must be between 1 and 100000.")
    if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float, Decimal)):
        raise ValueError("tolerance must be a finite non-negative number.")
    try:
        tolerance_value = Decimal(str(tolerance))
    except (InvalidOperation, ValueError):
        raise ValueError("Invalid tolerance: must be a finite non-negative number.") from None
    if (not tolerance_value.is_finite() or tolerance_value < 0
            or not math.isfinite(float(tolerance_value))):
        raise ValueError("Invalid tolerance: must be a finite non-negative number.")

    indices = {
        "orders": _index(orders_file_index, len(paths), "Orders"),
        "dispatch": _index(dispatch_file_index, len(paths), "Dispatch"),
        "delivery": _index(delivery_file_index, len(paths), "Delivery"),
    }
    if len(set(indices.values())) != 3:
        raise ValueError("Orders, dispatch and delivery file indices must be distinct.")

    orders = _read_unique_rows(
        paths[indices["orders"]], orders_sheet, orders_key_column,
        [orders_quantity_column], max_rows, "orders",
    )
    dispatch = _read_unique_rows(
        paths[indices["dispatch"]], dispatch_sheet, dispatch_order_column,
        [dispatch_awb_column, dispatch_quantity_column, dispatch_status_column],
        max_rows, "dispatch",
    )
    delivery = _read_unique_rows(
        paths[indices["delivery"]], delivery_sheet, delivery_awb_column,
        [delivery_quantity_column, delivery_status_column], max_rows, "delivery",
    )

    order_qty_name = orders_quantity_column.strip()
    dispatch_qty_name = dispatch_quantity_column.strip()
    dispatch_awb_name = dispatch_awb_column.strip()
    dispatch_status_name = dispatch_status_column.strip()
    delivery_qty_name = delivery_quantity_column.strip()
    delivery_status_name = delivery_status_column.strip()

    dispatch_awb_counts = {}
    blank_dispatch_awb_count = 0
    for dispatch_order_id, dispatch_item in dispatch["records"].items():
        if dispatch_order_id in dispatch["duplicate_keys"]:
            continue
        dispatch_awb = dispatch_item.get(dispatch_awb_name)
        if isinstance(dispatch_awb, str):
            dispatch_awb = dispatch_awb.strip() or None
        if dispatch_awb is None:
            blank_dispatch_awb_count += 1
        else:
            dispatch_awb_counts[dispatch_awb] = dispatch_awb_counts.get(dispatch_awb, 0) + 1
    duplicate_dispatch_awbs = {
        awb for awb, count in dispatch_awb_counts.items() if count > 1
    }

    detail = []
    totals = {
        "pending_dispatch_count": 0,
        "not_delivered_count": 0,
        "delivered_order_count": 0,
        "dispatch_quantity_mismatch_count": 0,
        "delivery_quantity_mismatch_count": 0,
        "quantity_mismatch_count": 0,
        "invalid_order_quantity_count": 0,
        "invalid_dispatch_quantity_count": 0,
        "invalid_delivery_quantity_count": 0,
        "data_exception_count": 0,
        "delivery_exception_count": 0,
        "dispatch_exception_count": 0,
        "dispatched_order_count": 0,
    }
    for order_id, order in orders["records"].items():
        order_duplicate = order_id in orders["duplicate_keys"]
        dispatch_duplicate = order_id in dispatch["duplicate_keys"]
        dispatch_row = (
            None if order_duplicate or dispatch_duplicate
            else dispatch["records"].get(order_id)
        )
        awb = dispatch_row.get(dispatch_awb_name) if dispatch_row else None
        if isinstance(awb, str):
            awb = awb.strip() or None
        blank_dispatch_awb = dispatch_row is not None and awb is None
        dispatch_awb_duplicate = awb in duplicate_dispatch_awbs if awb is not None else False
        delivery_duplicate = awb in delivery["duplicate_keys"] if awb is not None else False
        dispatch_status = _status(dispatch_row.get(dispatch_status_name)) if dispatch_row else None
        dispatch_cancelled = (
            dispatch_status is not None
            and dispatch_status.casefold() in _DEFAULT_CANCELLED_DISPATCH_STATUSES
        )
        delivery_row = (
            None if blank_dispatch_awb or dispatch_awb_duplicate
            or delivery_duplicate or dispatch_cancelled
            else delivery["records"].get(awb) if awb is not None else None
        )
        if dispatch_row is not None and not dispatch_cancelled:
            totals["dispatched_order_count"] += 1

        ordered = _quantity(order.get(order_qty_name))
        dispatched = _quantity(dispatch_row.get(dispatch_qty_name)) if dispatch_row else None
        delivered = _quantity(delivery_row.get(delivery_qty_name)) if delivery_row else None
        invalid_order = ordered is None
        invalid_dispatch = dispatch_row is not None and dispatched is None
        invalid_delivery = delivery_row is not None and delivered is None
        if invalid_order:
            totals["invalid_order_quantity_count"] += 1
        if invalid_dispatch:
            totals["invalid_dispatch_quantity_count"] += 1
        if invalid_delivery:
            totals["invalid_delivery_quantity_count"] += 1

        dispatch_variance = dispatched - ordered if ordered is not None and dispatched is not None else None
        delivery_variance = delivered - dispatched if delivered is not None and dispatched is not None else None
        dispatch_mismatch = dispatch_variance is not None and abs(dispatch_variance) > tolerance_value
        delivery_mismatch = delivery_variance is not None and abs(delivery_variance) > tolerance_value
        if dispatch_mismatch:
            totals["dispatch_quantity_mismatch_count"] += 1
        if delivery_mismatch:
            totals["delivery_quantity_mismatch_count"] += 1
        quantity_mismatch = dispatch_mismatch or delivery_mismatch
        if quantity_mismatch:
            totals["quantity_mismatch_count"] += 1

        delivery_status = _status(delivery_row.get(delivery_status_name)) if delivery_row else None
        is_delivered = (
            delivery_status is not None
            and delivery_status.casefold() in _DEFAULT_DELIVERED_STATUSES
        )
        data_exception = (
            order_duplicate or dispatch_duplicate or dispatch_awb_duplicate
            or blank_dispatch_awb or delivery_duplicate
            or invalid_order or invalid_dispatch or invalid_delivery
        )
        if data_exception:
            status = "DATA_EXCEPTION"
            totals["data_exception_count"] += 1
        elif dispatch_cancelled:
            status = "DISPATCH_EXCEPTION"
            totals["dispatch_exception_count"] += 1
        elif dispatch_row is None:
            status = "PENDING_DISPATCH"
            totals["pending_dispatch_count"] += 1
        elif delivery_row is None:
            status = "IN_TRANSIT_OR_NOT_DELIVERED"
            totals["not_delivered_count"] += 1
        elif is_delivered:
            status = "DELIVERED"
            totals["delivered_order_count"] += 1
        else:
            status = "DELIVERY_EXCEPTION"
            totals["not_delivered_count"] += 1
            totals["delivery_exception_count"] += 1

        item = {
            "order_id": order_id,
            "awb": awb,
            "ordered_quantity": _number(ordered),
            "dispatched_quantity": _number(dispatched),
            "delivered_quantity": _number(delivered),
            "dispatch_status": dispatch_status,
            "delivery_status": delivery_status,
            "dispatch_quantity_variance": _number(dispatch_variance),
            "delivery_quantity_variance": _number(delivery_variance),
            "dispatch_quantity_mismatch": bool(dispatch_mismatch),
            "delivery_quantity_mismatch": bool(delivery_mismatch),
            "duplicate_order_key": order_duplicate,
            "duplicate_dispatch_order": dispatch_duplicate,
            "duplicate_dispatch_awb": dispatch_awb_duplicate,
            "blank_dispatch_awb": blank_dispatch_awb,
            "duplicate_delivery_awb": delivery_duplicate,
            "status": status,
        }
        if len(detail) < _MAX_DETAILS:
            detail.append(item)

    return {
        "selected_file_count": len(paths),
        "selected_files": [path.name for path in paths],
        "role_files": {
            role: paths[index].name for role, index in indices.items()
        },
        "order_count": orders["row_count"],
        "dispatched_order_count": totals["dispatched_order_count"],
        "dispatch_exception_count": totals["dispatch_exception_count"],
        "delivered_order_count": totals["delivered_order_count"],
        "pending_dispatch_count": totals["pending_dispatch_count"],
        "not_delivered_count": totals["not_delivered_count"],
        "delivery_exception_count": totals["delivery_exception_count"],
        "dispatch_quantity_mismatch_count": totals["dispatch_quantity_mismatch_count"],
        "delivery_quantity_mismatch_count": totals["delivery_quantity_mismatch_count"],
        "quantity_mismatch_count": totals["quantity_mismatch_count"],
        "duplicate_order_key_count": orders["duplicate_count"],
        "duplicate_dispatch_order_count": dispatch["duplicate_count"],
        "duplicate_delivery_awb_count": delivery["duplicate_count"],
        "duplicate_dispatch_awb_count": len(duplicate_dispatch_awbs),
        "blank_order_key_count": orders["blank_key_count"],
        "blank_dispatch_order_count": dispatch["blank_key_count"],
        "blank_dispatch_awb_count": blank_dispatch_awb_count,
        "blank_delivery_awb_count": delivery["blank_key_count"],
        "dispatch_row_count": dispatch["row_count"],
        "delivery_row_count": delivery["row_count"],
        "invalid_order_quantity_count": totals["invalid_order_quantity_count"],
        "invalid_dispatch_quantity_count": totals["invalid_dispatch_quantity_count"],
        "invalid_delivery_quantity_count": totals["invalid_delivery_quantity_count"],
        "data_exception_count": totals["data_exception_count"],
        "tolerance": float(tolerance_value),
        "records": detail,
        "records_truncated": len(orders["records"]) > len(detail),
        "source_files_unchanged": True,
        "read_only": True,
        "max_rows_per_file": max_rows,
        "note": (
            "Assumes one row per order in Orders and Dispatch, and one row per AWB in Delivery. "
            "Split shipments, multi-line orders or repeated AWBs must be aggregated to the "
            "same order/shipment grain before reconciliation. Duplicate keys are excluded, "
            "formula quantities are not evaluated, and source files are never modified."
        ),
    }



def create_fulfillment_mis_report(sources, **options):
    """Create a separate, collision-safe XLSX MIS report; never alter source files."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    paths = _paths(sources)
    result = reconcile_fulfillment_flow(paths, **options)
    orders_index = options.get("orders_file_index", 0)
    target_dir = paths[orders_index].parent
    stem = paths[orders_index].stem
    base = target_dir / f"{stem}_Fulfillment_MIS.xlsx"
    output = base
    suffix = 2
    while True:
        try:
            handle = output.open("xb")
            break
        except FileExistsError:
            output = target_dir / f"{stem}_Fulfillment_MIS ({suffix}).xlsx"
            suffix += 1

    workbook = Workbook()
    try:
        summary = workbook.active
        summary.title = "Summary"
        details = workbook.create_sheet("Order Details")
        quality = workbook.create_sheet("Data Quality")

        def append_literal(sheet, values):
            sheet.append([None] * len(values))
            row_number = sheet.max_row
            for column_number, value in enumerate(values, start=1):
                if isinstance(value, str):
                    value = ILLEGAL_CHARACTERS_RE.sub("", value)
                cell = sheet.cell(row=row_number, column=column_number, value=value)
                if isinstance(value, str):
                    cell.data_type = "s"

        def style_sheet(sheet):
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions
            for cell in sheet[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="26364A")
                cell.alignment = Alignment(vertical="center")
            for column_cells in sheet.columns:
                width = min(max(
                    max((len(str(cell.value)) for cell in column_cells if cell.value is not None), default=10) + 2,
                    12,
                ), 42)
                sheet.column_dimensions[column_cells[0].column_letter].width = width

        append_literal(summary, ["Metric", "Value"])
        summary_rows = [
            ("Orders file", result["role_files"]["orders"]),
            ("Dispatch file", result["role_files"]["dispatch"]),
            ("Delivery file", result["role_files"]["delivery"]),
            ("Order rows", result["order_count"]),
            ("Dispatched orders matched", result["dispatched_order_count"]),
            ("Delivered orders", result["delivered_order_count"]),
            ("Pending dispatch", result["pending_dispatch_count"]),
            ("Not delivered / in transit", result["not_delivered_count"]),
            ("Delivery exceptions", result["delivery_exception_count"]),
            ("Dispatch quantity mismatches", result["dispatch_quantity_mismatch_count"]),
            ("Delivery quantity mismatches", result["delivery_quantity_mismatch_count"]),
            ("Total quantity mismatches", result["quantity_mismatch_count"]),
            ("Data exceptions", result["data_exception_count"]),
            ("Duplicate Order IDs", result["duplicate_order_key_count"]),
            ("Duplicate dispatch Order IDs", result["duplicate_dispatch_order_count"]),
            ("Duplicate dispatch AWBs", result["duplicate_dispatch_awb_count"]),
            ("Duplicate delivery AWBs", result["duplicate_delivery_awb_count"]),
            ("Blank Order IDs", result["blank_order_key_count"]),
            ("Blank dispatch Order IDs", result["blank_dispatch_order_count"]),
            ("Blank dispatch AWBs", result["blank_dispatch_awb_count"]),
            ("Blank delivery AWBs", result["blank_delivery_awb_count"]),
            ("Invalid order quantities", result["invalid_order_quantity_count"]),
            ("Invalid dispatch quantities", result["invalid_dispatch_quantity_count"]),
            ("Invalid delivery quantities", result["invalid_delivery_quantity_count"]),
            ("Quantity tolerance", result["tolerance"]),
            ("Detail sample truncated", result["records_truncated"]),
            ("Read-only source audit", True),
            ("Grain limitation", result["note"]),
        ]
        for row in summary_rows:
            append_literal(summary, list(row))

        detail_headers = [
            "Order ID", "AWB", "Ordered Qty", "Dispatched Qty", "Delivered Qty",
            "Dispatch Status", "Delivery Status", "Dispatch Qty Variance",
            "Delivery Qty Variance", "Dispatch Qty Mismatch", "Delivery Qty Mismatch",
            "Duplicate Order ID", "Duplicate Dispatch Order", "Duplicate Dispatch AWB",
            "Blank Dispatch AWB", "Duplicate Delivery AWB", "Final Status",
        ]
        append_literal(details, detail_headers)
        detail_fields = [
            "order_id", "awb", "ordered_quantity", "dispatched_quantity",
            "delivered_quantity", "dispatch_status", "delivery_status",
            "dispatch_quantity_variance", "delivery_quantity_variance",
            "dispatch_quantity_mismatch", "delivery_quantity_mismatch",
            "duplicate_order_key", "duplicate_dispatch_order", "duplicate_dispatch_awb",
            "blank_dispatch_awb", "duplicate_delivery_awb", "status",
        ]
        for record in result["records"]:
            append_literal(details, [record.get(field) for field in detail_fields])

        append_literal(quality, [
            "Source Role", "File", "Rows", "Duplicate Keys / AWBs",
            "Blank Keys / AWBs", "Invalid Quantities",
        ])
        quality_rows = [
            (
                "Orders", "order_count", "duplicate_order_key_count",
                "blank_order_key_count", "invalid_order_quantity_count",
            ),
            (
                "Dispatch", "dispatch_row_count",
                "duplicate_dispatch_order_count", "blank_dispatch_order_count",
                "invalid_dispatch_quantity_count",
            ),
            (
                "Delivery", "delivery_row_count", "duplicate_delivery_awb_count",
                "blank_delivery_awb_count", "invalid_delivery_quantity_count",
            ),
        ]
        for role, row, duplicate, blank, invalid in quality_rows:
            duplicate_count = result[duplicate]
            blank_count = result[blank]
            if role == "Dispatch":
                duplicate_count += result["duplicate_dispatch_awb_count"]
                blank_count += result["blank_dispatch_awb_count"]
            append_literal(quality, [
                role, result["role_files"][role.casefold()],
                result[row], duplicate_count, blank_count, result[invalid],
            ])
        for sheet in (summary, details, quality):
            style_sheet(sheet)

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
    result["report_sheets"] = ["Summary", "Order Details", "Data Quality"]
    result["report_detail_rows"] = len(result["records"])
    result["report_created_without_overwriting"] = True
    return result
