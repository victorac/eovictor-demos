from fastapi.testclient import TestClient

from app.main import app
from sim.retail import inventory_snapshot, sales_history
from sim.world import WorldConfig, build_world

client = TestClient(app)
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


def test_api_endpoints():
    meta = client.get("/retail/meta", params={"seed": 7, "as_of": "2026-03"}).json()
    assert meta["current_month"] == "2026-03" and len(meta["stores"]) == 48
    assert not any(k.startswith("_") for k in meta["stores"][0])

    sales = client.get("/retail/sales", params={"level": "region", "seed": 7, "as_of": "2026-03"}).json()
    assert {"month", "region", "units", "revenue"} <= set(sales[0])

    assert client.get("/retail/sales", params={"seed": 7}).status_code == 400
    assert client.get("/retail/inventory", params={"store_id": "S001", "seed": 7}).status_code == 200
    assert client.get("/retail/sku-transitions", params={"seed": 7}).status_code == 200
