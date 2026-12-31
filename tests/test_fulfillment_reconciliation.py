from openpyxl import Workbook
import pytest

from manisha.tools.fulfillment_reconciliation import reconcile_fulfillment_flow


def make_book(path, headers, rows, sheet="Data"):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = sheet
    worksheet.append(headers)
    for row in rows:
        worksheet.append(row)
    workbook.save(path)
    return path


def build_three_stage_files(tmp_path):
    orders = make_book(
        tmp_path / "orders.xlsx",
        ["Order ID", "Order Qty"],
        [["A1", 2], ["A2", 1], ["A3", 3]],
    )
    dispatch = make_book(
        tmp_path / "dispatch.xlsx",
        ["Order ID", "AWB", "Dispatch Qty", "Dispatch Status"],
        [["A1", "AW1", 2, "Shipped"], ["A2", "AW2", 1, "Shipped"]],
    )
    delivery = make_book(
        tmp_path / "delivery.xlsx",
        ["AWB", "Delivered Qty", "Delivery Status"],
        [["AW1", 2, "Delivered"], ["AW2", 0, "RTO"]],
    )
    return orders, dispatch, delivery


def run_flow(paths, **overrides):
    options = {
        "orders_sheet": "Data",
        "orders_key_column": "Order ID",
        "orders_quantity_column": "Order Qty",
        "dispatch_sheet": "Data",
        "dispatch_order_column": "Order ID",
        "dispatch_awb_column": "AWB",
        "dispatch_quantity_column": "Dispatch Qty",
        "dispatch_status_column": "Dispatch Status",
        "delivery_sheet": "Data",
        "delivery_awb_column": "AWB",
        "delivery_quantity_column": "Delivered Qty",
        "delivery_status_column": "Delivery Status",
        "orders_file_index": 0,
        "dispatch_file_index": 1,
        "delivery_file_index": 2,
        "tolerance": 0,
    }
    options.update(overrides)
    return reconcile_fulfillment_flow(paths, **options)


def test_reconciles_order_dispatch_delivery_and_quantity_variance(tmp_path):
    paths = build_three_stage_files(tmp_path)

    result = run_flow(paths)

    assert result["order_count"] == 3
    assert result["dispatched_order_count"] == 2
    assert result["delivered_order_count"] == 1
    assert result["pending_dispatch_count"] == 1
    assert result["not_delivered_count"] == 1
    assert result["quantity_mismatch_count"] == 1
    assert result["records"][0]["status"] == "DELIVERED"
    assert result["records"][1]["status"] == "DELIVERY_EXCEPTION"
    assert result["records"][1]["delivery_quantity_variance"] == -1
    assert result["records"][2]["status"] == "PENDING_DISPATCH"
    assert result["source_files_unchanged"] is True


def test_reports_dispatch_without_delivery_and_non_delivered_status(tmp_path):
    orders = make_book(tmp_path / "o.xlsx", ["Order", "Qty"], [["B1", 4]])
    dispatch = make_book(
        tmp_path / "d.xlsx", ["Order", "AWB", "Qty", "Status"], [["B1", "BW1", 4, "Shipped"]]
    )
    delivery = make_book(tmp_path / "v.xlsx", ["AWB", "Qty", "Status"], [])

    result = run_flow(
        [orders, dispatch, delivery],
        orders_key_column="Order",
        orders_quantity_column="Qty",
        dispatch_order_column="Order",
        dispatch_quantity_column="Qty",
        dispatch_status_column="Status",
        delivery_quantity_column="Qty",
        delivery_status_column="Status",
    )

    assert result["not_delivered_count"] == 1
    assert result["records"][0]["status"] == "IN_TRANSIT_OR_NOT_DELIVERED"
    assert result["records"][0]["delivery_status"] is None


