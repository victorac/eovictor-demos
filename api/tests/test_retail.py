from datetime import date

import pandas as pd
from fastapi.testclient import TestClient

from app.main import app, data
from sim.jobs.generate import run
from sim.lake import Lake
from sim.retail import inventory_snapshot, sales_history
from sim.world import WorldConfig, build_world

from tests.conftest import THROUGH
CFG = WorldConfig(seed=7)


def test_world_is_deterministic():
    a, b = build_world(CFG), build_world.__wrapped__(CFG)
    assert a.stores.equals(b.stores) and a.skus.equals(b.skus)


def test_history_is_append_only():
    """Advancing the clock must not rewrite past months."""
    early = sales_history(CFG, "2025-06")
    later = sales_history(CFG, "2025-09")
    assert later["month"].max() == "2025-08"
    overlap = later[later["month"] < "2025-06"].reset_index(drop=True)
    assert overlap.equals(early.reset_index(drop=True))


def test_december_peak():
    df = sales_history(CFG, "2026-01")
    by_month = df[df["month"].str.startswith("2025")].groupby("month")["units"].sum()
    assert by_month.idxmax() == "2025-12"


def test_transitions_point_to_real_skus():
    w = build_world(CFG)
    ids = set(w.skus["sku_id"])
    assert set(w.transitions["from_sku"]) <= ids and set(w.transitions["to_sku"]) <= ids


def test_inventory_non_negative():
    inv = inventory_snapshot(CFG, "2026-03")
    assert (inv[["on_hand", "in_transit"]] >= 0).all().all()


def test_daily_adds_up_to_monthly():
    from sim.daily import split_month
    from sim.retail import month_frame, structural

    w = build_world(CFG)
    m = month_frame(w, structural(w), 30)
    d = split_month(m, CFG.seed)
    assert d["units"].sum() == m["units"].sum()
    assert d["date"].nunique() == pd.Period(m["month"].iloc[0], freq="M").days_in_month


def test_generate_is_incremental(tmp_path):
    lake = Lake(f"file://{tmp_path}")
    run(lake, seed=7, through=date(2024, 1, 10))
    run(lake, seed=7, through=date(2024, 2, 2))
    fresh = Lake(f"file://{tmp_path / 'fresh'}")
    run(fresh, seed=7, through=date(2024, 2, 2))
    assert lake.list("retail/sales_daily").keys() == fresh.list("retail/sales_daily").keys()
    a = lake.read_parquet("retail/sales_daily/date=2024-01-31/part-0.parquet")
    assert a.equals(fresh.read_parquet("retail/sales_daily/date=2024-01-31/part-0.parquet"))
    assert "retail/sales_monthly/month=2024-01/part-0.parquet" in lake.list("retail/")
    assert "retail/sales_monthly/month=2024-02/part-0.parquet" not in lake.list("retail/")


def test_api_endpoints():
    with TestClient(app) as client:
        assert data.synced.wait(30)
        meta = client.get("/retail/meta").json()
        assert meta["current_month"] == "2026-03" and meta["data_through"] == str(THROUGH)
        assert len(meta["stores"]) == 48 and not any(k.startswith("_") for k in meta["stores"][0])

        sales = client.get("/retail/sales", params={"level": "region"}).json()
        assert {"month", "region", "units", "revenue"} <= set(sales[0])
        assert max(r["month"] for r in sales) == "2026-02"
        old = client.get("/retail/sales", params={"level": "total", "as_of": "2025-06"}).json()
        assert old[-1]["month"] == "2025-05"
        assert client.get("/retail/sales", params={"as_of": "2027-01", "level": "total"}).status_code == 400

        # Monthly totals agree with the simulator.
        ref = sales_history(CFG, "2026-03").groupby("month")["units"].sum()
        total = {r["month"]: r["units"] for r in client.get("/retail/sales", params={"level": "total"}).json()}
        assert total == ref.to_dict()

        daily = client.get("/retail/sales/daily", params={"level": "store", "start": "2026-03-01"}).json()
        assert max(r["date"] for r in daily) == str(THROUGH)
        assert client.get("/retail/sales/daily", params={"start": "2024-01-01"}).status_code == 400

        assert client.get("/retail/sales").status_code == 400
        inv = client.get("/retail/inventory", params={"store_id": "S001"}).json()
        assert inv and inv[0]["as_of"] == "2026-03"
        assert client.get("/retail/sku-transitions").status_code == 200
        assert client.get("/health").json()["through"] == str(THROUGH)
