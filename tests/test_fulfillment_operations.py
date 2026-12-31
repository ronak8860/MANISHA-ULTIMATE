from datetime import date
from openpyxl import Workbook, load_workbook
import pytest

from manisha.tools.fulfillment_operations import (
    analyze_fulfillment_operations,
    export_fulfillment_operations_dashboard,
)


def make_shipments(path, rows, sheet="Shipments"):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = sheet
    worksheet.append([
        "Order ID", "AWB", "Courier", "Order Date", "SLA Due",
        "Dispatch Date", "Delivered Date", "Status",
    ])
    for row in rows:
        worksheet.append(row)
    workbook.save(path)
    return path


def analyze(path, **overrides):
    options = {
        "sheet": "Shipments",
        "order_id_column": "Order ID",
        "awb_column": "AWB",
        "courier_column": "Courier",
        "order_date_column": "Order Date",
        "sla_due_column": "SLA Due",
        "dispatch_date_column": "Dispatch Date",
        "delivered_date_column": "Delivered Date",
        "status_column": "Status",
        "as_of_date": "2026-12-31",
    }
    options.update(overrides)
    return analyze_fulfillment_operations(path, **options)


def test_daily_sla_metrics_and_breach_calculation(tmp_path):
    path = make_shipments(tmp_path / "shipments.xlsx", [
        ["O1", "A1", "BlueDart", date(2026, 12, 29), date(2026, 12, 30),
         date(2026, 12, 29), date(2026, 12, 30), "Delivered"],
        ["O2", "A2", "BlueDart", date(2026, 12, 29), date(2026, 12, 30),
         date(2026, 12, 30), None, "In Transit"],
        ["O3", "A3", "Delhivery", date(2026, 12, 30), date(2026, 12, 30),
         date(2026, 12, 30), date(2026, 12, 31), "Delivered"],
    ])

    result = analyze(path)

    assert result["total_shipments"] == 3
    assert result["delivered_count"] == 2
    assert result["sla_breach_count"] == 1
    daily = next(item for item in result["daily_sla"] if item["date"] == "2026-12-29")
    assert daily["orders"] == 2
    assert daily["sla_breaches"] == 1


def test_open_shipment_aging_uses_as_of_date_and_age_buckets(tmp_path):
    path = make_shipments(tmp_path / "aging.xlsx", [
        ["O1", "A1", "Courier X", date(2026, 12, 20), date(2027, 1, 5),
         date(2026, 12, 20), None, "In Transit"],
        ["O2", "A2", "Courier X", date(2026, 12, 27), date(2027, 1, 5),
         date(2026, 12, 27), None, "In Transit"],
        ["O3", "A3", "Courier Y", date(2026, 12, 31), date(2027, 1, 5),
         date(2026, 12, 31), None, "In Transit"],
    ])

    result = analyze(path)

    buckets = {item["bucket"]: item["count"] for item in result["aging_buckets"]}
    assert buckets["8+"] == 1
    assert buckets["3-5"] == 1
    assert buckets["0-2"] == 1


def test_courier_exception_and_rto_metrics_are_grouped(tmp_path):
    path = make_shipments(tmp_path / "courier.xlsx", [
        ["O1", "A1", "BlueDart", date(2026, 12, 28), date(2026, 12, 30),
         date(2026, 12, 28), None, "NDR"],
        ["O2", "A2", "BlueDart", date(2026, 12, 28), date(2026, 12, 30),
         date(2026, 12, 28), None, "RTO In Transit"],
        ["O3", "A3", "Delhivery", date(2026, 12, 28), date(2026, 12, 30),
         date(2026, 12, 28), None, "Lost"],
    ])

    result = analyze(path)

    couriers = {item["courier"]: item for item in result["courier_summary"]}
    assert couriers["BlueDart"]["shipments"] == 2
    assert couriers["BlueDart"]["exceptions"] == 2
    assert couriers["BlueDart"]["rto"] == 1
    assert couriers["Delhivery"]["exceptions"] == 1
    assert result["rto_count"] == 1


