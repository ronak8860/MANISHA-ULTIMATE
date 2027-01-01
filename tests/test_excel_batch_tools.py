from datetime import date
from openpyxl import Workbook
import pytest

from manisha.tools.excel_advanced import ExcelBatchTools


def make_workbook(path, rows, sheet="Orders"):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = sheet
    for row in rows:
        worksheet.append(row)
    workbook.save(path)
    return path


def test_inspect_workbooks_reports_all_selected_files_and_sheets(tmp_path):
    first = make_workbook(tmp_path / "orders.xlsx", [["Order ID", "Qty"], ["A1", 2]])
    second = make_workbook(tmp_path / "dispatch.xlsx", [["AWB", "Status"], ["X1", "sent"]])

    result = ExcelBatchTools.inspect_workbooks([first, second])

    assert result["file_count"] == 2
    assert [item["file_name"] for item in result["workbooks"]] == [
        "orders.xlsx", "dispatch.xlsx"
    ]
    assert result["workbooks"][0]["sheets"] == [
        {"name": "Orders", "max_row": 2, "max_column": 2}
    ]


def test_inspect_workbooks_accepts_six_files_but_rejects_seven(tmp_path):
    paths = [
        make_workbook(tmp_path / f"file-{index}.xlsx", [["ID"], [index]])
        for index in range(7)
    ]

    assert ExcelBatchTools.inspect_workbooks(paths[:6])["file_count"] == 6
    with pytest.raises(ValueError, match="1 to 6"):
        ExcelBatchTools.inspect_workbooks(paths)


def test_compare_by_key_reports_missing_rows_and_field_mismatches(tmp_path):
    first = make_workbook(
        tmp_path / "orders.xlsx",
        [["Order ID", "SKU", "Qty"], ["A1", "SKU-1", 2], ["A2", "SKU-2", 4]],
    )
    second = make_workbook(
        tmp_path / "dispatch.xlsx",
        [["Order ID", "SKU", "Qty"], ["A1", "SKU-1", 3], ["A3", "SKU-3", 1]],
    )

    result = ExcelBatchTools.compare_by_key(
        [first, second], "Orders", "Order ID", ["SKU", "Qty"]
    )

    assert result["file_count"] == 2
    assert result["unique_key_count"] == 3
    assert result["missing_keys"] == {
        "orders.xlsx": ["A3"],
        "dispatch.xlsx": ["A2"],
    }
    assert result["mismatches"] == [
        {"key": "A1", "column": "Qty", "values": {
            "orders.xlsx": 2, "dispatch.xlsx": 3
        }}
    ]
    assert result["duplicate_keys"] == []


def test_compare_by_key_flags_duplicate_and_blank_keys_without_silent_overwrite(tmp_path):
    first = make_workbook(
        tmp_path / "first.xlsx",
        [["ID", "Qty"], ["A1", 2], ["A1", 9], [None, 5]],
    )
    second = make_workbook(
        tmp_path / "second.xlsx",
        [["ID", "Qty"], ["A1", 2]],
    )

    result = ExcelBatchTools.compare_by_key(
        [first, second], "Orders", "ID", ["Qty"]
    )

    assert result["duplicate_keys"] == [{"file_name": "first.xlsx", "key": "A1"}]
    assert result["blank_key_rows"] == [{"file_name": "first.xlsx", "row": 4}]
    assert result["mismatches"] == []


@pytest.mark.parametrize("bad_sources", [[], ["one.xlsx"] * 7])
def test_compare_by_key_rejects_invalid_file_count(tmp_path, bad_sources):
    with pytest.raises(ValueError, match="1 to 6"):
        ExcelBatchTools.compare_by_key(bad_sources, "Orders", "ID", ["Qty"])


def test_compare_by_key_rejects_missing_columns_and_duplicate_headers(tmp_path):
    missing = make_workbook(tmp_path / "missing.xlsx", [["ID"], ["A1"]])
    duplicate = make_workbook(
        tmp_path / "duplicate.xlsx", [["ID", "Qty", "Qty"], ["A1", 1, 2]]
    )

    with pytest.raises(ValueError, match="Unknown column"):
        ExcelBatchTools.compare_by_key([missing], "Orders", "ID", ["Qty"])
    with pytest.raises(ValueError, match="unique"):
        ExcelBatchTools.compare_by_key([duplicate], "Orders", "ID", ["Qty"])