def test_duplicate_keys_are_reported_and_excluded_from_matching(tmp_path):
    orders = make_book(
        tmp_path / "o.xlsx", ["Order", "Qty"], [["D1", 1], ["D1", 2]]
    )
    dispatch = make_book(
        tmp_path / "d.xlsx", ["Order", "AWB", "Qty", "Status"],
        [["D1", "DW1", 1, "Shipped"], ["D2", "DW2", 2, "Shipped"]],
    )
    delivery = make_book(
        tmp_path / "v.xlsx", ["AWB", "Qty", "Status"],
        [["DW1", 1, "Delivered"], ["DW1", 1, "Delivered"], ["DW2", 2, "Delivered"]],
    )

    result = run_flow(
        [orders, dispatch, delivery],
        orders_key_column="Order",
        orders_quantity_column="Qty",
        dispatch_order_column="Order",
        dispatch_quantity_column="Qty",
        dispatch_status_column="Status",
        delivery_quantity_column="Qty",
        delivery_status_column="Status",
    )

    assert result["duplicate_order_key_count"] == 1
    assert result["duplicate_dispatch_order_count"] == 0
    assert result["duplicate_delivery_awb_count"] == 1
    assert result["records"][0]["status"] == "DATA_EXCEPTION"
    assert result["records"][0]["delivery_status"] is None


def test_duplicate_dispatch_order_and_blank_keys_are_counted(tmp_path):
    orders = make_book(
        tmp_path / "o.xlsx", ["Order", "Qty"], [["E1", 1], ["", 2]]
    )
    dispatch = make_book(
        tmp_path / "d.xlsx", ["Order", "AWB", "Qty", "Status"],
        [["E1", "EW1", 1, "Shipped"], ["E1", "EW2", 1, "Shipped"], ["", "EW3", 1, "Shipped"]],
    )
    delivery = make_book(tmp_path / "v.xlsx", ["AWB", "Qty", "Status"], [["EW1", 1, "Delivered"]])

    result = run_flow(
        [orders, dispatch, delivery],
        orders_key_column="Order",
        orders_quantity_column="Qty",
        dispatch_order_column="Order",
        dispatch_quantity_column="Qty",
        dispatch_status_column="Status",
        delivery_quantity_column="Qty",
        delivery_status_column="Status",
    )

    assert result["duplicate_dispatch_order_count"] == 1
    assert result["blank_order_key_count"] == 1
    assert result["blank_dispatch_order_count"] == 1


def test_formula_text_and_invalid_quantities_are_not_evaluated(tmp_path):
    orders = make_book(tmp_path / "o.xlsx", ["Order", "Qty"], [["F1", "=1+1"]])
    dispatch = make_book(
        tmp_path / "d.xlsx", ["Order", "AWB", "Qty", "Status"], [["F1", "FW1", 2, "Shipped"]]
    )
    delivery = make_book(
        tmp_path / "v.xlsx", ["AWB", "Qty", "Status"], [["FW1", 2, "Delivered"]]
    )

    result = run_flow(
        [orders, dispatch, delivery],
        orders_key_column="Order",
        orders_quantity_column="Qty",
        dispatch_order_column="Order",
        dispatch_quantity_column="Qty",
        dispatch_status_column="Status",
        delivery_quantity_column="Qty",
        delivery_status_column="Status",
    )

    assert result["invalid_order_quantity_count"] == 1
    assert result["records"][0]["status"] == "DATA_EXCEPTION"
    assert result["records"][0]["ordered_quantity"] is None


def test_supports_selected_role_indices_with_up_to_six_workbooks(tmp_path):
    files = build_three_stage_files(tmp_path)
    extras = [
        make_book(tmp_path / f"extra-{i}.xlsx", ["ID"], [[f"X{i}"]])
        for i in range(3)
    ]

    result = run_flow(
        [*extras[:1], files[0], extras[1], files[1], extras[2], files[2]],
        orders_file_index=1,
        dispatch_file_index=3,
        delivery_file_index=5,
    )

    assert result["selected_file_count"] == 6
    assert result["order_count"] == 3