def test_sla_status_uses_delivered_date_for_completed_shipments(tmp_path):
    path = make_shipments(tmp_path / "sla.xlsx", [
        ["O1", "A1", "X", date(2026, 12, 29), date(2026, 12, 30),
         date(2026, 12, 29), date(2026, 12, 30), "Delivered"],
        ["O2", "A2", "X", date(2026, 12, 29), date(2026, 12, 30),
         date(2026, 12, 29), date(2026, 12, 31), "Delivered"],
        ["O3", "A3", "X", date(2026, 12, 29), date(2026, 12, 30),
         date(2026, 12, 29), None, "In Transit"],
    ])

    result = analyze(path)
    by_order = {item["order_id"]: item for item in result["records"]}

    assert by_order["O1"]["sla_status"] == "ON_TIME"
    assert by_order["O2"]["sla_status"] == "BREACHED"
    assert by_order["O3"]["sla_status"] == "BREACHED"


def test_duplicate_and_blank_identifiers_are_counted_without_deduplication(tmp_path):
    path = make_shipments(tmp_path / "keys.xlsx", [
        ["O1", "A1", "X", date(2026, 12, 29), date(2026, 12, 30), None, None, "NDR"],
        ["O1", "A1", "X", date(2026, 12, 29), date(2026, 12, 30), None, None, "NDR"],
        ["", "", "X", date(2026, 12, 29), date(2026, 12, 30), None, None, "Pending"],
    ])

    result = analyze(path)

    assert result["duplicate_order_id_count"] == 1
    assert result["duplicate_awb_count"] == 1
    assert result["blank_order_id_count"] == 1
    assert result["blank_awb_count"] == 1
    assert len(result["records"]) == 3


def test_invalid_dates_are_reported_and_not_used_in_sla_calculation(tmp_path):
    path = make_shipments(tmp_path / "bad_dates.xlsx", [
        ["O1", "A1", "X", "not-a-date", "also-bad", None, None, "In Transit"],
    ])

    result = analyze(path)

    assert result["invalid_date_count"] == 2
    assert result["records"][0]["sla_status"] == "UNKNOWN"
    assert result["records"][0]["date_exception"] is True


def test_rejects_missing_columns_invalid_as_of_date_and_row_limit(tmp_path):
    path = make_shipments(tmp_path / "invalid.xlsx", [])
    with pytest.raises(ValueError):
        analyze(path, order_id_column="Missing")
    with pytest.raises(ValueError):
        analyze(path, as_of_date="not-a-date")
    with pytest.raises(ValueError):
        analyze(path, max_rows=100001)


def test_formula_cells_are_not_recalculated_or_treated_as_dates(tmp_path):
    path = make_shipments(tmp_path / "formula.xlsx", [
        ["O1", "A1", "X", date(2026, 12, 29), "=TODAY()", None, None, "In Transit"],
    ])

    result = analyze(path)

    assert result["invalid_date_count"] == 1
    assert result["records"][0]["sla_status"] == "UNKNOWN"


def test_analysis_is_read_only_and_bounds_detail_samples(tmp_path):
    rows = [
        [f"O{i}", f"A{i}", "X", date(2026, 12, 31), date(2027, 1, 2),
         date(2026, 12, 31), None, "In Transit"]
        for i in range(1, 1004)
    ]
    path = make_shipments(tmp_path / "bounded.xlsx", rows)
    before = path.read_bytes()

    result = analyze(path)

    assert len(result["records"]) == 1000
    assert result["records_truncated"] is True
    assert result["total_shipments"] == 1003
    assert next(item for item in result["aging_buckets"] if item["bucket"] == "0-2")["count"] == 1003
    assert path.read_bytes() == before


def test_dashboard_export_creates_five_sheets_and_never_overwrites(tmp_path):
    path = make_shipments(tmp_path / "ops.xlsx", [
        ["O1", "A1", "BlueDart", date(2026, 12, 29), date(2026, 12, 30),
         date(2026, 12, 29), None, "NDR"],
        ["O2", "A2", "Delhivery", date(2026, 12, 30), date(2026, 12, 31),
         date(2026, 12, 30), date(2026, 12, 31), "Delivered"],
    ])
    existing = tmp_path / "ops_Fulfillment_Operations.xlsx"
    existing.write_bytes(b"keep")

    result = export_fulfillment_operations_dashboard(
        path,
        sheet="Shipments", order_id_column="Order ID", awb_column="AWB",
        courier_column="Courier", order_date_column="Order Date",
        sla_due_column="SLA Due", dispatch_date_column="Dispatch Date",
        delivered_date_column="Delivered Date", status_column="Status",
        as_of_date="2026-12-31",
    )

    report = load_workbook(result["report_path"], data_only=False)
    assert report.sheetnames == [
        "Summary", "Daily SLA", "Courier Exceptions", "Aging & RTO", "Shipment Details"
    ]
    assert report["Summary"]["B5"].value == 2
    assert len(report["Summary"]._charts) == 1
    assert len(report["Courier Exceptions"]._charts) == 1
    assert existing.read_bytes() == b"keep"
    assert result["report_created_without_overwriting"] is True
    report.close()