def test_compare_by_key_rejects_row_limit_before_unbounded_processing(tmp_path):
    source = make_workbook(tmp_path / "large.xlsx", [["ID", "Qty"], ["A1", 1], ["A2", 2]])
    with pytest.raises(ValueError, match="row limit"):
        ExcelBatchTools.compare_by_key(
            [source], "Orders", "ID", ["Qty"], max_rows=1
        )


def test_compare_by_key_normalizes_dates_for_stable_json_output(tmp_path):
    source = make_workbook(
        tmp_path / "dates.xlsx",
        [["ID", "Date"], ["A1", date(2026, 12, 31)]],
    )

    result = ExcelBatchTools.compare_by_key([source], "Orders", "ID", ["Date"])

    assert result["records"][0]["values"]["Date"]["dates.xlsx"] == "2026-12-31"


def test_same_basename_files_get_distinct_labels(tmp_path):
    first_dir = tmp_path / "one"
    second_dir = tmp_path / "two"
    first_dir.mkdir()
    second_dir.mkdir()
    first = make_workbook(first_dir / "report.xlsx", [["ID", "Qty"], ["A1", 1]])
    second = make_workbook(second_dir / "report.xlsx", [["ID", "Qty"], ["A1", 2]])

    result = ExcelBatchTools.compare_by_key(
        [first, second], "Orders", "ID", ["Qty"]
    )

    assert result["files"] == ["report.xlsx", "report (2).xlsx"]
    assert result["mismatches"][0]["values"] == {
        "report.xlsx": 1, "report (2).xlsx": 2
    }


def test_compare_by_key_bounds_detail_payload_for_large_reports(tmp_path):
    first_rows = [["ID", "Qty"]]
    second_rows = [["ID", "Qty"]]
    for index in range(1001):
        first_rows.append([f"ID-{index}", index])
        second_rows.append([f"ID-{index}", index + 1])
    first = make_workbook(tmp_path / "first.xlsx", first_rows)
    second = make_workbook(tmp_path / "second.xlsx", second_rows)

    result = ExcelBatchTools.compare_by_key(
        [first, second], "Orders", "ID", ["Qty"]
    )

    assert result["mismatch_count"] == 1001
    assert len(result["mismatches"]) == 1000
    assert result["records_truncated"] is True
    assert len(result["records"]) == 100


def test_display_names_remain_unique_when_suffix_already_exists(tmp_path):
    paths = []
    for folder, filename in [
        ("one", "report.xlsx"),
        ("two", "report.xlsx"),
        ("three", "report (2).xlsx"),
    ]:
        directory = tmp_path / folder
        directory.mkdir()
        paths.append(make_workbook(
            directory / filename, [["ID", "Qty"], ["A1", 1]]
        ))

    result = ExcelBatchTools.inspect_workbooks(paths)

    names = [item["file_name"] for item in result["workbooks"]]
    assert names == ["report.xlsx", "report (2).xlsx", "report (2) (2).xlsx"]
    assert len({name.casefold() for name in names}) == 3


def test_batch_tools_reject_duplicate_paths_and_unsupported_extensions(tmp_path):
    source = make_workbook(tmp_path / "source.xlsx", [["ID", "Qty"], ["A1", 1]])
    with pytest.raises(ValueError, match="more than once"):
        ExcelBatchTools.inspect_workbooks([source, source])
    csv_file = tmp_path / "source.csv"
    csv_file.write_text("ID,Qty\\nA1,1\\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Only .xlsx and .xlsm"):
        ExcelBatchTools.inspect_workbooks([csv_file])