def test_rejects_invalid_role_indices_and_duplicate_role_selection(tmp_path):
    paths = build_three_stage_files(tmp_path)

    with pytest.raises(ValueError, match="distinct"):
        run_flow(paths, dispatch_file_index=0)
    with pytest.raises(ValueError, match="index"):
        run_flow(paths, delivery_file_index=9)


def test_rejects_invalid_tolerance_and_missing_columns(tmp_path):
    paths = build_three_stage_files(tmp_path)

    with pytest.raises(ValueError, match="tolerance"):
        run_flow(paths, tolerance=-1)
    with pytest.raises(ValueError, match="Unknown column"):
        run_flow(paths, orders_quantity_column="Not a column")



def test_duplicate_dispatch_awb_is_not_matched_to_delivery(tmp_path):
    orders = make_book(tmp_path / "o.xlsx", ["Order", "Qty"], [["G1", 1], ["G2", 1]])
    dispatch = make_book(
        tmp_path / "d.xlsx", ["Order", "AWB", "Qty", "Status"],
        [["G1", "GW1", 1, "Shipped"], ["G2", "GW1", 1, "Shipped"]],
    )
    delivery = make_book(tmp_path / "v.xlsx", ["AWB", "Qty", "Status"], [["GW1", 2, "Delivered"]])

    result = run_flow(
        [orders, dispatch, delivery],
        orders_key_column="Order", orders_quantity_column="Qty",
        dispatch_order_column="Order", dispatch_quantity_column="Qty",
        dispatch_status_column="Status", delivery_quantity_column="Qty",
        delivery_status_column="Status",
    )

    assert result["duplicate_dispatch_awb_count"] == 1
    assert result["delivered_order_count"] == 0
    assert all(item["status"] == "DATA_EXCEPTION" for item in result["records"])
    assert all(item["delivery_status"] is None for item in result["records"])


def test_blank_dispatch_awb_is_reported_as_data_exception(tmp_path):
    orders = make_book(tmp_path / "o.xlsx", ["Order", "Qty"], [["H1", 1]])
    dispatch = make_book(
        tmp_path / "d.xlsx", ["Order", "AWB", "Qty", "Status"], [["H1", "", 1, "Shipped"]]
    )
    delivery = make_book(tmp_path / "v.xlsx", ["AWB", "Qty", "Status"], [])

    result = run_flow(
        [orders, dispatch, delivery],
        orders_key_column="Order", orders_quantity_column="Qty",
        dispatch_order_column="Order", dispatch_quantity_column="Qty",
        dispatch_status_column="Status", delivery_quantity_column="Qty",
        delivery_status_column="Status",
    )

    assert result["blank_dispatch_awb_count"] == 1
    assert result["records"][0]["blank_dispatch_awb"] is True
    assert result["records"][0]["status"] == "DATA_EXCEPTION"



def test_create_fulfillment_mis_report_writes_summary_details_and_quality_sheets(tmp_path):
    from openpyxl import load_workbook
    from manisha.tools.fulfillment_reconciliation import create_fulfillment_mis_report

    paths = build_three_stage_files(tmp_path)
    result = create_fulfillment_mis_report(
        paths,
        orders_sheet="Data", orders_key_column="Order ID", orders_quantity_column="Order Qty",
        dispatch_sheet="Data", dispatch_order_column="Order ID", dispatch_awb_column="AWB",
        dispatch_quantity_column="Dispatch Qty", dispatch_status_column="Dispatch Status",
        delivery_sheet="Data", delivery_awb_column="AWB", delivery_quantity_column="Delivered Qty",
        delivery_status_column="Delivery Status",
    )

    report = load_workbook(result["report_path"], data_only=False)
    assert report.sheetnames == ["Summary", "Order Details", "Data Quality"]
    assert report["Order Details"].max_row == 4
    assert report["Data Quality"].max_column == 6
    assert report["Data Quality"]["F2"].value == 0
    assert report["Summary"]["B5"].value == 3
    assert report["Order Details"]["Q2"].value == "DELIVERED"
    assert result["report_created_without_overwriting"] is True
    report.close()


