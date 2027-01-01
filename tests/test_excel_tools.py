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



class FakePivotField:
    def __init__(self, name):
        self.name = name
        self.Orientation = None
        self.Position = None


class FakePivotTable:
    def __init__(self):
        self.fields = {}
        self.data_fields = []

    def PivotFields(self, name):
        return self.fields.setdefault(name, FakePivotField(name))

    def AddDataField(self, field, caption, function):
        self.data_fields.append((field.name, caption, function))


class FakePivotCache:
    def __init__(self, pivot_table):
        self.pivot_table = pivot_table

    def CreatePivotTable(self, **kwargs):
        self.destination = kwargs["TableDestination"]
        self.name = kwargs["TableName"]
        return self.pivot_table


class FakePivotCaches:
    def __init__(self, cache):
        self.cache = cache

    def Create(self, **kwargs):
        self.source_type = kwargs["SourceType"]
        self.source_data = kwargs["SourceData"]
        return self.cache


class FakeSheet:
    def __init__(self, name):
        self.Name = name
        self.ranges = []

    def Range(self, address):
        self.ranges.append(address)
        return address


class FakeSheets:
    def __init__(self, names):
        self.sheets = {name: FakeSheet(name) for name in names}

    def __call__(self, name):
        return self.sheets[name]

    def Add(self):
        sheet = FakeSheet("Sheet2")
        self.sheets[sheet.Name] = sheet
        return sheet


class FakeExcelWorkbook:
    def __init__(self, names, pivot_table):
        self.Worksheets = FakeSheets(names)
        self.cache = FakePivotCache(pivot_table)
        self.cache_collection = FakePivotCaches(self.cache)
        self.saved = False
        self.closed = False

    def PivotCaches(self):
        return self.cache_collection

    def Save(self):
        self.saved = True

    def Close(self, SaveChanges=False):
        self.closed = True


class FakeWorkbooks:
    def __init__(self, workbook):
        self.workbook = workbook

    def Open(self, *args, **kwargs):
        self.open_args = (args, kwargs)
        return self.workbook


class FakeExcelApplication:
    def __init__(self, workbook):
        self.Workbooks = FakeWorkbooks(workbook)
        self.quit_called = False

    def Quit(self):
        self.quit_called = True


def test_native_pivot_table_creates_new_copy_and_uses_requested_fields(tmp_path):
    source = tmp_path / "orders.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Orders"
    sheet.append(["SKU", "Warehouse", "Quantity", "Order ID"])
    sheet.append(["A1", "Delhi", 5, "O-1"])
    sheet.append(["A1", "Gurgaon", 3, "O-2"])
    workbook.save(source)

    pivot_table = FakePivotTable()
    application = FakeExcelApplication(
        FakeExcelWorkbook(["Orders"], pivot_table)
    )
    result = ExcelTools.create_native_pivot_table(
        source, "Orders", "A1:D3", "SKU,Warehouse",
        "Quantity:sum,Order ID:count",
        excel_factory=lambda name: application,
    )

    assert result["native_excel_pivot"] is True
    assert result["pivot_sheet"] == "MANISHA_Pivot"
    assert result["output_file"] == str((tmp_path / "orders_MANISHA.xlsx").resolve())
    assert pivot_table.fields["SKU"].Orientation == 1
    assert pivot_table.fields["SKU"].Position == 1
    assert pivot_table.fields["Warehouse"].Position == 2
    assert pivot_table.data_fields == [
        ("Quantity", "Sum of Quantity", -4157),
        ("Order ID", "Count of Order ID", -4112),
    ]
    assert application.Workbooks.workbook.saved is True
    assert application.Workbooks.workbook.closed is True
    assert application.quit_called is True
    assert source.exists()
    assert (tmp_path / "orders_MANISHA.xlsx").exists()


def test_native_pivot_rejects_unknown_headers_before_starting_excel(tmp_path):
    source = workbook_file(tmp_path)
    launched = []

    with pytest.raises(ValueError, match="Unknown PivotTable field"):
        ExcelTools.create_native_pivot_table(
            source, "Orders", "A1:C2", "Missing", "Qty:sum",
            excel_factory=lambda name: launched.append(name),
        )

    assert launched == []
    assert not (tmp_path / "source_MANISHA.xlsx").exists()


def test_native_pivot_rejects_existing_pivot_sheet(tmp_path):
    source = tmp_path / "orders.xlsx"
    workbook = Workbook()
    workbook.active.title = "Orders"
    workbook.active.append(["SKU", "Quantity"])
    workbook.active.append(["A1", 3])
    workbook.create_sheet("MANISHA_Pivot")
    workbook.save(source)

    with pytest.raises(ValueError, match="already contains"):
        ExcelTools.create_native_pivot_table(
            source, "Orders", "A1:B2", "SKU", "Quantity:sum",
            excel_factory=lambda name: pytest.fail("Excel must not launch"),
        )