def test_compare_by_key_rejects_missing_sheet_and_invalid_comparison_columns(tmp_path):
    source = make_workbook(tmp_path / "source.xlsx", [["ID", "Qty"], ["A1", 1]])
    with pytest.raises(KeyError, match="Missing"):
        ExcelBatchTools.compare_by_key([source], "Missing", "ID", ["Qty"])
    with pytest.raises(ValueError, match="must not also be"):
        ExcelBatchTools.compare_by_key([source], "Orders", "ID", ["ID"])
    with pytest.raises(ValueError, match="unique"):
        ExcelBatchTools.compare_by_key([source], "Orders", "ID", ["Qty", "Qty"])


def test_batch_read_range_reads_same_range_from_every_selected_workbook(tmp_path):
    first = make_workbook(tmp_path / "first.xlsx", [["SKU", "Qty"], ["A1", 2]])
    second = make_workbook(tmp_path / "second.xlsx", [["SKU", "Qty"], ["B2", 5]])

    result = ExcelBatchTools.read_range([first, second], "Orders", "A1:B2")

    assert result["file_count"] == 2
    assert result["workbooks"] == [
        {"file_name": "first.xlsx", "sheet": "Orders", "range": "A1:B2",
         "rows": [["SKU", "Qty"], ["A1", 2]]},
        {"file_name": "second.xlsx", "sheet": "Orders", "range": "A1:B2",
         "rows": [["SKU", "Qty"], ["B2", 5]]},
    ]
    assert result["read_only"] is True


def test_batch_read_range_enforces_cell_limit_for_each_file(tmp_path):
    source = make_workbook(tmp_path / "source.xlsx", [["ID"]])
    with pytest.raises(ValueError, match="500 cells"):
        ExcelBatchTools.read_range([source], "Orders", "A1:Z30")


def test_batch_format_creates_separate_copies_for_six_workbooks(tmp_path):
    paths = [
        make_workbook(tmp_path / f"report-{index}.xlsx", [["ID", "Qty"], [f"A{index}", index]])
        for index in range(6)
    ]

    result = ExcelBatchTools.format_workbooks(paths, "Orders")

    assert result["file_count"] == 6
    assert result["source_files_unchanged"] is True
    assert len(result["outputs"]) == 6
    for output in result["outputs"]:
        from openpyxl import load_workbook
        sheet = load_workbook(output["output_file"], data_only=False)["Orders"]
        assert sheet.freeze_panes == "A2"
        assert sheet.auto_filter.ref == "A1:B2"
        assert sheet["A1"].font.bold is True
    assert all(path.exists() for path in paths)


def test_batch_format_rolls_back_partial_outputs_if_later_workbook_fails(tmp_path):
    first = make_workbook(tmp_path / "first.xlsx", [["ID", "Qty"], ["A1", 1]])
    second = make_workbook(tmp_path / "second.xlsx", [["ID", "Qty"], ["A2", 2]], sheet="Other")

    with pytest.raises(KeyError, match="Orders"):
        ExcelBatchTools.format_workbooks([first, second], "Orders")

    assert not (tmp_path / "first_MANISHA.xlsx").exists()
    assert not (tmp_path / "second_MANISHA.xlsx").exists()
    assert first.exists() and second.exists()


def test_batch_clean_trims_text_in_six_files_and_preserves_sources(tmp_path):
    from openpyxl import load_workbook
    paths = []
    for index in range(6):
        path = tmp_path / f"clean-{index}.xlsx"
        paths.append(make_workbook(path, [[" SKU ", "Status"], [f" 000{index} ", " Ready "]]))

    result = ExcelBatchTools.clean_text_workbooks(paths, "Orders")

    assert result["file_count"] == 6
    assert result["source_files_unchanged"] is True
    for index, source in enumerate(paths):
        output = tmp_path / f"clean-{index}_MANISHA.xlsx"
        cleaned = load_workbook(output, data_only=False)["Orders"]
        original = load_workbook(source, data_only=False)["Orders"]
        assert cleaned["A1"].value == "SKU"
        assert cleaned["A2"].value == f"000{index}"
        assert cleaned["B2"].value == "Ready"
        assert original["A2"].value == f" 000{index} "


