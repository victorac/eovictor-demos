"""Daily generator: append the simulated world's new days to the lake.

    uv run python -m sim.jobs.generate [--seed 42] [--through 2026-11-29] [--rebuild]

Writes every day after the manifest's `through` up to `--through` (default:
yesterday in São Paulo), so the first run backfills from the start of the
history and later runs catch up any days they missed. Re-running is safe:
partitions are overwritten with identical data. Use --rebuild after changing
the simulator to regenerate everything.
"""

import argparse
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from sim.daily import split_month
from sim.lake import Lake
from sim.retail import inventory_snapshot, month_frame, structural
from sim.world import HISTORY_START, WorldConfig, build_world, public

log = logging.getLogger("generate")
MANIFEST = "retail/_manifest.json"


def yesterday_brt() -> date:
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date() - timedelta(days=1)


def run(lake: Lake, seed: int, through: date, rebuild: bool = False) -> dict:
    t0 = time.time()
    manifest = None if rebuild else lake.read_json(MANIFEST)
    if manifest and manifest["seed"] != seed:
        raise SystemExit(f"lake holds seed {manifest['seed']}, not {seed}; use --rebuild")
    start = date.fromisoformat(manifest["through"]) + timedelta(days=1) if manifest else HISTORY_START.start_time.date()
    if start > through:
        log.info("nothing to do: lake is up to date through %s", manifest["through"])
        return manifest

    world = build_world(WorldConfig(seed=seed))
    a = structural(world)
    cfg = world.config
    writes: list[tuple[str, pd.DataFrame]] = []

    for period in pd.period_range(start, through, freq="M"):
        t = (period - HISTORY_START).n
        monthly = month_frame(world, a, t)
        daily = split_month(monthly, seed)
        first, last = period.start_time.date(), period.end_time.date()
        for d, g in daily.groupby("date"):
            if start <= d <= through:
                writes.append((f"retail/sales_daily/date={d}/part-0.parquet", g.drop(columns="date")))
        if start <= last <= through:
            writes.append((f"retail/sales_monthly/month={period}/part-0.parquet", monthly.drop(columns=["month", "unit_price"])))
        if start <= first <= through + timedelta(days=1):
            inv = inventory_snapshot(cfg, str(period)).drop(columns="as_of")
            writes.append((f"retail/inventory/month={period}/part-0.parquet", inv))
    # The month that starts tomorrow needs its opening stock too.
    nxt = pd.Period(through + timedelta(days=1), freq="M")
    if nxt.start_time.date() == through + timedelta(days=1):
        writes.append((f"retail/inventory/month={nxt}/part-0.parquet", inventory_snapshot(cfg, str(nxt)).drop(columns="as_of")))

    writes += [
        ("retail/dims/regions.parquet", world.regions),
        ("retail/dims/stores.parquet", public(world.stores)),
        ("retail/dims/skus.parquet", public(world.skus)),
        ("retail/dims/transitions.parquet", world.transitions),
    ]
    log.info("writing %d files for %s..%s to %s", len(writes), start, through, lake.url)
    with ThreadPoolExecutor(16) as pool:
        list(pool.map(lambda kv: lake.write_parquet(*kv), writes))

    manifest = {
        "seed": seed,
        "history_start": str(HISTORY_START.start_time.date()),
        "through": str(through),
        "current_month": str(pd.Period(through + timedelta(days=1), freq="M")),
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    lake.write_json(MANIFEST, manifest)  # last: readers only see complete days
    log.info("done in %.0fs", time.time() - t0)
    return manifest


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--through", type=date.fromisoformat, default=None)
    p.add_argument("--rebuild", action="store_true")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    run(Lake(), args.seed, args.through or yesterday_brt(), args.rebuild)


if __name__ == "__main__":
    main()
