"""Static structure of the simulated retail franchise network.

Regions -> stores -> SKUs (by category), plus SKU lifecycles and
discontinued -> replacement ("from/to") transitions. Everything is derived
from the seed, so the same seed always produces the same world.
"""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from .calendar_br import CATEGORIES
from .rng import rng

HISTORY_START = pd.Period("2022-01", freq="M")

# (city, state, region, CEP prefix, relative market size)
CITIES = [
    ("São Paulo", "SP", "Southeast", "01", 3.0),
    ("Campinas", "SP", "Southeast", "13", 1.3),
    ("Santos", "SP", "Southeast", "11", 1.0),
    ("Rio de Janeiro", "RJ", "Southeast", "20", 2.4),
    ("Niterói", "RJ", "Southeast", "24", 0.9),
    ("Belo Horizonte", "MG", "Southeast", "30", 1.6),
    ("Uberlândia", "MG", "Southeast", "38", 0.9),
    ("Vitória", "ES", "Southeast", "29", 0.8),
    ("Curitiba", "PR", "South", "80", 1.5),
    ("Londrina", "PR", "South", "86", 0.8),
    ("Porto Alegre", "RS", "South", "90", 1.4),
    ("Caxias do Sul", "RS", "South", "95", 0.7),
    ("Florianópolis", "SC", "South", "88", 1.0),
    ("Joinville", "SC", "South", "89", 0.8),
    ("Brasília", "DF", "Center-West", "70", 1.6),
    ("Goiânia", "GO", "Center-West", "74", 1.1),
    ("Campo Grande", "MS", "Center-West", "79", 0.8),
    ("Cuiabá", "MT", "Center-West", "78", 0.8),
    ("Salvador", "BA", "Northeast", "40", 1.5),
    ("Recife", "PE", "Northeast", "50", 1.4),
    ("Fortaleza", "CE", "Northeast", "60", 1.4),
    ("Natal", "RN", "Northeast", "59", 0.8),
    ("São Luís", "MA", "Northeast", "65", 0.8),
    ("Maceió", "AL", "Northeast", "57", 0.7),
    ("Manaus", "AM", "North", "69", 1.1),
    ("Belém", "PA", "North", "66", 1.1),
    ("Porto Velho", "RO", "North", "76", 0.6),
]

FORMATS = ["Mall", "Street", "Outlet", "Kiosk"]
INCOME = ["A", "B", "C", "D"]

# Price range (BRL) and base monthly units per store per SKU, by category.
CATEGORY_PROFILE = {
    "Beverages": ((4, 18), 60),
    "Snacks": ((3, 15), 55),
    "Personal Care": ((12, 90), 18),
    "Household": ((6, 45), 22),
    "Toys": ((25, 250), 6),
    "Electronics Accessories": ((20, 180), 8),
    "Stationery": ((2, 40), 25),
}

# How strongly each store format leans into each category (affinity).
FORMAT_AFFINITY = {
    "Mall": {"Toys": 1.4, "Electronics Accessories": 1.4, "Personal Care": 1.2, "Household": 0.7},
    "Street": {"Household": 1.3, "Snacks": 1.2, "Beverages": 1.2},
    "Outlet": {"Household": 1.2, "Toys": 1.1, "Personal Care": 0.8},
    "Kiosk": {"Beverages": 1.5, "Snacks": 1.6, "Toys": 0.4, "Household": 0.4},
}

ADJECTIVES = ["Classic", "Premium", "Mini", "Max", "Eco", "Family", "Plus", "Lite", "Pro", "Kids", "Tropical", "Fresh"]
NOUNS = {
    "Beverages": ["Guaraná Soda", "Cold Brew", "Coconut Water", "Iced Tea", "Energy Drink", "Juice Box", "Sparkling Water"],
    "Snacks": ["Cheese Bread Mix", "Cassava Chips", "Peanut Brittle", "Granola Bar", "Wafer", "Popcorn", "Chocolate Bar"],
    "Personal Care": ["Body Lotion", "Shampoo", "Deodorant", "Sunscreen", "Hand Cream", "Soap Kit", "Conditioner"],
    "Household": ["Detergent", "Sponge Pack", "Storage Box", "Dish Towel", "Air Freshener", "Trash Bags", "Food Container"],
    "Toys": ["Building Set", "Plush", "Puzzle", "Action Figure", "Board Game", "RC Car", "Doll"],
    "Electronics Accessories": ["USB-C Cable", "Earbuds", "Power Bank", "Phone Case", "Charger", "Speaker", "Smartwatch Band"],
    "Stationery": ["Notebook", "Pen Set", "Backpack", "Pencil Case", "Markers", "Planner", "Sticky Notes"],
}


@dataclass(frozen=True)
class WorldConfig:
    seed: int = 42
    n_stores: int = 48
    skus_per_category: int = 36


@dataclass
class World:
    config: WorldConfig
    regions: pd.DataFrame
    stores: pd.DataFrame
    skus: pd.DataFrame
    transitions: pd.DataFrame


def _months_since_start(p: pd.Period) -> int:
    return (p - HISTORY_START).n


