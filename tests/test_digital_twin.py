import pytest

from manisha.core.digital_twin import simulate_inventory_replenishment


def test_inventory_simulation_calculates_reorder_point_and_suggested_order():
    result = simulate_inventory_replenishment(
        sku="SKU-101",
        on_hand=120,
        daily_demand=10,
        lead_time_days=7,
        safety_stock=20,
        review_period_days=7,
    )
    assert result["sku"] == "SKU-101"
    assert result["stock_cover_days"] == 12
    assert result["reorder_point"] == 90
    assert result["recommended_order_qty"] == 50
    assert result["status"] == "REORDER_NOT_YET_REQUIRED"


def test_inventory_simulation_flags_reorder_when_stock_is_at_or_below_reorder_point():
    result = simulate_inventory_replenishment(
        sku="SKU-202",
        on_hand=80,
        daily_demand=10,
        lead_time_days=7,
        safety_stock=20,
        review_period_days=7,
    )
    assert result["status"] == "REORDER_RECOMMENDED"
    assert result["recommended_order_qty"] == 90


@pytest.mark.parametrize("value", [-1, True, "10", 1.5])
def test_inventory_simulation_rejects_invalid_integer_inputs(value):
    with pytest.raises(ValueError):
        simulate_inventory_replenishment(
            sku="SKU-1",
            on_hand=value,
            daily_demand=10,
            lead_time_days=7,
            safety_stock=20,
            review_period_days=7,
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


def test_inventory_simulation_is_read_only_and_returns_a_scenario():
    result = simulate_inventory_replenishment(
        sku="SKU-303", on_hand=15, daily_demand=5, lead_time_days=4,
        safety_stock=10, review_period_days=5,
    )
    assert result["simulation_only"] is True
    assert "No inventory or order records were changed." in result["disclaimer"]