def test_batch_clean_rolls_back_outputs_when_any_sheet_is_missing(tmp_path):
    first = make_workbook(tmp_path / "first.xlsx", [["ID"], [" A1 "]])
    second = make_workbook(tmp_path / "second.xlsx", [["ID"], [" A2 "]], sheet="Other")

    with pytest.raises(KeyError, match="Orders"):
        ExcelBatchTools.clean_text_workbooks([first, second], "Orders")

    assert not (tmp_path / "first_MANISHA.xlsx").exists()
    assert first.exists() and second.exists()


def test_batch_formula_audit_reports_each_workbook_without_recalculation(tmp_path):
    from openpyxl import load_workbook
    paths = []
    for index in range(2):
        path = make_workbook(tmp_path / f"audit-{index}.xlsx", [["ID", "Qty"], [f"A{index}", index + 1]])
        workbook = load_workbook(path)
        workbook["Orders"]["C2"] = "=B2*2"
        workbook.save(path)
        paths.append(path)

    result = ExcelBatchTools.audit_formulas_workbooks(paths, "Orders")

    assert result["file_count"] == 2
    assert [item["formula_count"] for item in result["workbooks"]] == [1, 1]
    assert result["recalculated"] is False


def test_batch_formula_write_creates_six_separate_copies(tmp_path):
    from openpyxl import load_workbook
    paths = [
        make_workbook(tmp_path / f"formula-{index}.xlsx", [["Qty", "Rate"], [index + 1, 10]])
        for index in range(6)
    ]

    result = ExcelBatchTools.put_formula_workbooks(paths, "Orders", "C2", "=A2*B2")

    assert result["file_count"] == 6
    assert result["source_files_unchanged"] is True
    for index in range(6):
        output = tmp_path / f"formula-{index}_MANISHA.xlsx"
        assert load_workbook(output, data_only=False)["Orders"]["C2"].value == "=A2*B2"
        assert load_workbook(paths[index], data_only=False)["Orders"]["C2"].value is None


def test_batch_formula_write_rolls_back_when_one_workbook_is_missing_sheet(tmp_path):
    first = make_workbook(tmp_path / "first.xlsx", [["Qty", "Rate"], [2, 10]])
    second = make_workbook(tmp_path / "second.xlsx", [["Qty", "Rate"], [3, 10]], sheet="Other")

    with pytest.raises(KeyError, match="Orders"):
        ExcelBatchTools.put_formula_workbooks([first, second], "Orders", "C2", "=A2*B2")

    assert not (tmp_path / "first_MANISHA.xlsx").exists()
    assert first.exists() and second.exists()



def test_profile_workbooks_reports_column_quality_metrics_and_formula_counts(tmp_path):
    from openpyxl import load_workbook
    source = make_workbook(
        tmp_path / "profile.xlsx",
        [["Order ID", "Qty", "Status", "Date", "Calculated"],
         [None, None, None, None],
         ["00012", 4, " Ready ", date(2026, 12, 30)],
         ["00013", None, "Ready", date(2026, 12, 31)],
         ["00013", None, "Ready", date(2026, 12, 31), None]],
    )
    workbook = load_workbook(source)
    workbook["Orders"]["E3"] = "=B3*2"
    workbook["Orders"]["E4"] = "#DIV/0!"
    workbook["Orders"]["E5"] = "#DIV/0!"
    workbook.save(source)

    result = ExcelBatchTools.profile_workbooks([source])

    assert result["file_count"] == 1
    sheet = result["workbooks"][0]["sheets"][0]
    assert sheet["data_row_count"] == 4
    assert sheet["blank_row_count"] == 1
    assert sheet["duplicate_row_count"] == 1
    assert sheet["formula_count"] == 1
    assert sheet["error_cell_count"] == 2
    columns = {item["header"]: item for item in sheet["columns"]}
    assert columns["Order ID"]["leading_zero_text_count"] == 3
    assert columns["Qty"]["numeric_sum"] == 4
    assert columns["Status"]["outer_whitespace_count"] == 1
    assert result["read_only"] is True


