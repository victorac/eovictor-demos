import json

import numpy as np
import pandas as pd
import pytest

from ml.forecast import run_forecast, splice_transitions
from ml.storage import LocalStorage


@pytest.fixture(scope="module")
def result():
    rng = np.random.default_rng(0)
    months = [str(p) for p in pd.period_range("2022-01", "2026-02", freq="M")]
    season = 1 + 0.3 * np.sin(np.arange(len(months)) * 2 * np.pi / 12)
    rows = []
    for s, region in [("S1", "North"), ("S2", "North"), ("S3", "South")]:
        for k in range(6):
            base = rng.uniform(5, 50)
            units = rng.poisson(base * season)
            rows += [{"month": m, "store_id": s, "sku_id": f"K{k}", "units": u} for m, u in zip(months, units)]
    sales = pd.DataFrame(rows)
    stores = pd.DataFrame({"store_id": ["S1", "S2", "S3"], "region": ["North", "North", "South"]})
    return run_forecast(sales, stores, h=3)


def test_hierarchy_shape(result):
    _, _, hier, _ = result
    assert hier.nodes[:3] == ["total", "region:North", "region:South"]
    assert hier.S.shape == (1 + 2 + 3 + 18, 18)


def test_reconciled_is_coherent(result):
    _, _, hier, rec = result
    bottom = rec["p50"][-len(hier.bottom):]
    np.testing.assert_allclose(rec["p50"], hier.S @ bottom, rtol=1e-5)


def test_bands_ordered(result):
    _, _, _, rec = result
    assert (rec["p10"] <= rec["p50"]).all() and (rec["p50"] <= rec["p90"]).all()
    assert (rec["p90"] > rec["p10"]).mean() > 0.9


def test_splice_transitions():
    sales = pd.DataFrame(
        {"month": ["2025-01", "2025-02", "2025-03"], "store_id": "S1", "sku_id": ["A", "A", "B"], "units": [10, 10, 12]}
    )
    tr = pd.DataFrame([{"from_sku": "A", "to_sku": "B", "effective": "2025-03", "transfer_ratio": 0.5}])
    skus = pd.DataFrame({"sku_id": ["A", "B"], "discontinued": ["2025-03", None]})
    out = splice_transitions(sales, tr, skus, "2025-04")
    assert set(out["sku_id"]) == {"B"}
    assert out.sort_values("month")["units"].tolist() == [5, 5, 12]


def test_local_storage_roundtrip(tmp_path):
    s = LocalStorage(str(tmp_path))
    s.put_json("a/b.json", {"x": 1})
    assert s.get_json("a/b.json") == {"x": 1}
    assert s.get_json("missing.json") is None
    assert json.loads((tmp_path / "a/b.json").read_text()) == {"x": 1}


def test_lake_reader(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq

    from ml.lake import LakeReader

    r = tmp_path / "retail"
    (r / "dims").mkdir(parents=True)
    (r / "_manifest.json").write_text(json.dumps({"seed": 1, "current_month": "2025-03", "through": "2025-03-04"}))
    pq.write_table(pa.table({"store_id": ["S1"], "region": ["North"]}), r / "dims/stores.parquet")
    pq.write_table(pa.table({"sku_id": ["A", "B"], "launch": ["2024-01", "2025-06"]}), r / "dims/skus.parquet")
    pq.write_table(pa.table({"from_sku": ["A"], "to_sku": ["B"], "effective": ["2025-06"], "transfer_ratio": [1.0]}), r / "dims/transitions.parquet")
    for m in ["2025-01", "2025-02", "2025-03"]:
        (r / f"sales_monthly/month={m}").mkdir(parents=True)
        pq.write_table(pa.table({"store_id": ["S1"], "sku_id": ["A"], "units": [3], "revenue": [9.0]}), r / f"sales_monthly/month={m}/part-0.parquet")

    lake = LakeReader(f"file://{tmp_path}")
    assert list(lake.meta()["skus"]["sku_id"]) == ["A"] and lake.transitions().empty
    assert lake.store_sku_sales()["month"].tolist() == ["2025-01", "2025-02"]
    assert LakeReader(f"file://{tmp_path}", as_of="2025-02").store_sku_sales()["month"].tolist() == ["2025-01"]
