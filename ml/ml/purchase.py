"""Monthly purchase recommendations: a budget-constrained newsvendor.

For each store, choose how many case packs of each SKU to order at the start
of the month so that expected profit is as high as possible within the store's
purchasing budget.

Per unit of stock y for a SKU with price p, unit cost c and end-of-month
holding/markdown cost h·c, the value of one more unit is

    (p - c) · P(D > y)  -  h · c · P(D <= y)

(lost margin if it would have sold, carrying cost if not; unsold units keep
the rest of their value for next month). This is decreasing in y, so expected
profit is concave per SKU. Each extra case pack therefore earns less than the
one before, and the budget-constrained problem (maximise the sum of concave
gains subject to sum of pack costs <= budget) is solved by marginal
allocation: rank every candidate pack across the store by gain per R$ and buy
from the top until the budget runs out. The ratio of the last pack bought is
the budget's shadow price: what one more R$ of budget would earn.

D's distribution comes from the reconciled forecast's bootstrap quantiles.
The web front end ships the same algorithm (src/purchase.ts) for what-ifs.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ml.forecast import Q_LEVELS

# Gross margin (share of retail price) and end-of-month cost of an unsold unit
# (holding, shrink, markdown risk; share of unit cost), by category.
MARGIN = {
    "Beverages": 0.32, "Snacks": 0.35, "Personal Care": 0.45, "Household": 0.38,
    "Toys": 0.48, "Electronics Accessories": 0.52, "Stationery": 0.50,
}
HOLDING = {
    "Beverages": 0.25, "Snacks": 0.30, "Personal Care": 0.12, "Household": 0.10,
    "Toys": 0.30, "Electronics Accessories": 0.20, "Stationery": 0.15,
}
# Open-to-buy budget, set the way a finance team would (from last year, not
# from this forecast): last year's cost of sales for the month, plus an
# end-of-month stock target, minus the stock the store already holds.
OTB_END_STOCK_MONTHS = 0.5  # target closing stock, in months of recent sales
OTB_STOCK_CAP_MONTHS = 2.0  # stock beyond this doesn't count against the budget (it's overstock)
OTB_FLOOR = 0.25            # never below this share of last year's cost of sales
MIN_LINE_VALUE = 40.0   # R$: smaller lines are not worth a purchase order line
OVERSTOCK_MONTHS = 3.0  # stock above this many months of demand is flagged
MAX_PACKS = 200


@dataclass
class Params:
    holding_factor: float = 1.0
    min_line_value: float = MIN_LINE_VALUE


def _tail(q: np.ndarray) -> np.ndarray:
    """Where P(D <= y) reaches 1: P95 plus the P50-P95 spread, plus one unit."""
    mid = len(Q_LEVELS) // 2
    return q[:, -1] + (q[:, -1] - q[:, mid]) + 1


def cdf(y: np.ndarray, q: np.ndarray) -> np.ndarray:
    """P(D <= y) from a quantile grid, piecewise linear between 0, the
    quantiles and a tail point; y: (n, k), q: (n, Q)."""
    xs = np.hstack([np.zeros((len(q), 1)), q, _tail(q)[:, None]])
    ps = np.concatenate([[0.0], Q_LEVELS, [1.0]])
    xs = np.maximum.accumulate(xs + np.arange(xs.shape[1]) * 1e-9, axis=1)  # strictly increasing
    return np.vstack([np.interp(y[i], xs[i], ps) for i in range(len(q))])


def expected_sales(y: np.ndarray, q: np.ndarray, steps: int = 64) -> np.ndarray:
    """E[min(D, y)] = integral of P(D > x) from 0 to y, per line."""
    y = np.minimum(y, _tail(q))  # P(D > x) is 0 beyond the tail
    x = y[:, None] * np.linspace(0, 1, steps)[None, :]
    s = 1 - cdf(x, q)
    return np.trapezoid(s, x, axis=1)


def plan_store(lines: pd.DataFrame, q: np.ndarray, budget: float, params: Params = Params()) -> tuple[pd.DataFrame, dict]:
    """lines: one row per SKU with price, cost, holding, pack, position (on hand +
    in transit), orderable; q: demand quantiles, one row per line."""
    n = len(lines)
    p, c = lines["price"].to_numpy(), lines["cost"].to_numpy()
    h = lines["holding"].to_numpy() * params.holding_factor
    pack = lines["pack"].to_numpy()
    pos = lines["position"].to_numpy(dtype=float)
    ok = lines["orderable"].to_numpy()

    # Gain of the j-th pack ≈ pack × marginal value at the pack's midpoint.
    j = np.arange(1, MAX_PACKS + 1)
    mid = pos[:, None] + (j[None, :] - 0.5) * pack[:, None]
    F = cdf(mid, q)
    gain = pack[:, None] * ((p - c)[:, None] * (1 - F) - (h * c)[:, None] * F)
    cost = (pack * c)[:, None] * np.ones_like(gain)
    gain[~ok] = -1
    ratio = gain / cost

    # Unconstrained optimum: every pack with positive gain (gains fall with j).
    free = (gain > 0).sum(axis=1)

    # Marginal allocation under the budget.
    li, ji = np.nonzero(gain > 0)
    order = np.argsort(-ratio[li, ji], kind="stable")
    li, ji = li[order], ji[order]
    spent = np.cumsum(cost[li, ji])
    take = spent <= budget
    packs = np.bincount(li[take], minlength=n)
    shadow = float(ratio[li[take][-1], ji[take][-1]]) if take.any() and not take.all() else 0.0

    # Lines too small for a purchase order line are dropped (budget is not refilled).
    value = packs * pack * c
    small = (packs > 0) & (value < params.min_line_value)
    packs = np.where(small, 0, packs)

    units = packs * pack
    stock = pos + units
    exp_d = expected_sales(np.full(n, 1e9), q)
    exp_s = expected_sales(stock, q)
    exp_s0 = expected_sales(pos + free * pack, q)
    p50 = q[:, len(Q_LEVELS) // 2]

    out = lines.assign(
        order_packs=packs,
        order_units=units,
        order_value=np.round(units * c, 2),
        unconstrained_units=free * pack,
        service=np.round(cdf(stock[:, None], q)[:, 0], 3),
        fill_rate=np.round(np.divide(exp_s, exp_d, out=np.ones(n), where=exp_d > 0), 3),
        cover_months=np.round(np.divide(stock, p50, out=np.full(n, np.inf), where=p50 > 0), 2),
        trimmed=(units < free * pack) & ok,
        below_min=small,
        overstock=ok & (pos > OVERSTOCK_MONTHS * np.maximum(p50, 1e-9)) & (p50 > 0),
        excess_units=np.maximum(0, np.round(pos - OVERSTOCK_MONTHS * p50)).astype(int),
    )
    summary = {
        "budget": round(budget, 2),
        "order_value": round(float(out["order_value"].sum()), 2),
        "unconstrained_value": round(float((free * pack * c).sum()), 2),
        "lines": int((packs > 0).sum()),
        "expected_fill_rate": round(float(exp_s.sum() / exp_d.sum()), 4) if exp_d.sum() else None,
        "unconstrained_fill_rate": round(float(exp_s0.sum() / exp_d.sum()), 4) if exp_d.sum() else None,
        "expected_margin": round(float(((p - c) * exp_s).sum()), 2),
        "shadow_price": round(shadow, 4),
        "overstock_value": round(float((out["excess_units"] * c * out["overstock"]).sum()), 2),
    }
    return out, summary


def build_lines(store_id: str, skus: pd.DataFrame, inventory: pd.DataFrame, wide: pd.DataFrame,
                nodes: list[str], q0: np.ndarray, p50: np.ndarray, current: str,
                transitions: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray, float]:
    """Assemble one store's planning lines from the forecast and the lake."""
    idx = [i for i, n in enumerate(nodes) if n.startswith(f"sku:{store_id}/")]
    sku_ids = [nodes[i].split("/", 1)[1] for i in idx]
    sk = skus.set_index("sku_id").loc[sku_ids]
    inv = inventory[inventory["store_id"] == store_id].set_index("sku_id").reindex(sku_ids).fillna(0)
    nxt = str(pd.Period(current, freq="M") + 1)
    disc = sk["discontinued"]
    phase_out = disc.notna() & (disc.fillna("9999") <= nxt)
    recent = transitions[transitions["effective"] >= str(pd.Period(current, freq="M") - 6)]
    replaces = recent.set_index("to_sku")["from_sku"]

    price = sk["unit_price"].to_numpy()
    margin = sk["category"].map(MARGIN).fillna(0.4).to_numpy()
    lines = pd.DataFrame({
        "sku_id": sku_ids,
        "name": sk["name"].to_numpy(),
        "category": sk["category"].to_numpy(),
        "price": price,
        "cost": np.round(price * (1 - margin), 2),
        "holding": sk["category"].map(HOLDING).fillna(0.05).to_numpy(),
        "pack": sk["case_pack"].astype(int).to_numpy(),
        "on_hand": inv["on_hand"].astype(int).to_numpy(),
        "in_transit": inv["in_transit"].astype(int).to_numpy(),
        "forecast": np.round(p50[idx], 1),
        "orderable": ~phase_out.to_numpy(),
        "phase_out": phase_out.to_numpy(),
        "replaces": [replaces.get(s, None) for s in sku_ids],
    })
    lines["position"] = lines["on_hand"] + lines["in_transit"]

    cost = lines["cost"].to_numpy()
    cols = [nodes[i] for i in idx]
    ly_month = str(pd.Period(current, freq="M") - 12)
    ly = wide[cols].loc[ly_month].to_numpy() if ly_month in wide.index else wide[cols].tail(1).iloc[0].to_numpy()
    recent = wide[cols].tail(3).mean().to_numpy()
    held = np.minimum(lines["position"].to_numpy(), OTB_STOCK_CAP_MONTHS * recent)
    ly_cost = float((ly * cost).sum())
    otb = ly_cost + float((OTB_END_STOCK_MONTHS * recent * cost).sum()) - float((held * cost).sum())
    return lines, q0[idx], max(otb, OTB_FLOOR * ly_cost)
