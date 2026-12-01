"""Read-only API over the demos data lake (DuckDB on Parquet).

The daily generator job (sim.jobs.generate) writes the lake; this service
keeps a local copy in sync and serves it. It never simulates on request.
"""

import json
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import duckdb
import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from sim.lake import LAKE_URL, Lake

ROOT_PATH = os.environ.get("ROOT_PATH", "")  # e.g. /sim behind CloudFront
CACHE_MAX_AGE = int(os.environ.get("CACHE_MAX_AGE", "300"))
LAKE_CACHE = Path(os.environ.get("LAKE_CACHE", "/tmp/lake-cache"))
SYNC_SECONDS = int(os.environ.get("LAKE_SYNC_SECONDS", "600"))
MAX_DAILY_RANGE = 400  # days per daily request
MIN_HISTORY_MONTHS = 24  # as_of must leave at least two years of history

log = logging.getLogger("sim-api")


class Data:
    """A local folder holding the lake: the lake itself when it is local, else a synced copy."""

    def __init__(self, url: str = LAKE_URL):
        self.lake = Lake(url)
        self.local = url.startswith("file://")
        self.root = Path(self.lake.root) if self.local else LAKE_CACHE
        self.db = duckdb.connect(config={"memory_limit": "256MB", "threads": 2})
        self.has_views = False
        self.synced = threading.Event()

    def sync(self) -> int:
        """Download new or changed files (manifest last); returns how many."""
        todo = []
        if not self.local:
            remote = self.lake.list("retail/")
            todo = [k for k, size in remote.items() if not ((p := self.root / k).exists() and p.stat().st_size == size)]
            files = [k for k in todo if not k.endswith(".json")]
            with ThreadPoolExecutor(16) as pool:
                list(pool.map(lambda k: self.lake.download(k, self.root / k), files))
            for k in set(todo) - set(files):
                self.lake.download(k, self.root / k)
        if not self.has_views and self.manifest():
            r = self.root / "retail"
            src = "read_parquet('{}/{}/*/*.parquet', hive_partitioning=true, hive_types={{'{}': {}}})"
            self.db.execute(
                f"create or replace view sales_monthly as select * from {src.format(r, 'sales_monthly', 'month', 'VARCHAR')};"
                f"create or replace view sales_daily as select * from {src.format(r, 'sales_daily', 'date', 'DATE')};"
                f"create or replace view inventory as select * from {src.format(r, 'inventory', 'month', 'VARCHAR')};"
            )
            self.has_views = True
        self.synced.set()
        return len(todo)

    def manifest(self) -> dict | None:
        p = self.root / "retail/_manifest.json"
        return json.loads(p.read_text()) if p.exists() else None

    def dim(self, name: str) -> pd.DataFrame:
        return pd.read_parquet(self.root / f"retail/dims/{name}.parquet")

    def query(self, sql: str, params: list | None = None) -> pd.DataFrame:
        return self.db.cursor().execute(sql, params or []).df()


data = Data()


def _sync_loop(stop: threading.Event) -> None:
    while True:
        try:
            if n := data.sync():
                log.info("synced %d files", n)
        except Exception:
            log.exception("lake sync failed")
        if stop.wait(SYNC_SECONDS):
            return


@asynccontextmanager
async def lifespan(_: FastAPI):
    stop = threading.Event()
    threading.Thread(target=_sync_loop, args=(stop,), daemon=True).start()
    yield
    stop.set()


