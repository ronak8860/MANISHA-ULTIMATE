from openpyxl import Workbook, load_workbook

from manisha.__main__ import App


def test_excel_workspace_registers_report_formatting_tool(tmp_path):
    source = tmp_path / "orders.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Orders"
    sheet.append(["Order ID", "SKU", "Qty"])
    sheet.append(["00017", "SKU-1", 3])
    workbook.save(source)

    app = App.__new__(App)
    app.active_workbooks = [str(source)]
    app.active_workbook = str(source)

    registry = app._excel_tool_registry()
    tool = next(item for item in registry.describe() if item["name"] == "excel.format_report_copy")
    assert tool["action"] == {"kind": "write", "scope": "local", "reversible": True}
    assert "new copy" in tool["description"].lower()

    result = registry.call(
        "excel.format_report_copy",
        {"sheet": "Orders"},
        autonomy_level=2,
    )
    assert result["status"] == "success"
    output = source.with_name("orders_MANISHA.xlsx")
    assert output.is_file()
    formatted = load_workbook(output, data_only=False)["Orders"]
    assert formatted.freeze_panes == "A2"
    assert formatted.auto_filter.ref == "A1:C2"
    assert formatted["A1"].font.bold is True
    assert load_workbook(source, data_only=False)["Orders"].freeze_panes is None


def test_excel_workspace_registers_formula_audit_and_six_file_batch_tools(tmp_path):
    from openpyxl import Workbook
    sources = []
    for index in range(2):
        path = tmp_path / f"orders-{index}.xlsx"
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Orders"
        sheet.append(["Order ID", "Qty"])
        sheet.append([f"O-{index}", index + 1])
        sheet["C2"] = "=B2*2"
        workbook.save(path)
        sources.append(str(path))

    app = App.__new__(App)
    app.active_workbooks = sources
    app.active_workbook = sources[0]
    registry = app._excel_tool_registry()
    tools = {item["name"]: item for item in registry.describe()}

    assert "excel.batch_format_reports" in tools
    assert "excel.batch_clean_text" in tools
    assert "excel.audit_formulas" in tools
    assert tools["excel.batch_format_reports"]["action"]["kind"] == "write"
    assert tools["excel.batch_clean_text"]["action"]["kind"] == "write"
    assert tools["excel.audit_formulas"]["action"]["kind"] == "read"

    audit = registry.call("excel.audit_formulas", {"sheet": "Orders"}, autonomy_level=1)
    assert audit["status"] == "success"
    assert audit["result"]["formula_count"] == 1


def test_excel_workspace_registers_dashboard_and_batch_formula_tools(tmp_path):
    from openpyxl import Workbook
    path = tmp_path / "orders.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Orders"
    sheet.append(["SKU", "Qty"])
    sheet.append(["A1", 5])
    workbook.save(path)

    app = App.__new__(App)
    app.active_workbooks = [str(path)]
    app.active_workbook = str(path)
    registry = app._excel_tool_registry()
    tools = {item["name"]: item for item in registry.describe()}

    assert "excel.create_dashboard" in tools
    assert "excel.batch_put_formula" in tools
    assert tools["excel.create_dashboard"]["action"]["kind"] == "write"
    assert tools["excel.batch_put_formula"]["action"]["kind"] == "write"
