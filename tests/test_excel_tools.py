from openpyxl import Workbook, load_workbook
import pytest

from manisha.tools.excel import ExcelTools


def workbook_file(tmp_path):
    source = tmp_path / "source.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Orders"
    ws["A1"] = "Qty"
    ws["B1"] = "Rate"
    ws["C1"] = "Amount"
    ws["A2"] = 3
    ws["B2"] = 12
    ws["C2"] = "keep-this-cell"
    wb.save(source)
    return source


def test_put_formula_writes_only_the_explicit_target_cell(tmp_path):
    source = workbook_file(tmp_path)
    output = tmp_path / "result.xlsx"

    ExcelTools.put_formula(source, output, "Orders", "D7", "=A2*B2")

    ws = load_workbook(output, data_only=False)["Orders"]
    assert ws["D7"].value == "=A2*B2"
    assert ws["C2"].value == "keep-this-cell"
    assert ws["A2"].value == 3
    assert ws["B2"].value == 12
    assert ws["D2"].value is None


@pytest.mark.parametrize("cell", ["", "A0", "A1:B2", "not-a-cell", "XFE1"])
def test_put_formula_rejects_invalid_single_cell_target(tmp_path, cell):
    source = workbook_file(tmp_path)
    with pytest.raises(ValueError, match="single valid cell"):
        ExcelTools.put_formula(source, tmp_path / "out.xlsx", "Orders", cell, "=1+1")


def test_put_formula_requires_formula_expression(tmp_path):
    source = workbook_file(tmp_path)
    with pytest.raises(ValueError, match="start with"):
        ExcelTools.put_formula(source, tmp_path / "out.xlsx", "Orders", "F4", "A1+B1")


def test_put_formula_reports_unknown_sheet_without_creating_output(tmp_path):
    source = workbook_file(tmp_path)
    output = tmp_path / "out.xlsx"
    with pytest.raises(KeyError, match="Missing"):
        ExcelTools.put_formula(source, output, "Missing", "F4", "=1+1")
    assert not output.exists()


def test_fill_formula_translates_references_into_exact_target_range(tmp_path):
    source = workbook_file(tmp_path)
    wb = load_workbook(source)
    wb["Orders"]["C2"] = "=A2*B2"
    wb.save(source)
    output = tmp_path / "filled.xlsx"

    ExcelTools.fill_formula(source, output, "Orders", "C2", "C3:C5")

    ws = load_workbook(output, data_only=False)["Orders"]
    assert [ws[f"C{row}"].value for row in range(2, 6)] == [
        "=A2*B2", "=A3*B3", "=A4*B4", "=A5*B5"
    ]
    assert ws["D3"].value is None
    assert ws["C2"].value == "=A2*B2"


def test_fill_formula_rejects_invalid_target_range(tmp_path):
    source = workbook_file(tmp_path)
    wb = load_workbook(source)
    wb["Orders"]["C2"] = "=A2*B2"
    wb.save(source)
    with pytest.raises(ValueError, match="valid cell range"):
        ExcelTools.fill_formula(source, tmp_path / "out.xlsx", "Orders", "C2", "C0:C4")


def test_safe_output_path_never_overwrites_source_or_existing_output(tmp_path):
    source = workbook_file(tmp_path)
    first = ExcelTools.safe_output_path(source)
    assert first == tmp_path / "source_MANISHA.xlsx"
    assert not first.exists()

    first.write_text("existing output")
    second = ExcelTools.safe_output_path(source)
    assert second == tmp_path / "source_MANISHA_2.xlsx"
    assert first.read_text() == "existing output"
    assert source.exists()


def test_safe_output_path_preserves_macro_enabled_extension(tmp_path):
    source = tmp_path / "finance.xlsm"
    source.write_bytes(b"source")
    assert ExcelTools.safe_output_path(source) == tmp_path / "finance_MANISHA.xlsm"