app = FastAPI(
    title="eovictor demos: data API",
    description="Synthetic Brazilian retail data for the eovictor.com demos, served from a daily-updated data lake.",
    version="0.2.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://demos.eovictor.com", "http://localhost:5173"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.middleware("http")
async def readiness_and_caching(request: Request, call_next):
    if not request.url.path.endswith("/health") and not (data.synced.is_set() and data.has_views):
        return JSONResponse({"detail": "The data lake is still loading."}, status_code=503)
    response = await call_next(request)
    if request.method == "GET" and response.status_code == 200:
        response.headers["Cache-Control"] = f"public, max-age={CACHE_MAX_AGE}"
    return response


def manifest() -> dict:
    m = data.manifest()
    if m is None:
        raise HTTPException(503, "The data lake is still loading.")
    return m


def current_month(as_of: str | None = None) -> str:
    """The month in progress (or as_of). Monthly history covers months before it."""
    m = manifest()
    if as_of is None:
        return m["current_month"]
    lo = str(pd.Period(m["history_start"], freq="M") + MIN_HISTORY_MONTHS)
    if not (lo <= as_of <= m["current_month"]):
        raise HTTPException(400, f"as_of must be between {lo} and {m['current_month']}")
    return as_of


AsOf = Query(None, pattern=r"^\d{4}-\d{2}$", description="View the data as if the current month were YYYY-MM.")
MONTH, DAY = r"^\d{4}-\d{2}$", r"^\d{4}-\d{2}-\d{2}$"  # a Query() object must not be shared between parameters

LEVELS = {
    "total": [],
    "region": ["region"],
    "store": ["region", "store_id"],
    "category": ["category"],
    "sku": ["sku_id"],
    "region_sku": ["region", "sku_id"],
    "store_sku": ["store_id", "sku_id"],
}
Level = Literal[tuple(LEVELS)]  # type: ignore[valid-type]


def records(df: pd.DataFrame) -> list[dict]:
    return df.astype(object).where(df.notna(), None).to_dict(orient="records")


def _where(**filters) -> tuple[list[str], list]:
    cols = [c for c, v in filters.items() if v]
    return [f"{c} = ?" for c in cols], [filters[c] for c in cols]


def _aggregate(view: str, time_col: str, level: str, where: list[str], params: list) -> list[dict]:
    keys = ", ".join([time_col, *LEVELS[level]])
    df = data.query(
        f"select {keys}, sum(units)::bigint as units, round(sum(revenue), 2) as revenue "
        f"from {view} where {' and '.join(where)} group by {keys} order by {keys}",
        params,
    )
    if time_col == "date":
        df["date"] = df["date"].astype(str)
    return records(df)


def _check_level(level: str, store_id: str | None, sku_id: str | None) -> None:
    if level == "store_sku" and not (store_id or sku_id):
        raise HTTPException(400, "level=store_sku requires store_id or sku_id to limit the payload.")


@app.get("/health")
def health():
    m = data.manifest()
    return {"status": "ok" if m else "loading", "through": m and m["through"]}


@app.get("/retail/meta")
def retail_meta(as_of: str | None = AsOf):
    m, current = manifest(), current_month(as_of)
    through = m["through"] if current == m["current_month"] else str(pd.Period(current, freq="M").start_time.date() - timedelta(days=1))
    skus = data.dim("skus")
    return {
        "current_month": current,
        "history_start": m["history_start"][:7],
        "data_through": through,
        "regions": records(data.dim("regions")),
        "stores": records(data.dim("stores")),
        "skus": records(skus[skus["launch"] <= current]),
    }


@app.get("/retail/sku-transitions")
def sku_transitions(as_of: str | None = AsOf):
    t = data.dim("transitions")
    return records(t[t["effective"] <= current_month(as_of)])


@app.get("/retail/sales")
def retail_sales(
    level: Level = "store_sku",
    region: str | None = None,
    store_id: str | None = None,
    sku_id: str | None = None,
    category: str | None = None,
    start: str | None = Query(None, pattern=MONTH),
    end: str | None = Query(None, pattern=MONTH),
    as_of: str | None = AsOf,
):
    """Monthly sales for complete months (before the current month)."""
    _check_level(level, store_id, sku_id)
    where, params = _where(region=region, store_id=store_id, sku_id=sku_id, category=category)
    where.append("month < ?")
    params.append(current_month(as_of))
    for op, val in ((">=", start), ("<=", end)):
        if val:
            where.append(f"month {op} ?")
            params.append(val)
    return _aggregate("sales_monthly", "month", level, where, params)


@app.get("/retail/sales/daily")
def retail_sales_daily(
    level: Level = "total",
    region: str | None = None,
    store_id: str | None = None,
    sku_id: str | None = None,
    category: str | None = None,
    start: str | None = Query(None, pattern=DAY),
    end: str | None = Query(None, pattern=DAY),
):
    """Daily sales up to yesterday. Defaults to the last 90 days; at most 400 days per request."""
    _check_level(level, store_id, sku_id)
    through = date.fromisoformat(manifest()["through"])
    end_d = min(date.fromisoformat(end), through) if end else through
    start_d = date.fromisoformat(start) if start else end_d - timedelta(days=89)
    if (end_d - start_d).days >= MAX_DAILY_RANGE:
        raise HTTPException(400, f"At most {MAX_DAILY_RANGE} days per request.")
    where, params = _where(region=region, store_id=store_id, sku_id=sku_id, category=category)
    return _aggregate("sales_daily", "date", level, [*where, "date between ? and ?"], [*params, start_d, end_d])


@app.get("/retail/inventory")
def retail_inventory(store_id: str | None = None, sku_id: str | None = None, as_of: str | None = AsOf):
    """On-hand and in-transit stock per store x SKU at the start of the month."""
    where, params = _where(store_id=store_id, sku_id=sku_id)
    df = data.query(
        f"select store_id, sku_id, on_hand, in_transit, month as as_of from inventory "
        f"where {' and '.join(['month = ?', *where])} order by store_id, sku_id",
        [current_month(as_of), *params],
    )
    return records(df)


# Behind CloudFront the API lives under a path prefix (/sim) that is forwarded
# unchanged, so mount the app there. Run `uvicorn app.main:server`.
server = app
if ROOT_PATH:
    server = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    server.mount(ROOT_PATH, app)
