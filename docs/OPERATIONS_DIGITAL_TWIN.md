# Read-only Operations Digital Twin

MANISHA exposes deterministic scenario calculations through AI Chat. Every tool accepts explicit user-supplied assumptions and returns `simulation_only: true`. No connector is called and no operational records are mutated.

## Inventory replenishment
Inputs: SKU label, on-hand units, average daily demand, supplier lead time, safety stock and review period.
Outputs: stock-cover days, reorder point, target stock level, recommended order quantity and reorder status.

## Workload capacity
Inputs: order volume, staff count, units per person-hour and available hours.
Outputs: estimated processing capacity, shortfall/surplus and additional hours needed. The calculation assumes the supplied average rate applies to all staff for the full available time; breaks, skill mix, shift overlap, absenteeism and process bottlenecks are not modelled.

## Delivery-delay projection
Inputs: expected delivery date, hypothetical additional delay days and optional reference date.
Outputs: projected date and baseline/projected late-day counts. It does not query a carrier or update an AWB.

## Process-time improvement
Inputs: work volume, current seconds per unit and proposed seconds per unit.
Outputs: baseline/proposed total minutes, minutes saved and percentage change. It assumes the proposed per-unit time is achievable across the full volume and does not account for setup or fixed overhead.

## Limitations and safety
- All estimates are deterministic arithmetic, not learned predictions or a calibrated digital replica.
- No production data is fetched or changed.
- No purchase order, roster, shipment or warehouse status is created or updated.
- Live Uniware, GeM, courier and marketplace integrations remain unimplemented/unconfigured.
- Validate assumptions with actual operations data before making staffing, replenishment or delivery commitments.
