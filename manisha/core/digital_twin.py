"""Read-only digital-twin calculations for inventory planning scenarios."""
import math


def _nonnegative_integer(name, value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative whole number.")
    return value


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
    if (isinstance(daily_demand, bool)
            or not isinstance(daily_demand, (int, float))
            or not math.isfinite(daily_demand)
            or daily_demand <= 0):
        raise ValueError("daily_demand must be a positive finite number.")

    reorder_point = math.ceil(daily_demand * lead_time_days + safety_stock)
    target_stock_level = math.ceil(
        daily_demand * (lead_time_days + review_period_days) + safety_stock
    )
    should_reorder = on_hand <= reorder_point
    return {
        "sku": sku.strip(),
        "on_hand": on_hand,
        "daily_demand": daily_demand,
        "lead_time_days": lead_time_days,
        "safety_stock": safety_stock,
        "review_period_days": review_period_days,
        "stock_cover_days": round(on_hand / daily_demand, 2),
        "reorder_point": reorder_point,
        "target_stock_level": target_stock_level,
        "recommended_order_qty": max(0, target_stock_level - on_hand) if should_reorder else 0,
        "status": "REORDER_RECOMMENDED" if should_reorder else "REORDER_NOT_YET_REQUIRED",
        "simulation_only": True,
        "disclaimer": "Scenario estimate only. No inventory or order records were changed.",
    }
