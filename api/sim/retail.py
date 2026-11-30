"""Monthly sales history and inventory snapshots for the retail world.

Demand for (store s, SKU k, month t) is

    store_scale_s * growth_s(t) * base_k * trend_k(t) * affinity(s, k)
    * seasonality(category_k, month) * lifecycle_k(t) * store_open_s(t)
    * promo * gamma noise

and observed sales are a Poisson draw of it, occasionally censored by
(unrecorded) stockouts. Random draws are keyed by month, so history never
changes as time advances: a new month only appends data.
"""

import os
from functools import lru_cache

import numpy as np
import pandas as pd

from .calendar_br import CATEGORIES, seasonality
from .rng import rng
from .world import FORMAT_AFFINITY, HISTORY_START, World, WorldConfig, build_world

INCOME_AFFINITY = {
    "A": {"Electronics Accessories": 1.3, "Personal Care": 1.2, "Snacks": 0.9},
    "B": {"Electronics Accessories": 1.1},
    "C": {"Household": 1.1},
    "D": {"Household": 1.2, "Snacks": 1.1, "Electronics Accessories": 0.7, "Toys": 0.8},
}
PROMO_LIFT = 1.6
PROMO_DISCOUNT = 0.2
# Each cached (seed, as_of) sales history costs ~35-145 MB; keep this small in production.
CACHE_SIZE = int(os.environ.get("SIM_CACHE_SIZE", "3"))


def current_period(as_of: str | None = None) -> pd.Period:
    """The month in progress. History covers everything strictly before it."""
    return pd.Period(as_of, freq="M") if as_of else pd.Timestamp.now().to_period("M")


def _structural(world: World) -> dict[str, np.ndarray]:
    """Time-invariant arrays of shape (S,), (K,) or (S, K)."""
    st, sk = world.stores, world.skus
    cat_idx = sk["category"].map({c: i for i, c in enumerate(CATEGORIES)}).to_numpy()
    aff = np.ones((len(st), len(sk)))
    for i, (fmt, inc) in enumerate(zip(st["format"], st["income_class"])):
        f, g = FORMAT_AFFINITY.get(fmt, {}), INCOME_AFFINITY.get(inc, {})
        aff[i] = [f.get(c, 1.0) * g.get(c, 1.0) for c in sk["category"]]
    # Idiosyncratic store x SKU preference (local taste, shelf placement...).
    aff *= rng(world.config.seed, "taste").lognormal(0, 0.35, size=aff.shape)
    opened = np.array([(pd.Period(p, freq="M") - HISTORY_START).n for p in st["opened"]])
    return {
        "scale": st["_scale"].to_numpy(),
        "growth": st["_growth"].to_numpy(),
        "opened": opened,
        "base": sk["_base"].to_numpy(),
        "trend": sk["_trend"].to_numpy(),
        "launch": sk["launch_m"].to_numpy(),
        "end": sk["discontinue_m"].fillna(10**6).to_numpy(),
        "ramp": sk["_ramp"].to_numpy(),
        "season": np.stack([seasonality(c) for c in CATEGORIES])[cat_idx],  # (K, 12)
        "aff": aff,
        "price": sk["unit_price"].to_numpy(),
    }


def _lifecycle(a: dict, t: int) -> np.ndarray:
    """SKU availability multiplier at month t, shape (K,)."""
    age = t - a["launch"]
    ramp = np.clip((age + 1) / a["ramp"], 0, 1)
    to_end = a["end"] - t
    fade = np.where(to_end <= 3, 0.55 + 0.1 * to_end, 1.0)  # sell-down before exit
    return np.where((age >= 0) & (to_end > 0), ramp * fade, 0.0)


def _store_open(a: dict, t: int) -> np.ndarray:
    age = t - a["opened"]
    return np.where(age >= 0, np.clip((age + 1) / 4, 0, 1), 0.0)


