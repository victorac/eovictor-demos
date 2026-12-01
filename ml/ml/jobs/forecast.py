"""Monthly forecast batch job.

    uv run python -m ml.jobs.forecast --seed 42 [--as-of 2026-11]

Reads monthly sales from the data lake, fits and reconciles the full hierarchy,
and writes results to storage:

    forecasts/{seed}/{month}/network.json      total, regions, stores
    forecasts/{seed}/{month}/stores/{id}.json  one store and its SKUs
    forecasts/{seed}/{month}/summary.json      run metadata + backtest summary
    forecasts/{seed}/latest.json               pointer to the latest month
"""

import argparse
import os
import logging
import time
import warnings
from collections import Counter
from datetime import UTC, datetime

import numpy as np
import pandas as pd

from ml.forecast import H, run_forecast, splice_transitions
from ml.forecast import Q_LEVELS
from ml.lake import LakeReader
from ml.purchase import Params, build_lines, plan_store
from ml.storage import Storage, get_storage

log = logging.getLogger("forecast-job")


def _num(v) -> float | None:
    return None if v is None or pd.isna(v) or np.isinf(v) else round(float(v), 4)


def _series(node, i, level, wide, base, rec, months, labels) -> dict:
    return {
        "id": node,
        "level": level,
        **labels.get(node, {}),
        "model": base.model.get(node, "Zero"),
        "backtest_wape": _num(base.backtest["wape_model"].get(node)),
        "baseline_wape": _num(base.backtest["wape_baseline"].get(node)),
        "history": [{"month": m, "units": int(v)} for m, v in zip(wide.index, wide[node].to_numpy())],
        "forecast": [
            {k: (m if k == "month" else round(float(rec[k][i, j]), 1)) for k in ("month", "p10", "p50", "p90", "base")}
            for j, m in enumerate(months)
        ],
    }


def run(storage: Storage, client: LakeReader, seed: int) -> dict:
    t0 = time.time()
    meta = client.meta()
    current = meta["current_month"]
    stores, skus = meta["stores"], meta["skus"]
    log.info("reading sales for %d stores (current month %s)", len(stores), current)
    sales = client.store_sku_sales()
    transitions = client.transitions()
    sales = splice_transitions(sales, transitions, skus, current)

    log.info("fitting %d bottom series", sales.groupby(["store_id", "sku_id"]).ngroups)
    wide, base, hier, rec = run_forecast(sales, stores, H, seed)
    months = [str(pd.Period(current, freq="M") + k) for k in range(H)]

    st, sk = stores.set_index("store_id"), skus.set_index("sku_id")
    labels = {"total": {"name": "All stores"}}
    labels |= {f"region:{r}": {"name": r} for r in st["region"].unique()}
    labels |= {f"store:{s}": {"name": st.at[s, "name"], "region": st.at[s, "region"], "store_id": s} for s in st.index}
    for node in hier.bottom:
        s, k = node[4:].split("/")
        labels[node] = {"store_id": s, "sku_id": k, "name": sk.at[k, "name"], "category": sk.at[k, "category"]}

    series = [_series(n, i, lvl, wide, base, rec, months, labels) for i, (n, lvl) in enumerate(zip(hier.nodes, hier.level))]
    prefix = f"forecasts/{seed}/{current}"
    replaced = transitions[transitions["from_sku"].isin(set(skus.loc[skus["discontinued"].notna() & (skus["discontinued"] <= current), "sku_id"]))]

    storage.put_json(f"{prefix}/network.json", {"month": current, "horizon": months, "series": [s for s in series if s["level"] != "sku"]})
    by_store: dict[str, list] = {}
    for s in series:
        if s["level"] == "store":
            by_store.setdefault(s["store_id"], []).insert(0, s)
        elif s["level"] == "sku":
            by_store.setdefault(s["store_id"], []).append(s)
    for store_id, items in by_store.items():
        storage.put_json(
            f"{prefix}/stores/{store_id}.json",
            {"month": current, "horizon": months, "series": items, "replaced_skus": replaced.to_dict(orient="records")},
        )

    bt = base.backtest.assign(level=[n.split(":")[0] for n in base.backtest.index])
    summary = {
        "month": current,
        "seed": seed,
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "duration_s": round(time.time() - t0, 1),
        "n_series": len(hier.nodes),
        "models": dict(Counter(base.model.reindex(hier.nodes).fillna("Zero"))),
        "backtest": {
            lvl: {"median_wape": _num(g["wape_model"].median()), "median_baseline_wape": _num(g["wape_baseline"].median())}
            for lvl, g in bt.groupby("level")
        },
    }
    summary["purchase"] = write_purchase(storage, prefix, client, wide, hier, rec, skus, stores, transitions, current)
    storage.put_json(f"{prefix}/summary.json", summary)
    storage.put_json(f"forecasts/{seed}/latest.json", {"month": current})
    log.info("done in %.0fs", summary["duration_s"])
    return summary


def _json(v):
    """Plain JSON value: numpy scalars to Python, NaN/inf to null."""
    v = v.item() if hasattr(v, "item") else v
    return None if isinstance(v, float) and not np.isfinite(v) else v


def write_purchase(storage, prefix, client, wide, hier, rec, skus, stores, transitions, current) -> dict:
    """Budget-constrained order plan per store (see ml.purchase)."""
    inventory = client.inventory()
    params = Params()
    nodes, q0, p50 = hier.nodes, rec["q0"], rec["p50"][:, 0]
    rows = []
    for _, st in stores.iterrows():
        lines, q, budget = build_lines(st["store_id"], skus, inventory, wide, nodes, q0, p50, current, transitions)
        if lines.empty:
            continue
        plan, s = plan_store(lines, q, budget, params)
        rows.append({"store_id": st["store_id"], "name": st["name"], "region": st["region"], **s})
        storage.put_json(
            f"{prefix}/purchase/stores/{st['store_id']}.json",
            {
                "month": current, "store_id": st["store_id"], "name": st["name"], "region": st["region"],
                "summary": s,
                "params": {"holding_factor": params.holding_factor, "min_line_value": params.min_line_value, "budget": round(budget, 2)},
                "q_levels": Q_LEVELS.tolist(),
                "lines": [
                    {**{k: _json(v) for k, v in r.items()}, "q": [round(float(x), 1) for x in qi]}
                    for r, qi in zip(plan.to_dict(orient="records"), q)
                ],
            },
        )
    net = pd.DataFrame(rows)
    totals = {
        "budget": round(float(net["budget"].sum()), 2),
        "order_value": round(float(net["order_value"].sum()), 2),
        "unconstrained_value": round(float(net["unconstrained_value"].sum()), 2),
        "overstock_value": round(float(net["overstock_value"].sum()), 2),
        "stores_constrained": int((net["shadow_price"] > 0).sum()),
    }
    storage.put_json(f"{prefix}/purchase/network.json", {"month": current, "totals": totals, "stores": rows})
    log.info("purchase plan: R$%.0f of R$%.0f budget", totals["order_value"], totals["budget"])
    return totals


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, default=42, help="must match the seed the lake was generated with")
    p.add_argument("--as-of", default=None)
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    warnings.filterwarnings("ignore")
    os.environ["PYTHONWARNINGS"] = "ignore"  # also silence worker processes
    lake = LakeReader(as_of=args.as_of)
    if lake.manifest["seed"] != args.seed:
        raise SystemExit(f"the lake holds seed {lake.manifest['seed']}, not {args.seed}")
    run(get_storage(), lake, args.seed)


if __name__ == "__main__":
    main()
