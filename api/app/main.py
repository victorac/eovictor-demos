import os
from typing import Literal

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from sim.retail import current_period, inventory_snapshot, sales_history
from sim.world import HISTORY_START, WorldConfig, build_world, public

# Deployment settings (all optional; defaults suit local development).
ROOT_PATH = os.environ.get("ROOT_PATH", "")  # e.g. /sim behind CloudFront
ALLOWED_SEEDS = {int(s) for s in os.environ.get("ALLOWED_SEEDS", "").split(",") if s.strip()}  # empty = any
CACHE_MAX_AGE = int(os.environ.get("CACHE_MAX_AGE", "300"))
MIN_AS_OF = HISTORY_START + 24  # forecasting needs at least two years of history

app = FastAPI(
    title="eovictor demos: simulation API",
    description="Deterministic, clock-driven synthetic data for the eovictor.com demos.",
    version="0.1.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://demos.eovictor.com", "http://localhost:5173"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.middleware("http")
async def guardrails(request: Request, call_next):
    """Bound memory (each seed / as_of month is a cached world) and set caching."""
    q = request.query_params
    if ALLOWED_SEEDS and "seed" in q and q["seed"].isdigit() and int(q["seed"]) not in ALLOWED_SEEDS:
        return JSONResponse({"detail": f"seed must be one of {sorted(ALLOWED_SEEDS)}"}, status_code=403)
    if as_of := q.get("as_of"):
        try:
            p = pd.Period(as_of, freq="M")
        except ValueError:
            p = None
        if p is not None and not (MIN_AS_OF <= p <= current_period()):
            return JSONResponse({"detail": f"as_of must be between {MIN_AS_OF} and {current_period()}"}, status_code=400)
    response = await call_next(request)
    if request.method == "GET" and response.status_code == 200:
        response.headers["Cache-Control"] = f"public, max-age={CACHE_MAX_AGE}"
    return response

Seed = Query(42, ge=0, le=10_000, description="World seed; same seed, same world.")
AsOf = Query(None, pattern=r"^\d{4}-\d{2}$", description="Simulate as if the current month were YYYY-MM.")

LEVELS = {
    "total": [],
    "region": ["region"],
    "store": ["region", "store_id"],
    "category": ["category"],
    "sku": ["sku_id"],
    "region_sku": ["region", "sku_id"],
    "store_sku": ["store_id", "sku_id"],
}


def records(df: pd.DataFrame) -> list[dict]:
    return df.astype(object).where(df.notna(), None).to_dict(orient="records")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/retail/meta")
def retail_meta(seed: int = Seed, as_of: str | None = AsOf):
    w = build_world(WorldConfig(seed=seed))
    current = current_period(as_of)
    skus = public(w.skus)
    skus = skus[pd.PeriodIndex(skus["launch"], freq="M") <= current]
    return {
        "current_month": str(current),
        "history_start": str(HISTORY_START),
        "regions": records(w.regions),
        "stores": records(public(w.stores)),
        "skus": records(skus),
    }


@app.get("/retail/sku-transitions")
def sku_transitions(seed: int = Seed, as_of: str | None = AsOf):
    t = build_world(WorldConfig(seed=seed)).transitions
    t = t[pd.PeriodIndex(t["effective"], freq="M") <= current_period(as_of)]
    return records(t)


@app.get("/retail/sales")
def retail_sales(
    level: Literal[tuple(LEVELS)] = "store_sku",  # type: ignore[valid-type]
    region: str | None = None,
    store_id: str | None = None,
    sku_id: str | None = None,
    category: str | None = None,
    start: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"),
    end: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"),
    seed: int = Seed,
    as_of: str | None = AsOf,
):
    df = sales_history(WorldConfig(seed=seed), as_of)
    for col, val in (("region", region), ("store_id", store_id), ("sku_id", sku_id), ("category", category)):
        if val:
            df = df[df[col] == val]
    if start:
        df = df[df["month"] >= start]
    if end:
        df = df[df["month"] <= end]
    if level == "store_sku" and not (store_id or sku_id):
        raise HTTPException(400, "level=store_sku requires store_id or sku_id to limit the payload.")
    out = df.groupby(["month", *LEVELS[level]], as_index=False).agg(
        units=("units", "sum"), revenue=("revenue", "sum")
    )
    out["revenue"] = out["revenue"].round(2)
    return records(out)


@app.get("/retail/inventory")
def retail_inventory(store_id: str | None = None, sku_id: str | None = None, seed: int = Seed, as_of: str | None = AsOf):
    df = inventory_snapshot(WorldConfig(seed=seed), as_of)
    if store_id:
        df = df[df["store_id"] == store_id]
    if sku_id:
        df = df[df["sku_id"] == sku_id]
    return records(df)



# Behind CloudFront the API lives under a path prefix (/sim) that is forwarded
# unchanged, so mount the app there. Run `uvicorn app.main:server`.
server = app
if ROOT_PATH:
    server = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    server.mount(ROOT_PATH, app)
