"""Read-only API over results produced by the batch jobs.

No model is fitted here: requests only read precomputed results from storage.

    uv run uvicorn ml.api:server --port 8001
"""

import os
from collections import OrderedDict

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware

from ml.storage import get_storage

ROOT_PATH = os.environ.get("ROOT_PATH", "")  # e.g. /ml behind CloudFront
CACHE_MAX_AGE = int(os.environ.get("CACHE_MAX_AGE", "300"))
# A parsed store file is a few MB; bound the in-memory cache.
CACHE_ENTRIES = int(os.environ.get("ML_CACHE_ENTRIES", "64"))

app = FastAPI(title="eovictor demos: ML API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://demos.eovictor.com", "http://localhost:5173"],
    allow_methods=["GET"],
    allow_headers=["*"],
)
storage = get_storage()
Seed = Query(42, ge=0, le=10_000)
Month = Query(None, pattern=r"^\d{4}-\d{2}$", description="Defaults to the latest completed run.")


@app.middleware("http")
async def cache_headers(request: Request, call_next):
    response = await call_next(request)
    if request.method == "GET" and response.status_code == 200:
        response.headers["Cache-Control"] = f"public, max-age={CACHE_MAX_AGE}"
    return response


_cache: OrderedDict[str, object] = OrderedDict()


def _read_immutable(key: str):
    # Results for a given month never change once written, so cache hits
    # (but not misses: a running job may write the key later). LRU-bounded.
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    data = storage.get_json(key)
    if data is not None:
        _cache[key] = data
        if len(_cache) > CACHE_ENTRIES:
            _cache.popitem(last=False)
    return data


def _month(seed: int, month: str | None) -> str:
    if month:
        return month
    latest = storage.get_json(f"forecasts/{seed}/latest.json")  # not cached: changes monthly
    if not latest:
        raise HTTPException(503, "No forecast run has completed yet.")
    return latest["month"]


def _read(key: str):
    data = _read_immutable(key)
    if data is None:
        raise HTTPException(404, f"No result at {key}")
    return data


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/forecast/summary", tags=["forecast"])
def forecast_summary(seed: int = Seed, month: str | None = Month):
    """Run metadata: duration, model mix, backtest accuracy by level."""
    return _read(f"forecasts/{seed}/{_month(seed, month)}/summary.json")


@app.get("/forecast/network", tags=["forecast"])
def forecast_network(seed: int = Seed, month: str | None = Month):
    """Reconciled forecast for total -> region -> store, with P10/P50/P90."""
    return _read(f"forecasts/{seed}/{_month(seed, month)}/network.json")


@app.get("/forecast/store/{store_id}", tags=["forecast"])
def forecast_store(store_id: str, seed: int = Seed, month: str | None = Month):
    """Reconciled forecast for one store and each of its SKUs."""
    return _read(f"forecasts/{seed}/{_month(seed, month)}/stores/{store_id}.json")


@app.get("/purchase/network", tags=["purchase"])
def purchase_network(seed: int = Seed, month: str | None = Month):
    """Purchase plan summary for every store: budget, order value, fill rate."""
    return _read(f"forecasts/{seed}/{_month(seed, month)}/purchase/network.json")


@app.get("/purchase/store/{store_id}", tags=["purchase"])
def purchase_store(store_id: str, seed: int = Seed, month: str | None = Month):
    """One store's order lines, with the demand quantiles and costs needed to re-plan."""
    return _read(f"forecasts/{seed}/{_month(seed, month)}/purchase/stores/{store_id}.json")


# Behind CloudFront the API lives under a path prefix (/ml) that is forwarded
# unchanged, so mount the app there.
server = app
if ROOT_PATH:
    server = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    server.mount(ROOT_PATH, app)
