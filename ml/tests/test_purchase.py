import numpy as np
import pandas as pd

from ml.forecast import Q_LEVELS
from ml.purchase import Params, cdf, expected_sales, plan_store

HOLD = 0.05


def _lines(n=3, **kw):
    base = dict(price=10.0, cost=6.0, holding=0.05, pack=6, position=0, orderable=True)
    return pd.DataFrame([{**base, **kw, "sku_id": f"K{i}"} for i in range(n)])


def _q(mean, n=3, sd=None):
    sd = sd or mean * 0.3
    from statistics import NormalDist

    z = np.array([NormalDist().inv_cdf(p) for p in Q_LEVELS])
    return np.tile(np.clip(mean + sd * z, 0, None), (n, 1))


def test_cdf_monotone():
    q = _q(100, 1)
    y = np.linspace(0, 300, 50)[None, :]
    f = cdf(y, q)[0]
    assert f[0] == 0 and f[-1] == 1 and (np.diff(f) >= 0).all()
    assert abs(cdf(np.array([[q[0, 9]]]), q)[0, 0] - 0.5) < 1e-6


def test_expected_sales_bounded():
    q = _q(100, 1)
    assert 0 < expected_sales(np.array([80.0]), q)[0] <= 80
    assert abs(expected_sales(np.array([1e9]), q)[0] - 100) < 5


def test_unconstrained_hits_critical_ratio():
    lines, q = _lines(), _q(100)
    plan, s = plan_store(lines, q, budget=1e9)
    cr = (10 - 6) / (10 - 6 + HOLD * 6)
    assert s["shadow_price"] == 0
    assert (abs(plan["service"] - cr) < 0.06).all()


def test_budget_binds_and_ranks_by_value():
    lines = _lines(price=10.0)
    lines.loc[0, "price"] = 20.0  # far more profitable
    plan, s = plan_store(lines, _q(100), budget=700)
    assert s["order_value"] <= 700 and s["shadow_price"] > 0
    assert plan.loc[0, "order_units"] > plan.loc[1, "order_units"]
    assert plan["trimmed"].any()


def test_position_and_phase_out():
    lines = _lines(position=0)
    lines.loc[1, "position"] = 500
    lines.loc[2, "orderable"] = False
    plan, _ = plan_store(lines, _q(100), budget=1e9)
    assert plan.loc[0, "order_units"] > 0
    assert plan.loc[1, "order_units"] == 0 and plan.loc[1, "overstock"]
    assert plan.loc[2, "order_units"] == 0
    assert (plan["order_units"] % 6 == 0).all()


def test_min_line_value():
    lines = _lines(n=1, pack=1, cost=1.0, price=2.0)
    plan, _ = plan_store(lines, _q(5, 1), budget=1e9, params=Params(min_line_value=40))
    assert plan.loc[0, "order_units"] == 0 and plan.loc[0, "below_min"]
