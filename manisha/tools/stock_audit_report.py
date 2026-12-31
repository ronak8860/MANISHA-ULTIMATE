"""Export a bounded, literal-safe stock movement audit workbook."""
from datetime import datetime
import os
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


_SUMMARY_FIELDS = (
    ("Workbooks analyzed", "file_count"),
    ("Rows analyzed", "row_count"),
    ("Exact matches", "exact_match_count"),
    ("Within tolerance", "within_tolerance_count"),
    ("Shortage rows", "shortage_count"),
    ("Surplus rows", "surplus_count"),
    ("Variance rows", "variance_count"),
    ("Duplicate SKU rows", "duplicate_sku_count"),
    ("Blank SKU rows", "blank_sku_count"),
    ("Invalid quantity rows", "invalid_quantity_count"),
    ("Blank rows skipped", "blank_rows_skipped"),
    ("Total exception count", "exception_count"),
    ("Tolerance", "tolerance"),
)


def _safe_text(value):
    if value is None:
        return ""
    text = str(value)
    # Excel cells beginning with formula markers are stored as literal strings.
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


def _reserve_output(directory, stem):
    directory = Path(directory).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    for suffix in range(0, 10000):
        name = f"{stem}_Stock_Audit{'' if suffix == 0 else f'_{suffix}'}.xlsx"
        candidate = directory / name
        try:
            descriptor = os.open(candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(descriptor)
            return candidate
        except FileExistsError:
            continue
    raise FileExistsError("Could not allocate a unique stock audit report filename.")


def export_stock_movement_audit_report(result, destination_dir, *, stem="MANISHA"):
    """Write summary, per-workbook and bounded detail sheets without altering sources."""
    if not isinstance(result, dict):
        raise ValueError("A stock movement audit result is required.")
    required_counts = [key for _, key in _SUMMARY_FIELDS if key != "file_count"]
    if any(isinstance(result.get(key), bool) or not isinstance(result.get(key), (int, float))
           for key in required_counts):
        raise ValueError("Stock audit result is missing valid aggregate metrics.")
    summaries = result.get("file_summaries")
    records = result.get("records")
    if not isinstance(summaries, list) or not isinstance(records, list):
        raise ValueError("Stock audit result is missing workbook summaries or detail records.")
    if not isinstance(stem, str) or not stem.strip() or len(stem) > 80:
        raise ValueError("Report filename stem must be 1–80 characters.")
    safe_stem = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in stem.strip()).strip("_")
    if not safe_stem:
        safe_stem = "MANISHA"

    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    summary.append(["MANISHA Stock Movement Audit", "Value"])
    summary.append(["Generated (UTC)", datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")])
    summary.append(["Formula", result.get("formula", "Expected Closing = Opening + Inward - Outward")])
    summary.append(["Variance definition", result.get("variance_definition", "Actual Closing - Expected Closing")])
    summary.append(["Source workbooks", _safe_text(", ".join(str(name) for name in result.get("files", [])))])
    summary.append(["Worksheet", _safe_text(result.get("sheet", ""))])
    summary.append(["SKU column", _safe_text(result.get("sku_column", ""))])
    summary.append(["Tolerance", result.get("tolerance", 0)])
    summary.append([])
    summary.append(["Metric", "Value"])
    for label, key in _SUMMARY_FIELDS:
        value = len(summaries) if key == "file_count" else result[key]
        summary.append([label, value])
    summary.append([])
    summary.append(["Review note", "Shortage/surplus are arithmetic variances, not proof of physical loss. Verify source transactions before posting adjustments."])
    summary.append(["Detail coverage", "Aggregate metrics cover all scanned rows; detail sheet contains the returned bounded sample only."])
    summary.append(["Source safety", "Source workbooks were read-only and are not modified by this report."])

    by_file = workbook.create_sheet("Workbook Summary")
    by_file.append(["Source workbook", "Rows", "Exact matches", "Within tolerance", "Shortages", "Surpluses", "Variances", "Duplicate SKUs", "Blank SKUs", "Invalid quantities", "Blank rows skipped"])
    for item in summaries:
        by_file.append([
            _safe_text(item.get("file_name")), item.get("row_count", 0),
            item.get("exact_match_count", 0), item.get("within_tolerance_count", 0),
            item.get("shortage_count", 0), item.get("surplus_count", 0),
            item.get("variance_count", 0), item.get("duplicate_sku_count", 0),
            item.get("blank_sku_count", 0), item.get("invalid_quantity_count", 0),
            item.get("blank_rows_skipped", 0),
        ])

    details = workbook.create_sheet("Stock Details")
    headers = ["Source workbook", "Source row", "SKU", "Duplicate SKU", "Opening", "Inward", "Outward", "Actual closing", "Expected closing", "Variance", "Status"]
    details.append(headers)
    for item in records:
        details.append([
            _safe_text(item.get("file_name")), item.get("source_row"),
            _safe_text(item.get("sku")), bool(item.get("duplicate_sku")),
            item.get("opening"), item.get("inward"), item.get("outward"),
            item.get("closing"), item.get("expected_closing"), item.get("variance"),
            _safe_text(item.get("status")),
        ])

    for sheet in workbook.worksheets:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions if sheet.max_row > 1 else "A1"
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="24364B")
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        for column in sheet.columns:
            width = min(48, max(12, max(len(str(cell.value or "")) for cell in column) + 2))
            sheet.column_dimensions[get_column_letter(column[0].column)].width = width
        for row in sheet.iter_rows():
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)

    output = _reserve_output(destination_dir, safe_stem)
    try:
        workbook.save(output)
    except Exception:
        output.unlink(missing_ok=True)
        raise
    finally:
        workbook.close()
    return {
        "report_path": str(output),
        "sheet_names": ["Summary", "Workbook Summary", "Stock Details"],
        "detail_rows_written": len(records),
        "aggregate_rows_analyzed": result["row_count"],
        "source_files_unchanged": True,
        "collision_safe": True,
        "formula_like_text_safe": True,
        "note": "Review exceptions against source transactions before making inventory adjustments.",
    }