def expected_demand(world: World, a: dict, t: int) -> np.ndarray:
    """Noise-free demand mean for month index t, shape (S, K)."""
    month = (HISTORY_START + t).month - 1
    store = a["scale"] * np.exp(a["growth"] * t) * _store_open(a, t)
    sku = a["base"] * np.exp(a["trend"] * t) * a["season"][:, month] * _lifecycle(a, t)
    return store[:, None] * sku[None, :] * a["aff"]


def _simulate_month(world: World, a: dict, t: int) -> dict[str, np.ndarray]:
    r = rng(world.config.seed, "sales", t)
    S, K = a["aff"].shape
    mu = expected_demand(world, a, t)
    promo = r.random(K) < 0.06  # chain-wide monthly promotions
    mu = mu * np.where(promo, PROMO_LIFT, 1.0)[None, :]
    mu = mu * r.gamma(8.0, 1 / 8.0, size=(S, K))  # overdispersion
    units = r.poisson(mu).astype(float)
    # Hidden stockouts: true demand was higher than recorded sales.
    stockout = r.random((S, K)) < 0.03
    units = np.where(stockout, np.floor(units * r.uniform(0.3, 0.8, (S, K))), units)
    return {"units": units, "promo": np.broadcast_to(promo, (S, K)), "active": mu > 0}


@lru_cache(maxsize=CACHE_SIZE)
def sales_history(cfg: WorldConfig = WorldConfig(), as_of: str | None = None) -> pd.DataFrame:
    """Long table of monthly sales: one row per active (month, store, SKU)."""
    world = build_world(cfg)
    a = _structural(world)
    n_months = (current_period(as_of) - HISTORY_START).n
    store_ids, sku_ids = world.stores["store_id"].to_numpy(), world.skus["sku_id"].to_numpy()
    S, K = a["aff"].shape
    si, ki = np.meshgrid(np.arange(S), np.arange(K), indexing="ij")

    frames = []
    for t in range(n_months):
        m = _simulate_month(world, a, t)
        mask = m["active"]
        units = m["units"][mask]
        price = a["price"][ki[mask]] * np.where(m["promo"][mask], 1 - PROMO_DISCOUNT, 1.0)
        frames.append(
            pd.DataFrame(
                {
                    "month": str(HISTORY_START + t),
                    "store_id": store_ids[si[mask]],
                    "sku_id": sku_ids[ki[mask]],
                    "units": units.astype(int),
                    "revenue": np.round(units * price, 2),
                    "promo": m["promo"][mask],
                }
            )
        )
    df = pd.concat(frames, ignore_index=True)
    meta = world.stores.set_index("store_id")["region"]
    cats = world.skus.set_index("sku_id")["category"]
    df["region"] = df["store_id"].map(meta)
    df["category"] = df["sku_id"].map(cats)
    return df


@lru_cache(maxsize=CACHE_SIZE)
def inventory_snapshot(cfg: WorldConfig = WorldConfig(), as_of: str | None = None) -> pd.DataFrame:
    """On-hand and in-transit stock per store x SKU at the start of the current month."""
    world = build_world(cfg)
    a = _structural(world)
    t = (current_period(as_of) - HISTORY_START).n
    r = rng(cfg.seed, "inventory", t)
    mu = expected_demand(world, a, t - 1)
    S, K = mu.shape
    # Typical cover ~1.2 months, with deliberate stockouts and overstock.
    cover = r.lognormal(np.log(1.2), 0.45, (S, K))
    cover = np.where(r.random((S, K)) < 0.06, 0.0, cover)
    cover = np.where(r.random((S, K)) < 0.08, cover * r.uniform(3, 5, (S, K)), cover)
    on_hand = r.poisson(mu * cover)
    in_transit = np.where(r.random((S, K)) < 0.25, r.poisson(mu * 0.8), 0)

    si, ki = np.nonzero((mu > 0) | (on_hand > 0))
    return pd.DataFrame(
        {
            "store_id": world.stores["store_id"].to_numpy()[si],
            "sku_id": world.skus["sku_id"].to_numpy()[ki],
            "on_hand": on_hand[si, ki],
            "in_transit": in_transit[si, ki],
            "as_of": str(current_period(as_of)),
        }
    )