def test_profile_workbooks_supports_six_files_and_bounds_rows(tmp_path):
    paths = [
        make_workbook(tmp_path / f"profile-{index}.xlsx", [["ID", "Qty"], ["A1", index]])
        for index in range(6)
    ]
    result = ExcelBatchTools.profile_workbooks(paths)
    assert result["file_count"] == 6
    assert all(item["sheets"][0]["data_row_count"] == 1 for item in result["workbooks"])
    with pytest.raises(ValueError, match="row limit"):
        ExcelBatchTools.profile_workbooks([paths[0]], max_rows=0)


def test_profile_workbooks_rejects_invalid_limits_and_blank_headers(tmp_path):
    source = make_workbook(tmp_path / "bad.xlsx", [["ID", None], ["A1", 2]])
    with pytest.raises(ValueError, match="row limit"):
        ExcelBatchTools.profile_workbooks([source], max_rows=0)
    with pytest.raises(ValueError, match="blank column header"):
        ExcelBatchTools.profile_workbooks([source])


def test_profile_workbooks_enforces_total_cell_budget(tmp_path):
    source = make_workbook(
        tmp_path / "wide.xlsx",
        [["A", "B", "C"], [1, 2, 3], [4, 5, 6]],
    )
    with pytest.raises(ValueError, match="cell analysis limit"):
        ExcelBatchTools.profile_workbooks([source], max_cells=2)


def test_create_reconciliation_report_exports_missing_duplicates_and_mismatches(tmp_path):
    from openpyxl import load_workbook
    first = make_workbook(
        tmp_path / "warehouse.xlsx",
        [["SKU", "Qty", "Status"], ["A1", 10, "Ready"], ["B2", 4, "Hold"], ["D4", 7, "Ready"], ["D4", 8, "Ready"], ["", 2, "Ready"]],
    )
    second = make_workbook(
        tmp_path / "dispatch.xlsx",
        [["SKU", "Qty", "Status"], ["A1", 9, "Ready"], ["B2", 4, "Hold"], ["C3", 6, "Ready"]],
    )

    result = ExcelBatchTools.create_reconciliation_report(
        [first, second], "Orders", "SKU", ["Qty", "Status"],
    )

    assert result["source_files_unchanged"] is True
    assert result["output_file"].endswith("_MANISHA_Reconciliation.xlsx")
    report = load_workbook(result["output_file"], data_only=True)
    assert {"Summary", "Missing Keys", "Duplicate Keys", "Blank Keys", "Mismatches", "Matched Records"} <= set(report.sheetnames)
    assert report["Summary"]["B2"].value == 2
    assert report["Summary"]["B3"].value == 3
    assert report["Summary"]["B4"].value == 1
    assert report["Summary"]["B5"].value == 1
    assert report["Mismatches"].max_row == 2
    assert report["Missing Keys"].max_row == 3
    assert first.exists() and second.exists()


def test_create_reconciliation_report_never_overwrites_existing_output(tmp_path):
    first = make_workbook(tmp_path / "warehouse.xlsx", [["SKU", "Qty"], ["A1", 2]])
    second = make_workbook(tmp_path / "dispatch.xlsx", [["SKU", "Qty"], ["A1", 2]])
    existing = tmp_path / "warehouse_MANISHA_Reconciliation.xlsx"
    existing.write_text("keep", encoding="utf-8")

    result = ExcelBatchTools.create_reconciliation_report(
        [first, second], "Orders", "SKU", ["Qty"],
    )

    assert result["output_file"].endswith("_MANISHA_Reconciliation_2.xlsx")
    assert existing.read_text(encoding="utf-8") == "keep"


def test_create_reconciliation_report_rejects_invalid_columns_without_output(tmp_path):
    first = make_workbook(tmp_path / "warehouse.xlsx", [["SKU", "Qty"], ["A1", 2]])
    with pytest.raises(ValueError, match="comparison columns"):
        ExcelBatchTools.create_reconciliation_report(
            [first], "Orders", "SKU", [],
        )
    assert not list(tmp_path.glob("*Reconciliation*.xlsx"))


