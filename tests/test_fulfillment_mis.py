from datetime import date
from openpyxl import Workbook, load_workbook
import pytest

from manisha.tools.fulfillment_mis import analyze_courier_mis, export_courier_mis_report


def make_register(path, rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Shipments"
    sheet.append(["Order ID", "Courier", "Order Date", "Status", "RTO Reason"])
    for row in rows:
        sheet.append(row)
    workbook.save(path)
    return path


def analyze(path, **overrides):
    options = {
        "sheet": "Shipments",
        "order_id_column": "Order ID",
        "courier_column": "Courier",
        "order_date_column": "Order Date",
        "status_column": "Status",
        "rto_reason_column": "RTO Reason",
        "as_of_date": "2026-12-31",
    }
    options.update(overrides)
    return analyze_courier_mis(path, **options)


def test_daily_weekly_monthly_mis_uses_order_date_and_iso_week(tmp_path):
    path = make_register(tmp_path / "mis.xlsx", [
        ["O1", "BlueDart", date(2026, 12, 30), "Delivered", ""],
        ["O2", "BlueDart", date(2026, 12, 31), "RTO", "Customer unavailable"],
        ["O3", "Delhivery", date(2026, 11, 2), "NDR", ""],
    ])
    result = analyze(path)
    assert len(result["daily_mis"]) == 3
    assert {item["period"] for item in result["weekly_mis"]} == {"2026-W45", "2026-W53"}
    assert {item["period"] for item in result["monthly_mis"]} == {"2026-11", "2026-12"}


def test_rto_reasons_are_grouped_and_blank_reason_is_explicit(tmp_path):
    path = make_register(tmp_path / "rto.xlsx", [
        ["O1", "A", date(2026, 12, 1), "RTO", "Customer unavailable"],
        ["O2", "A", date(2026, 12, 2), "RTO", "Customer unavailable"],
        ["O3", "B", date(2026, 12, 3), "RTO", ""],
        ["O4", "B", date(2026, 12, 4), "Delivered", "Wrong address"],
    ])
    result = analyze(path)
    assert result["rto_reasons"] == [
        {"reason": "Customer unavailable", "count": 2},
        {"reason": "Unspecified", "count": 1},
    ]


def test_courier_ranking_uses_rto_rate_then_delivery_rate(tmp_path):
    path = make_register(tmp_path / "couriers.xlsx", [
        ["O1", "Alpha", date(2026, 12, 1), "Delivered", ""],
        ["O2", "Alpha", date(2026, 12, 2), "RTO", "Refused"],
        ["O3", "Beta", date(2026, 12, 3), "Delivered", ""],
        ["O4", "Beta", date(2026, 12, 4), "Delivered", ""],
    ])
    result = analyze(path)
    assert result["courier_ranking"][0]["courier"] == "Beta"
    alpha = next(item for item in result["courier_ranking"] if item["courier"] == "Alpha")
    assert alpha["rto_rate_pct"] == 50.0
    assert alpha["delivery_rate_pct"] == 50.0


def test_invalid_and_future_dates_are_counted_and_excluded_from_periods(tmp_path):
    path = make_register(tmp_path / "quality.xlsx", [
        ["O1", "A", date(2026, 12, 1), "Delivered", ""],
        ["O2", "A", "bad-date", "In Transit", ""],
        ["O3", "B", date(2027, 1, 1), "RTO", "Other"],
    ])
    result = analyze(path)
    assert result["invalid_order_date_count"] == 2
    assert sum(item["orders"] for item in result["daily_mis"]) == 1


def test_validation_rejects_missing_headers_bad_date_and_row_limit(tmp_path):
    path = make_register(tmp_path / "invalid.xlsx", [])
    with pytest.raises(ValueError):
        analyze(path, rto_reason_column="Missing")
    with pytest.raises(ValueError):
        analyze(path, as_of_date="not-a-date")
    with pytest.raises(ValueError):
        analyze(path, max_rows=100001)


def test_formula_date_is_not_recalculated_and_source_is_read_only(tmp_path):
    path = make_register(tmp_path / "formula.xlsx", [
        ["O1", "A", "=TODAY()", "In Transit", ""],
    ])
    before = path.read_bytes()
    result = analyze(path)
    assert result["invalid_order_date_count"] == 1
    assert path.read_bytes() == before


def test_report_is_seven_sheets_collision_safe_and_literal_safe(tmp_path):
    formula_like = '=HYPERLINK("https://example.invalid","click")'
    path = make_register(tmp_path / "report.xlsx", [
        ["O1", formula_like, date(2026, 12, 1), "RTO", formula_like],
    ])
    existing = tmp_path / "report_Courier_MIS.xlsx"
    existing.write_bytes(b"preserve")
    result = export_courier_mis_report(
        path, sheet="Shipments", order_id_column="Order ID",
        courier_column="Courier", order_date_column="Order Date",
        status_column="Status", rto_reason_column="RTO Reason",
        as_of_date="2026-12-31",
    )
    workbook = load_workbook(result["report_path"], data_only=False)
    assert workbook.sheetnames == [
        "Summary", "Daily MIS", "Weekly MIS", "Monthly MIS",
        "Courier Ranking", "RTO Reasons", "Shipment Details",
    ]
    assert workbook["Shipment Details"]["C2"].data_type == "s"
    assert workbook["RTO Reasons"]["A2"].data_type == "s"
    assert existing.read_bytes() == b"preserve"
    workbook.close()



def test_undelivered_and_failed_delivery_are_not_counted_as_delivered(tmp_path):
    path = make_register(tmp_path / "delivery-status.xlsx", [
        ["O1", "A", date(2026, 12, 1), "Undelivered", ""],
        ["O2", "A", date(2026, 12, 2), "Not Delivered", ""],
        ["O3", "B", date(2026, 12, 3), "Delivery Failed", ""],
        ["O4", "B", date(2026, 12, 4), "Delivered", ""],
    ])
    result = analyze(path)
    assert result["delivered_count"] == 1
    assert result["exception_count"] == 3
