"""Read-only digital-twin calculations for inventory and operations scenarios."""
import math
from datetime import date, timedelta


def _nonnegative_integer(name, value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative whole number.")
    return value


def _positive_number(name, value):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value <= 0):
        raise ValueError(f"{name} must be a positive finite number.")
    return float(value)


def simulate_inventory_replenishment(
    *, sku, on_hand, daily_demand, lead_time_days, safety_stock,
    review_period_days=0,
):
    """Simulate a reorder scenario; never reads or mutates production inventory."""
    if not isinstance(sku, str) or not sku.strip() or len(sku.strip()) > 120:
        raise ValueError("SKU must contain 1–120 characters.")
    on_hand = _nonnegative_integer("on_hand", on_hand)
    lead_time_days = _nonnegative_integer("lead_time_days", lead_time_days)
    safety_stock = _nonnegative_integer("safety_stock", safety_stock)
    review_period_days = _nonnegative_integer("review_period_days", review_period_days)
    daily_demand = _positive_number("daily_demand", daily_demand)
    reorder_point = math.ceil(daily_demand * lead_time_days + safety_stock)
    target_stock_level = math.ceil(
        daily_demand * (lead_time_days + review_period_days) + safety_stock
    )
    should_reorder = on_hand <= reorder_point
    return {
        "sku": sku.strip(), "on_hand": on_hand, "daily_demand": daily_demand,
        "lead_time_days": lead_time_days, "safety_stock": safety_stock,
        "review_period_days": review_period_days,
        "stock_cover_days": round(on_hand / daily_demand, 2),
        "reorder_point": reorder_point, "target_stock_level": target_stock_level,
        "recommended_order_qty": max(0, target_stock_level - on_hand) if should_reorder else 0,
        "status": "REORDER_RECOMMENDED" if should_reorder else "REORDER_NOT_YET_REQUIRED",
        "simulation_only": True,
        "disclaimer": "Scenario estimate only. No inventory or order records were changed.",
    }


def simulate_workload_capacity(*, orders, staff, units_per_person_hour, hours_available):
    """Estimate order-processing capacity and shortfall without changing a roster."""
    orders = _nonnegative_integer("orders", orders)
    staff = _nonnegative_integer("staff", staff)
    rate = _positive_number("units_per_person_hour", units_per_person_hour)
    hours = _positive_number("hours_available", hours_available)
    capacity = math.floor(staff * rate * hours)
    shortfall = max(0, orders - capacity)
    hours_needed = orders / (staff * rate) if staff else (0 if orders == 0 else None)
    return {
        "orders": orders, "staff": staff, "units_per_person_hour": rate,
        "hours_available": hours, "estimated_capacity": capacity,
        "shortfall": shortfall, "surplus_capacity": max(0, capacity - orders),
        "additional_hours_needed": (
            round(max(0, hours_needed - hours), 2) if hours_needed is not None else None
        ),
        "status": "CAPACITY_SHORTFALL" if shortfall else "CAPACITY_SUFFICIENT",
        "simulation_only": True,
        "disclaimer": "Scenario estimate only. No staff schedule or order records were changed.",
    }


def simulate_delivery_delay(*, expected_delivery_date, additional_delay_days, today=None):
    """Project a delivery date after a hypothetical delay, using ISO calendar dates."""
    additional_delay_days = _nonnegative_integer("additional_delay_days", additional_delay_days)
    if not isinstance(expected_delivery_date, str):
        raise ValueError("expected_delivery_date must be an ISO date string (YYYY-MM-DD).")
    try:
        expected = date.fromisoformat(expected_delivery_date)
    except ValueError as exc:
        raise ValueError("expected_delivery_date must be an ISO date string (YYYY-MM-DD).") from exc
    if today is None:
        today_value = date.today()
    elif type(today) is date:
        today_value = today
    elif isinstance(today, str):
        try:
            today_value = date.fromisoformat(today)
        except ValueError as exc:
            raise ValueError("today must be an ISO date string (YYYY-MM-DD).") from exc
    else:
        raise ValueError("today must be an ISO date string (YYYY-MM-DD).")
    projected = expected + timedelta(days=additional_delay_days)
    return {
        "expected_delivery_date": expected.isoformat(),
        "additional_delay_days": additional_delay_days,
        "projected_delivery_date": projected.isoformat(),
        "baseline_days_late": max(0, (today_value - expected).days),
        "projected_days_late": max(0, (today_value - projected).days),
        "delay_days_added": additional_delay_days,
        "status": "PROJECTED_LATE" if projected < today_value else "NOT_YET_LATE",
        "simulation_only": True,
        "disclaimer": "Scenario estimate only. No shipment or carrier status was changed.",
    }


def simulate_process_improvement(*, volume, current_seconds_per_unit, proposed_seconds_per_unit):
    """Compare a hypothetical process-time change for a fixed work volume."""
    volume = _nonnegative_integer("volume", volume)
    current = _positive_number("current_seconds_per_unit", current_seconds_per_unit)
    proposed = _positive_number("proposed_seconds_per_unit", proposed_seconds_per_unit)
    current_seconds = volume * current
    proposed_seconds = volume * proposed
    saved_seconds = current_seconds - proposed_seconds
    improvement = saved_seconds / current_seconds * 100 if current_seconds else 0.0
    return {
        "volume": volume, "current_seconds_per_unit": current,
        "proposed_seconds_per_unit": proposed,
        "current_total_minutes": round(current_seconds / 60, 2),
        "proposed_total_minutes": round(proposed_seconds / 60, 2),
        "minutes_saved": round(saved_seconds / 60, 2),
        "time_change_percent": round(improvement, 2),
        "status": "IMPROVEMENT" if saved_seconds > 0 else (
            "NO_CHANGE" if saved_seconds == 0 else "SLOWER"
        ),
        "simulation_only": True,
        "disclaimer": "Scenario estimate only. No live process or warehouse records were changed.",
    }