def test_consolidate_workbooks_appends_six_sources_and_flags_duplicate_keys(tmp_path):
    from openpyxl import load_workbook
    paths = [
        make_workbook(
            tmp_path / f"source-{index}.xlsx",
            [["SKU", "Qty"], [f"A{index}", index + 1], ["SHARED", 2]],
        )
        for index in range(6)
    ]

    result = ExcelBatchTools.consolidate_workbooks(
        paths, "Orders", key_column="SKU",
    )

    assert result["file_count"] == 6
    assert result["data_row_count"] == 12
    assert result["duplicate_key_count"] == 5
    assert result["blank_key_row_count"] == 0
    assert result["source_files_unchanged"] is True
    report = load_workbook(result["output_file"], data_only=True)
    assert {"Consolidated Data", "Summary", "Duplicate Keys"} <= set(report.sheetnames)
    assert report["Consolidated Data"].max_row == 13
    assert report["Consolidated Data"]["C2"].value == "source-0.xlsx"
    assert all(path.exists() for path in paths)


def test_consolidate_workbooks_requires_identical_headers_and_rolls_back(tmp_path):
    first = make_workbook(tmp_path / "first.xlsx", [["SKU", "Qty"], ["A1", 2]])
    second = make_workbook(tmp_path / "second.xlsx", [["SKU", "Status"], ["A2", "Ready"]])

    with pytest.raises(ValueError, match="headers do not match"):
        ExcelBatchTools.consolidate_workbooks([first, second], "Orders")

    assert not list(tmp_path.glob("*Consolidated*.xlsx"))
    assert first.exists() and second.exists()


def test_consolidate_workbooks_enforces_total_row_and_cell_bounds(tmp_path):
    first = make_workbook(tmp_path / "first.xlsx", [["SKU", "Qty"], ["A1", 2], ["A2", 3]])
    with pytest.raises(ValueError, match="row limit"):
        ExcelBatchTools.consolidate_workbooks([first], "Orders", max_rows=1)
    with pytest.raises(ValueError, match="cell limit"):
        ExcelBatchTools.consolidate_workbooks([first], "Orders", max_cells=1)


def test_consolidate_workbooks_uses_collision_safe_output_name(tmp_path):
    first = make_workbook(tmp_path / "first.xlsx", [["SKU", "Qty"], ["A1", 2]])
    existing = tmp_path / "first_MANISHA_Consolidated.xlsx"
    existing.write_text("preserve", encoding="utf-8")

    result = ExcelBatchTools.consolidate_workbooks([first], "Orders")

    assert result["output_file"].endswith("_MANISHA_Consolidated_2.xlsx")
    assert existing.read_text(encoding="utf-8") == "preserve"


def test_consolidate_workbooks_rejects_reserved_provenance_header(tmp_path):
    source = make_workbook(
        tmp_path / "reserved.xlsx",
        [["SKU", "Source Workbook"], ["A1", "manual"]],
    )
    with pytest.raises(ValueError, match="reserved"):
        ExcelBatchTools.consolidate_workbooks([source], "Orders")
    assert not list(tmp_path.glob("*Consolidated*.xlsx"))


def test_consolidate_workbooks_rejects_unknown_duplicate_key_header(tmp_path):
    source = make_workbook(tmp_path / "source.xlsx", [["SKU", "Qty"], ["A1", 2]])
    with pytest.raises(ValueError, match="Unknown key column"):
        ExcelBatchTools.consolidate_workbooks(
            [source], "Orders", key_column="AWB",
        )
    assert not list(tmp_path.glob("*Consolidated*.xlsx"))


def test_consolidate_workbooks_preserves_formula_cells_and_literal_formula_text(tmp_path):
    from openpyxl import load_workbook
    source = make_workbook(
        tmp_path / "formula-text.xlsx",
        [["SKU", "Formula", "Literal"], ["A1", "=SUM(1,2)", '=HYPERLINK("https://example.com","click")']],
    )
    workbook = load_workbook(source)
    workbook["Orders"]["C2"].data_type = "s"
    workbook.save(source)

    result = ExcelBatchTools.consolidate_workbooks([source], "Orders")
    output = load_workbook(result["output_file"], data_only=False)["Consolidated Data"]

    assert output["B2"].value == "=SUM(1,2)"
    assert output["B2"].data_type == "f"
    assert output["C2"].value == '=HYPERLINK("https://example.com","click")'
    assert output["C2"].data_type == "s"