def test_formula_like_identifiers_are_literal_in_dashboard_export(tmp_path):
    order_id = '=HYPERLINK("https://example.invalid","click")'
    path = make_shipments(tmp_path / "formula_text.xlsx", [
        [order_id, "A1", "X", date(2026, 12, 29), date(2026, 12, 30),
         date(2026, 12, 29), None, "NDR"],
    ])

    result = export_fulfillment_operations_dashboard(
        path,
        sheet="Shipments", order_id_column="Order ID", awb_column="AWB",
        courier_column="Courier", order_date_column="Order Date",
        sla_due_column="SLA Due", dispatch_date_column="Dispatch Date",
        delivered_date_column="Delivered Date", status_column="Status",
        as_of_date="2026-12-31",
    )

    report = load_workbook(result["report_path"], data_only=False)
    cell = report["Shipment Details"]["A2"]
    assert cell.value == order_id
    assert cell.data_type == "s"
    report.close()



def test_rto_return_date_is_not_counted_as_customer_delivery(tmp_path):
    path = make_shipments(tmp_path / "rto_return.xlsx", [
        ["O1", "A1", "Courier R", date(2026, 12, 20), date(2026, 12, 25),
         date(2026, 12, 21), date(2026, 12, 29), "RTO Delivered"],
    ])

    result = analyze(path)

    assert result["rto_count"] == 1
    assert result["delivered_count"] == 0
    assert result["records"][0]["delivered_to_customer"] is False
    assert result["records"][0]["sla_status"] == "BREACHED"
    assert result["aging_buckets"][-1]["rto_count"] == 1


def test_ageing_rto_aggregates_cover_rows_beyond_detail_sample(tmp_path):
    rows = [
        [f"O{i}", f"A{i}", "RTO Courier", date(2026, 12, 31), date(2027, 1, 3),
         date(2026, 12, 31), None, "RTO In Transit"]
        for i in range(1, 1004)
    ]
    path = make_shipments(tmp_path / "rto_bounded.xlsx", rows)

    result = analyze(path)

    bucket = next(item for item in result["aging_buckets"] if item["bucket"] == "0-2")
    assert bucket["count"] == 1003
    assert bucket["rto_count"] == 1003



def test_invalid_date_sequence_is_flagged_even_when_age_is_positive(tmp_path):
    path = make_shipments(tmp_path / "sequence.xlsx", [
        ["O1", "A1", "X", date(2026, 12, 20), date(2026, 12, 19),
         date(2026, 12, 21), None, "In Transit"],
    ])

    result = analyze(path)

    assert result["invalid_date_count"] == 1
    assert result["records"][0]["date_exception"] is True
    assert result["records"][0]["sla_status"] == "UNKNOWN"



def test_iso_datetime_text_is_supported_for_as_of_date(tmp_path):
    path = make_shipments(tmp_path / "iso_datetime.xlsx", [
        ["O1", "A1", "X", "2026-12-31T08:00:00Z", "2027-01-02",
         "2026-12-31", None, "In Transit"],
    ])

    result = analyze(path, as_of_date="2026-12-31T23:59:00Z")

    assert result["as_of_date"] == "2026-12-31"
    assert result["records"][0]["sla_status"] == "OPEN"


def test_date_parser_does_not_accept_valid_prefix_with_trailing_garbage(tmp_path):
    path = make_shipments(tmp_path / "date_suffix.xlsx", [
        ["O1", "A1", "X", date(2026, 12, 29), "2026-12-30garbage",
         None, None, "In Transit"],
    ])

    result = analyze(path)

    assert result["invalid_date_count"] == 1
    assert result["records"][0]["sla_status"] == "UNKNOWN"



def test_future_order_and_delivery_dates_are_flagged_against_as_of_date(tmp_path):
    path = make_shipments(tmp_path / "future_dates.xlsx", [
        ["O1", "A1", "X", date(2027, 1, 1), date(2027, 1, 3),
         date(2027, 1, 1), date(2027, 1, 2), "Delivered"],
    ])

    result = analyze(path, as_of_date="2026-12-31")

    assert result["invalid_date_count"] == 1
    assert result["records"][0]["date_exception"] is True
    assert result["records"][0]["sla_status"] == "UNKNOWN"
