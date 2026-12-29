from openpyxl import Workbook

from manisha.tools.excel import ExcelTools


def test_workbook_info_lists_sheets_and_dimensions(tmp_path):
    source = tmp_path / "source.xlsx"
    workbook = Workbook()
    workbook.active.title = "Orders"
    workbook.active["A1"] = "SKU"
    workbook.active["B1"] = "Qty"
    workbook.active["A2"] = "ABC"
    workbook.active["B2"] = 5
    workbook.save(source)

    result = ExcelTools.workbook_info(source)

    assert result["file_name"] == "source.xlsx"
    assert result["sheets"] == [{"name": "Orders", "max_row": 2, "max_column": 2}]


def test_read_range_returns_values_and_formulas_without_editing_file(tmp_path):
    source = tmp_path / "source.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Orders"
    sheet["A1"] = "SKU"
    sheet["B1"] = "Qty"
    sheet["A2"] = "ABC"
    sheet["B2"] = "=2+3"
    workbook.save(source)

    result = ExcelTools.read_range(source, "Orders", "A1:B2")

    assert result == {
        "sheet": "Orders",
        "range": "A1:B2",
        "rows": [["SKU", "Qty"], ["ABC", "=2+3"]],
    }
    reopened = ExcelTools._load(source)
    try:
        assert reopened["Orders"]["B2"].value == "=2+3"
    finally:
        reopened.close()


def test_read_range_rejects_more_than_500_cells(tmp_path):
    source = tmp_path / "source.xlsx"
    Workbook().save(source)

    import pytest
    with pytest.raises(ValueError, match="500 cells"):
        ExcelTools.read_range(source, "Sheet", "A1:Z30")
