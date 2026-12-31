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
        autonomy_level=1,
    )
    assert result["status"] == "success"
    output = source.with_name("orders_MANISHA.xlsx")
    assert output.is_file()
    formatted = load_workbook(output, data_only=False)["Orders"]
    assert formatted.freeze_panes == "A2"
    assert formatted.auto_filter.ref == "A1:C2"
    assert formatted["A1"].font.bold is True
    assert load_workbook(source, data_only=False)["Orders"].freeze_panes is None