def test_native_pivot_removes_partial_output_when_excel_automation_fails(tmp_path):
    source = workbook_file(tmp_path)

    def unavailable_excel(name):
        raise OSError("Excel is not installed")

    with pytest.raises(RuntimeError, match="Native PivotTable creation failed"):
        ExcelTools.create_native_pivot_table(
            source, "Orders", "A1:C2", "Qty", "Rate:sum",
            excel_factory=unavailable_excel,
        )

    assert source.exists()
    assert not (tmp_path / "source_MANISHA.xlsx").exists()


def test_format_workbook_copy_applies_safe_report_layout_without_changing_source(tmp_path):
    source = workbook_file(tmp_path)
    wb = load_workbook(source)
    ws = wb["Orders"]
    ws["A1"] = "Order ID"
    ws["A2"] = "000123"
    ws["D1"] = "Dispatch Status"
    ws["D2"] = "Ready to dispatch"
    wb.save(source)
    output = tmp_path / "formatted.xlsx"

    result = ExcelTools.format_workbook_copy(
        source, output, "Orders", header_row=1,
        freeze_header=True, autofilter=True, auto_width=True,
    )

    assert result["output_file"] == str(output)
    assert result["formatted_sheet"] == "Orders"
    formatted = load_workbook(output, data_only=False)
    ws_out = formatted["Orders"]
    assert ws_out.freeze_panes == "A2"
    assert ws_out.auto_filter.ref == "A1:D2"
    assert ws_out["A1"].font.bold is True
    assert ws_out.column_dimensions["A"].width > 8
    assert ws_out["A2"].value == "000123"
    assert ws_out["C2"].value == "keep-this-cell"
    original = load_workbook(source, data_only=False)["Orders"]
    assert original.freeze_panes is None
    assert original.auto_filter.ref is None
    assert original["A1"].fill.fill_type is None


def test_format_workbook_copy_rejects_existing_output_and_invalid_headers(tmp_path):
    source = workbook_file(tmp_path)
    output = tmp_path / "existing.xlsx"
    output.write_text("do not overwrite")
    with pytest.raises(FileExistsError):
        ExcelTools.format_workbook_copy(source, output, "Orders")
    assert output.read_text() == "do not overwrite"

    wb = load_workbook(source)
    wb["Orders"]["B1"] = "Qty"
    wb.save(source)
    with pytest.raises(ValueError, match="unique non-empty"):
        ExcelTools.format_workbook_copy(
            source, tmp_path / "invalid.xlsx", "Orders", autofilter=True
        )
    assert not (tmp_path / "invalid.xlsx").exists()


def test_format_workbook_copy_validates_header_row_and_width_limit(tmp_path):
    source = workbook_file(tmp_path)
    with pytest.raises(ValueError, match="header row"):
        ExcelTools.format_workbook_copy(source, tmp_path / "bad.xlsx", "Orders", header_row=0)
    with pytest.raises(ValueError, match="max_width"):
        ExcelTools.format_workbook_copy(source, tmp_path / "bad2.xlsx", "Orders", max_width=500)


def test_clean_text_copy_trims_text_without_changing_identifiers_or_formulas(tmp_path):
    source = workbook_file(tmp_path)
    workbook = load_workbook(source)
    sheet = workbook["Orders"]
    sheet["A1"] = " SKU "
    sheet["A2"] = " 000123 "
    sheet["B2"] = "  Ready to dispatch  "
    sheet["C3"] = "=A2&B2"
    workbook.save(source)
    output = tmp_path / "cleaned.xlsx"

    result = ExcelTools.clean_text_copy(source, output, "Orders", trim_outer_whitespace=True)

    cleaned = load_workbook(output, data_only=False)["Orders"]
    original = load_workbook(source, data_only=False)["Orders"]
    assert result["changed_cells"] == 3
    assert cleaned["A1"].value == "SKU"
    assert cleaned["A2"].value == "000123"
    assert cleaned["B2"].value == "Ready to dispatch"
    assert cleaned["C3"].value == "=A2&B2"
    assert original["A2"].value == " 000123 "
    assert original["B2"].value == "  Ready to dispatch  "


def test_clean_text_copy_never_overwrites_existing_output_or_source(tmp_path):
    source = workbook_file(tmp_path)
    with pytest.raises(ValueError, match="separate copy"):
        ExcelTools.clean_text_copy(source, source, "Orders")
    output = tmp_path / "existing.xlsx"
    output.write_text("keep")
    with pytest.raises(FileExistsError):
        ExcelTools.clean_text_copy(source, output, "Orders")
    assert output.read_text() == "keep"