def build_stores(cfg: WorldConfig) -> pd.DataFrame:
    r = rng(cfg.seed, "stores")
    weights = np.array([c[4] for c in CITIES])
    city_idx = r.choice(len(CITIES), size=cfg.n_stores, p=weights / weights.sum())
    # Guarantee every region has at least one store.
    regions_seen = {CITIES[i][2] for i in city_idx}
    for i, c in enumerate(CITIES):
        if c[2] not in regions_seen:
            city_idx[r.integers(cfg.n_stores)] = i
            regions_seen.add(c[2])

    rows = []
    for n, ci in enumerate(city_idx, start=1):
        city, state, region, cep, market = CITIES[ci]
        fmt = r.choice(FORMATS, p=[0.4, 0.3, 0.15, 0.15])
        size = {"Mall": (120, 300), "Street": (150, 450), "Outlet": (300, 800), "Kiosk": (15, 40)}[fmt]
        income = r.choice(INCOME, p=[0.15, 0.35, 0.35, 0.15])
        # Most stores existed before the history window; some opened during it.
        opened = HISTORY_START + int(r.integers(-60, 0) if r.random() < 0.8 else r.integers(1, 40))
        rows.append(
            {
                "store_id": f"S{n:03d}",
                "name": f"{city} {fmt} {n:02d}",
                "city": city,
                "state": state,
                "region": region,
                "cep": f"{cep}{r.integers(0, 1000):03d}-{r.integers(0, 1000):03d}",
                "format": fmt,
                "size_m2": int(r.integers(*size)),
                "income_class": income,
                "opened": str(opened),
                # Latent demand scale: drives sales but is not given to analytics.
                "_scale": float(
                    market**0.4
                    * {"A": 1.25, "B": 1.1, "C": 0.95, "D": 0.8}[income]
                    * {"Mall": 1.2, "Street": 1.0, "Outlet": 1.1, "Kiosk": 0.45}[fmt]
                    * r.lognormal(0, 0.2)
                ),
                "_growth": float(r.normal(0.0, 0.004)),  # monthly drift
            }
        )
    return pd.DataFrame(rows)


def build_skus(cfg: WorldConfig, n_months: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """SKUs with lifecycle, and discontinued -> replacement transitions."""
    rows, transitions = [], []
    sku_n = 0
    for cat in CATEGORIES:
        r = rng(cfg.seed, "skus", cat)
        (pmin, pmax), base_units = CATEGORY_PROFILE[cat]
        nouns = NOUNS[cat]
        for _ in range(cfg.skus_per_category):
            sku_n += 1
            # 70% of SKUs are long-standing, the rest launch during the window.
            launch = int(r.integers(-36, 0)) if r.random() < 0.7 else int(r.integers(3, n_months - 2))
            rows.append(
                {
                    "sku_id": f"SKU{sku_n:04d}",
                    "name": f"{r.choice(ADJECTIVES)} {r.choice(nouns)} {r.integers(100, 999)}",
                    "category": cat,
                    "unit_price": round(float(r.uniform(pmin, pmax)), 2),
                    "case_pack": int(r.choice([1, 6, 12, 24] if base_units > 20 else [1, 2, 4, 6])),
                    "launch_m": launch,
                    "discontinue_m": None,
                    "_base": float(base_units * r.lognormal(0, 0.6)),
                    "_trend": float(r.normal(0.0, 0.006)),
                    "_ramp": int(r.integers(2, 6)),
                }
            )
        # Product refresh: some existing SKUs are discontinued and replaced by a
        # new SKU that inherits (part of) their demand.
        cat_rows = [row for row in rows if row["category"] == cat]
        candidates = [row for row in cat_rows if row["launch_m"] < 0]
        n_replace = max(1, len(candidates) // 5)
        for old in r.choice(candidates, size=n_replace, replace=False):
            end = int(r.integers(6, n_months - 1))
            old["discontinue_m"] = end
            sku_n += 1
            new = dict(old)
            new.update(
                {
                    "sku_id": f"SKU{sku_n:04d}",
                    "name": f"New {old['name'].split(' ', 1)[1]}",
                    "unit_price": round(old["unit_price"] * float(r.uniform(1.0, 1.15)), 2),
                    "launch_m": end - int(r.integers(0, 2)),  # small overlap
                    "discontinue_m": None,
                    "_base": old["_base"] * float(r.uniform(0.85, 1.3)),
                }
            )
            rows.append(new)
            transitions.append(
                {
                    "from_sku": old["sku_id"],
                    "to_sku": new["sku_id"],
                    "effective": str(HISTORY_START + new["launch_m"]),
                    "transfer_ratio": round(float(r.uniform(0.7, 1.0)), 2),
                }
            )

    skus = pd.DataFrame(rows)
    skus["launch"] = [str(HISTORY_START + m) for m in skus["launch_m"]]
    skus["discontinued"] = [None if pd.isna(m) else str(HISTORY_START + int(m)) for m in skus["discontinue_m"]]
    return skus, pd.DataFrame(transitions)


@lru_cache(maxsize=8)
def build_world(cfg: WorldConfig = WorldConfig(), n_months: int = 72) -> World:
    stores = build_stores(cfg)
    skus, transitions = build_skus(cfg, n_months)
    regions = (
        stores.groupby("region")
        .agg(stores=("store_id", "count"), states=("state", lambda s: sorted(set(s))))
        .reset_index()
    )
    return World(cfg, regions, stores, skus, transitions)


def public(df: pd.DataFrame) -> pd.DataFrame:
    """Drop latent simulation columns (prefixed with _ or internal indices)."""
    return df[[c for c in df.columns if not c.startswith("_") and not c.endswith("_m")]]