def test_reconciliation_report_never_turns_source_text_into_formulas(tmp_path):
    from openpyxl import load_workbook
    first = make_workbook(
        tmp_path / "first.xlsx",
        [["SKU", "Status"], ["A1", '=HYPERLINK("https://example.com","click")']],
    )
    second = make_workbook(
        tmp_path / "second.xlsx",
        [["SKU", "Status"], ["A1", "Ready"]],
    )
    workbook = load_workbook(first)
    workbook["Orders"]["B2"].data_type = "s"
    workbook.save(first)

    result = ExcelBatchTools.create_reconciliation_report(
        [first, second], "Orders", "SKU", ["Status"],
    )
    mismatch = load_workbook(result["output_file"], data_only=False)["Mismatches"]

    assert mismatch["C2"].value == '=HYPERLINK("https://example.com","click")'
    assert mismatch["C2"].data_type == "s"


def test_consolidate_workbooks_preserves_native_date_values(tmp_path):
    from datetime import date
    from openpyxl import load_workbook
    source = make_workbook(
        tmp_path / "dates.xlsx",
        [["SKU", "Dispatch Date"], ["A1", date(2026, 12, 31)]],
    )

    result = ExcelBatchTools.consolidate_workbooks([source], "Orders")
    output = load_workbook(result["output_file"], data_only=True)["Consolidated Data"]

    # Excel stores dates as serial numbers; openpyxl reloads date-only
    # cells as midnight datetimes. The date format preserves date-only display.
    assert output["B2"].value.date() == date(2026, 12, 31)
    assert output["B2"].number_format == "yyyy-mm-dd"



def test_audit_stock_movement_calculates_closing_variance_and_tolerance(tmp_path):
    source = make_workbook(
        tmp_path / "stock.xlsx",
        [
            ["SKU", "Opening", "Inward", "Outward", "Closing"],
            ["SKU-1", 10, 5, 3, 12],
            ["SKU-2", 8, 0, 2, 5],
            ["SKU-3", 4, 1, 1, 4.5],
        ],
    )

    result = ExcelBatchTools.audit_stock_movement(
        [source], "Orders", "SKU", "Opening", "Inward", "Outward", "Closing",
        tolerance=0.5,
    )

    assert result["row_count"] == 3
    assert result["exact_match_count"] == 1
    assert result["shortage_count"] == 1
    assert result["surplus_count"] == 0
    assert result["within_tolerance_count"] == 1
    assert result["records"][1]["variance"] == -1
    assert result["source_files_unchanged"] is True


def test_audit_stock_movement_flags_duplicate_blank_keys_and_invalid_quantities(tmp_path):
    source = make_workbook(
        tmp_path / "quality.xlsx",
        [
            ["SKU", "Opening", "Inward", "Outward", "Closing"],
            ["SKU-1", 10, 2, 1, 11],
            ["SKU-1", 5, 0, 0, 5],
            ["", 2, 1, 0, 3],
            ["SKU-4", "unknown", 0, 0, 1],
        ],
    )

    result = ExcelBatchTools.audit_stock_movement(
        [source], "Orders", "SKU", "Opening", "Inward", "Outward", "Closing",
    )

    assert result["duplicate_sku_count"] == 1
    assert result["blank_sku_count"] == 1
    assert result["invalid_quantity_count"] == 1
    assert result["exception_count"] == 3
    assert result["records"][0]["status"] == "MATCH"
    assert result["records"][3]["status"] == "INVALID_QUANTITY"


def test_audit_stock_movement_supports_six_workbooks_and_reports_each_file(tmp_path):
    paths = [
        make_workbook(
            tmp_path / f"stock-{index}.xlsx",
            [["SKU", "Opening", "Inward", "Outward", "Closing"], [f"S{index}", 5, 2, 1, 6]],
        )
        for index in range(6)
    ]

    result = ExcelBatchTools.audit_stock_movement(
        paths, "Orders", "SKU", "Opening", "Inward", "Outward", "Closing",
    )

    assert result["file_count"] == 6
    assert result["row_count"] == 6
    assert result["file_summaries"][0]["file_name"] == "stock-0.xlsx"
    assert all(item["variance_count"] == 0 for item in result["file_summaries"])


