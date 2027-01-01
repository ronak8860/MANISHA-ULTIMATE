import pytest

from manisha.core.digital_twin import (
    simulate_delivery_delay, simulate_inventory_replenishment,
    simulate_process_improvement, simulate_workload_capacity,
)


def test_inventory_simulation_calculates_reorder_point_and_suggested_order():
    result = simulate_inventory_replenishment(
        sku="SKU-101", on_hand=80, daily_demand=10, lead_time_days=7,
        safety_stock=20, review_period_days=7,
    )
    assert result["stock_cover_days"] == 8
    assert result["reorder_point"] == 90
    assert result["recommended_order_qty"] == 80
    assert result["simulation_only"] is True


@pytest.mark.parametrize("value", [-1, True, "10", 1.5])
def test_inventory_simulation_rejects_invalid_integer_inputs(value):
    with pytest.raises(ValueError):
        simulate_inventory_replenishment(
            sku="SKU-1", on_hand=value, daily_demand=10, lead_time_days=7,
            safety_stock=20, review_period_days=7,
        )


def test_inventory_simulation_rejects_zero_demand_and_blank_sku():
    with pytest.raises(ValueError):
        simulate_inventory_replenishment(
            sku="SKU-1", on_hand=10, daily_demand=0, lead_time_days=3,
            safety_stock=5, review_period_days=7,
        )
    with pytest.raises(ValueError):
        simulate_inventory_replenishment(
            sku=" ", on_hand=10, daily_demand=2, lead_time_days=3,
            safety_stock=5, review_period_days=7,
        )


def test_workload_simulation_calculates_capacity_shortfall_and_extra_hours():
    result = simulate_workload_capacity(
        orders=120, staff=3, units_per_person_hour=8, hours_available=4,
    )
    assert result["estimated_capacity"] == 96
    assert result["shortfall"] == 24
    assert result["additional_hours_needed"] == 1
    assert result["status"] == "CAPACITY_SHORTFALL"
    assert result["simulation_only"] is True


def test_workload_simulation_handles_zero_staff_without_division_by_zero():
    result = simulate_workload_capacity(
        orders=5, staff=0, units_per_person_hour=8, hours_available=4,
    )
    assert result["estimated_capacity"] == 0
    assert result["additional_hours_needed"] is None
    assert result["status"] == "CAPACITY_SHORTFALL"


def test_delivery_delay_simulation_uses_explicit_dates_and_never_mutates_shipment():
    result = simulate_delivery_delay(
        expected_delivery_date="2026-12-30", additional_delay_days=3,
        today="2026-12-31",
    )
    assert result["projected_delivery_date"] == "2027-01-02"
    assert result["baseline_days_late"] == 1
    assert result["projected_days_late"] == 0
    assert result["status"] == "NOT_YET_LATE"
    assert result["simulation_only"] is True


def test_process_improvement_estimates_time_savings_and_detects_regression():
    result = simulate_process_improvement(
        volume=100, current_seconds_per_unit=60, proposed_seconds_per_unit=45,
    )
    assert result["current_total_minutes"] == 100
    assert result["proposed_total_minutes"] == 75
    assert result["minutes_saved"] == 25
    assert result["time_change_percent"] == 25
    assert result["status"] == "IMPROVEMENT"


@pytest.mark.parametrize("kwargs", [
    {"orders": -1, "staff": 1, "units_per_person_hour": 2, "hours_available": 4},
    {"orders": 1, "staff": True, "units_per_person_hour": 2, "hours_available": 4},
    {"orders": 1, "staff": 1, "units_per_person_hour": 0, "hours_available": 4},
])
def test_workload_simulation_rejects_invalid_inputs(kwargs):
    with pytest.raises(ValueError):
        simulate_workload_capacity(**kwargs)


def test_delivery_delay_rejects_invalid_dates_and_negative_delay():
    with pytest.raises(ValueError):
        simulate_delivery_delay(
            expected_delivery_date="not-a-date", additional_delay_days=1, today="2026-12-30"
        )
    with pytest.raises(ValueError):
        simulate_delivery_delay(
            expected_delivery_date="2026-12-30", additional_delay_days=-1, today="2026-12-30"
        )