def test_fulfillment_mis_report_never_overwrites_existing_file(tmp_path):
    from manisha.tools.fulfillment_reconciliation import create_fulfillment_mis_report

    paths = build_three_stage_files(tmp_path)
    existing = tmp_path / "orders_Fulfillment_MIS.xlsx"
    existing.write_bytes(b"keep this file")

    result = create_fulfillment_mis_report(
        paths,
        orders_sheet="Data", orders_key_column="Order ID", orders_quantity_column="Order Qty",
        dispatch_sheet="Data", dispatch_order_column="Order ID", dispatch_awb_column="AWB",
        dispatch_quantity_column="Dispatch Qty", dispatch_status_column="Dispatch Status",
        delivery_sheet="Data", delivery_awb_column="AWB", delivery_quantity_column="Delivered Qty",
        delivery_status_column="Delivery Status",
    )

    assert existing.read_bytes() == b"keep this file"
    assert result["report_path"].endswith("orders_Fulfillment_MIS (2).xlsx")



def test_fulfillment_mis_report_writes_formula_like_identifiers_as_literal_text(tmp_path):
    from openpyxl import load_workbook
    from manisha.tools.fulfillment_reconciliation import create_fulfillment_mis_report

    order_id = "=HYPERLINK(\"https://example.invalid\",\"click\")"
    orders = make_book(tmp_path / "o.xlsx", ["Order", "Qty"], [[order_id, 1]])
    dispatch = make_book(
        tmp_path / "d.xlsx", ["Order", "AWB", "Qty", "Status"],
        [[order_id, "IW1", 1, "Shipped"]],
    )
    delivery = make_book(
        tmp_path / "v.xlsx", ["AWB", "Qty", "Status"], [["IW1", 1, "Delivered"]]
    )

    result = create_fulfillment_mis_report(
        [orders, dispatch, delivery],
        orders_sheet="Data", orders_key_column="Order", orders_quantity_column="Qty",
        dispatch_sheet="Data", dispatch_order_column="Order", dispatch_awb_column="AWB",
        dispatch_quantity_column="Qty", dispatch_status_column="Status",
        delivery_sheet="Data", delivery_awb_column="AWB", delivery_quantity_column="Qty",
        delivery_status_column="Status",
    )

    report = load_workbook(result["report_path"], data_only=False)
    cell = report["Order Details"]["A2"]
    assert cell.value == order_id
    assert cell.data_type == "s"
    report.close()



def test_cancelled_dispatch_is_not_counted_as_dispatched_or_delivered(tmp_path):
    orders = make_book(tmp_path / "o.xlsx", ["Order", "Qty"], [["C1", 1]])
    dispatch = make_book(
        tmp_path / "d.xlsx", ["Order", "AWB", "Qty", "Status"],
        [["C1", "CW1", 1, "Cancelled"]],
    )
    delivery = make_book(tmp_path / "v.xlsx", ["AWB", "Qty", "Status"], [["CW1", 1, "Delivered"]])

    result = run_flow(
        [orders, dispatch, delivery],
        orders_key_column="Order", orders_quantity_column="Qty",
        dispatch_order_column="Order", dispatch_quantity_column="Qty",
        dispatch_status_column="Status", delivery_quantity_column="Qty",
        delivery_status_column="Status",
    )

    assert result["dispatched_order_count"] == 0
    assert result["delivered_order_count"] == 0
    assert result["dispatch_exception_count"] == 1
    assert result["records"][0]["status"] == "DISPATCH_EXCEPTION"
    assert result["records"][0]["delivery_status"] is None