def test_audit_stock_movement_rejects_invalid_tolerance_headers_and_row_limits(tmp_path):
    source = make_workbook(
        tmp_path / "bad.xlsx",
        [["SKU", "Opening", "Inward", "Outward", "Closing"], ["S1", 1, 1, 0, 2]],
    )

    with pytest.raises(ValueError, match="tolerance"):
        ExcelBatchTools.audit_stock_movement(
            [source], "Orders", "SKU", "Opening", "Inward", "Outward", "Closing",
            tolerance=-1,
        )
    with pytest.raises(ValueError, match="Unknown column"):
        ExcelBatchTools.audit_stock_movement(
            [source], "Orders", "AWB", "Opening", "Inward", "Outward", "Closing",
        )
    with pytest.raises(ValueError, match="row limit"):
        ExcelBatchTools.audit_stock_movement(
            [source], "Orders", "SKU", "Opening", "Inward", "Outward", "Closing",
            max_rows=0,
        )


def test_audit_stock_movement_rejects_non_finite_values_and_formula_cells(tmp_path):
    from openpyxl import load_workbook
    source = make_workbook(
        tmp_path / "unsafe-values.xlsx",
        [
            ["SKU", "Opening", "Inward", "Outward", "Closing"],
            ["S1", float("inf"), 1, 0, 2],
            ["S2", 1, "=1+1", 0, 2],
        ],
    )

    result = ExcelBatchTools.audit_stock_movement(
        [source], "Orders", "SKU", "Opening", "Inward", "Outward", "Closing",
    )

    assert result["invalid_quantity_count"] == 2
    assert all(item["status"] == "INVALID_QUANTITY" for item in result["records"])
    assert load_workbook(source, data_only=False)["Orders"]["C3"].data_type == "f"



def test_audit_stock_movement_marks_arithmetic_overflow_invalid(tmp_path):
    source = make_workbook(
        tmp_path / "overflow.xlsx",
        [
            ["SKU", "Opening", "Inward", "Outward", "Closing"],
            ["S1", 1e308, 1e308, 0, 1],
        ],
    )

    result = ExcelBatchTools.audit_stock_movement(
        [source], "Orders", "SKU", "Opening", "Inward", "Outward", "Closing",
    )

    assert result["invalid_quantity_count"] == 1
    assert result["records"][0]["status"] == "INVALID_QUANTITY"
    assert result["records"][0]["expected_closing"] is None



def test_audit_stock_movement_does_not_skip_rows_with_other_data(tmp_path):
    source = make_workbook(
        tmp_path / "notes.xlsx",
        [
            ["SKU", "Opening", "Inward", "Outward", "Closing", "Notes"],
            ["", None, None, None, None, "Needs SKU mapping"],
        ],
    )

    result = ExcelBatchTools.audit_stock_movement(
        [source], "Orders", "SKU", "Opening", "Inward", "Outward", "Closing",
    )

    assert result["row_count"] == 1
    assert result["blank_sku_count"] == 1
    assert result["invalid_quantity_count"] == 1
    assert result["blank_rows_skipped"] == 0
    assert result["records"][0]["status"] == "INVALID_QUANTITY"



@pytest.mark.parametrize("max_cells", [True, False, 0, -1, 501, 1.5, "500", None])
def test_batch_read_range_rejects_invalid_cell_limits(tmp_path, max_cells):
    source = make_workbook(tmp_path / "source.xlsx", [["ID"]])
    with pytest.raises(ValueError, match="between 1 and 500"):
        ExcelBatchTools.read_range(
            [source], "Orders", "A1", max_cells=max_cells,
        )


def test_batch_read_range_accepts_the_maximum_cell_limit(tmp_path):
    source = make_workbook(tmp_path / "source.xlsx", [["ID"]])
    result = ExcelBatchTools.read_range(
        [source], "Orders", "A1:Y20", max_cells=500,
    )
    assert result["workbooks"][0]["rows"][0][0] == "ID"