def test_formula_audit_reports_formulas_and_error_cells_without_recalculation(tmp_path):
    source = workbook_file(tmp_path)
    workbook = load_workbook(source)
    sheet = workbook["Orders"]
    sheet["D2"] = "=A2*B2"
    sheet["D3"] = "=#REF!"
    sheet["E2"] = "#N/A"
    workbook.save(source)

    result = ExcelTools.audit_formulas(source, "Orders")

    assert result["formula_count"] == 2
    assert result["formula_errors_in_expression"] == [{"cell": "D3", "error": "#REF!"}]
    assert result["error_cells"] == [{"cell": "E2", "error": "#N/A"}]
    assert result["recalculated"] is False


def test_summary_dashboard_copy_builds_kpis_and_category_chart(tmp_path):
    source = tmp_path / "dispatch.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Dispatch"
    sheet.append(["Warehouse", "Qty"])
    sheet.append(["Delhi", 5])
    sheet.append(["Gurgaon", 3])
    sheet.append(["Delhi", 2])
    sheet.append([None, 7])
    workbook.save(source)
    output = tmp_path / "dashboard.xlsx"

    result = ExcelTools.create_summary_dashboard_copy(
        source, output, "Dispatch", "Warehouse", "Qty"
    )

    dashboard = load_workbook(output, data_only=False)["MANISHA_Dashboard"]
    assert result["category_count"] == 2
    assert result["total_numeric_value"] == 17
    assert result["blank_category_rows"] == 1
    assert dashboard["A1"].value == "MANISHA Dashboard"
    assert dashboard["A5"].value == "Total numeric value"
    assert dashboard["B5"].value == 17
    assert dashboard["A11"].value == "Delhi"
    assert dashboard["B11"].value == 7
    assert len(dashboard._charts) == 1
    assert load_workbook(source)["Dispatch"].max_row == 5


def test_summary_dashboard_rejects_existing_sheet_and_non_numeric_metric(tmp_path):
    source = tmp_path / "dispatch.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Dispatch"
    sheet.append(["Warehouse", "Qty"])
    sheet.append(["Delhi", "unknown"])
    sheet.append(["Gurgaon", 3])
    sheet.append(["old dashboard", None])
    workbook.create_sheet("MANISHA_Dashboard")
    workbook.save(source)

    with pytest.raises(ValueError, match="already contains"):
        ExcelTools.create_summary_dashboard_copy(
            source, tmp_path / "one.xlsx", "Dispatch", "Warehouse", "Qty"
        )

    workbook.remove(workbook["MANISHA_Dashboard"])
    workbook.save(source)
    result = ExcelTools.create_summary_dashboard_copy(
        source, tmp_path / "two.xlsx", "Dispatch", "Warehouse", "Qty"
    )
    assert result["non_numeric_metric_rows"] == 1
    assert result["total_numeric_value"] == 3


@pytest.mark.parametrize(
    "operation",
    ["put_formula", "fill_formula", "add_chart"],
)
def test_excel_writers_never_overwrite_the_source_workbook(tmp_path, operation):
    source = workbook_file(tmp_path)
    workbook = load_workbook(source)
    workbook["Orders"]["D2"] = "=A2*B2"
    workbook.save(source)
    original_bytes = source.read_bytes()

    with pytest.raises(ValueError, match="separate output"):
        if operation == "put_formula":
            ExcelTools.put_formula(source, source, "Orders", "E2", "=1+1")
        elif operation == "fill_formula":
            ExcelTools.fill_formula(source, source, "Orders", "D2", "D3:D4")
        else:
            ExcelTools.add_chart(source, source, "Orders", "A1:A2", "B1:B2")

    assert source.read_bytes() == original_bytes


@pytest.mark.parametrize(
    "operation",
    ["put_formula", "fill_formula", "add_chart"],
)
def test_excel_writers_never_overwrite_an_existing_output(tmp_path, operation):
    source = workbook_file(tmp_path)
    workbook = load_workbook(source)
    workbook["Orders"]["D2"] = "=A2*B2"
    workbook.save(source)
    output = tmp_path / "existing.xlsx"
    output.write_bytes(b"preserve-existing-output")

    with pytest.raises(FileExistsError, match="already exists"):
        if operation == "put_formula":
            ExcelTools.put_formula(source, output, "Orders", "E2", "=1+1")
        elif operation == "fill_formula":
            ExcelTools.fill_formula(source, output, "Orders", "D2", "D3:D4")
        else:
            ExcelTools.add_chart(source, output, "Orders", "A1:A2", "B1:B2")

    assert output.read_bytes() == b"preserve-existing-output"
