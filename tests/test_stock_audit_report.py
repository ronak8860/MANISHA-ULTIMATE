from openpyxl import load_workbook
import pytest

from manisha.tools.stock_audit_report import export_stock_movement_audit_report


def sample_result():
    return {
        "file_count": 1, "files": ["stock.xlsx"], "sheet": "Ledger",
        "sku_column": "SKU",
        "formula": "Expected Closing = Opening + Inward - Outward",
        "variance_definition": "Actual Closing - Expected Closing",
        "tolerance": 0.5,
        "row_count": 3, "exact_match_count": 1, "within_tolerance_count": 0,
        "shortage_count": 1, "surplus_count": 0, "variance_count": 1,
        "duplicate_sku_count": 0, "blank_sku_count": 0,
        "invalid_quantity_count": 1, "blank_rows_skipped": 0,
        "exception_count": 2,
        "file_summaries": [{
            "file_name": "stock.xlsx", "row_count": 3, "exact_match_count": 1,
            "within_tolerance_count": 0, "shortage_count": 1, "surplus_count": 0,
            "variance_count": 1, "duplicate_sku_count": 0, "blank_sku_count": 0,
            "invalid_quantity_count": 1, "blank_rows_skipped": 0,
        }],
        "records": [
            {"file_name": "stock.xlsx", "source_row": 2, "sku": "=HYPERLINK(\"x\")",
             "duplicate_sku": False, "opening": 10, "inward": 0, "outward": 2,
             "closing": 7, "expected_closing": 8, "variance": -1, "status": "SHORTAGE"}
        ],
    }


def test_export_has_three_sheets_complete_kpis_and_bounded_details(tmp_path):
    result = export_stock_movement_audit_report(sample_result(), tmp_path)
    workbook = load_workbook(result["report_path"], data_only=False)
    assert workbook.sheetnames == ["Summary", "Workbook Summary", "Stock Details"]
    assert workbook["Summary"]["A10"].value == "Metric"
    assert workbook["Summary"]["B22"].value == 2
    assert workbook["Stock Details"]["C2"].data_type == "s"
    assert workbook["Stock Details"]["C2"].value.startswith("'=")
    assert result["aggregate_rows_analyzed"] == 3
    workbook.close()


def test_export_is_collision_safe_and_preserves_existing_report(tmp_path):
    first = export_stock_movement_audit_report(sample_result(), tmp_path)
    existing = open(first["report_path"], "rb").read()
    second = export_stock_movement_audit_report(sample_result(), tmp_path)
    assert first["report_path"] != second["report_path"]
    assert open(first["report_path"], "rb").read() == existing


def test_export_rejects_incomplete_metrics_and_invalid_stem(tmp_path):
    result = sample_result()
    del result["shortage_count"]
    with pytest.raises(ValueError):
        export_stock_movement_audit_report(result, tmp_path)
    with pytest.raises(ValueError):
        export_stock_movement_audit_report(sample_result(), tmp_path, stem="x" * 81)
