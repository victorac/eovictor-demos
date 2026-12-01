"""Hierarchical, probabilistic demand forecasting.

One hierarchy: total -> region -> store -> SKU (store x SKU is the bottom).

1. Base forecasts: a model zoo per series, the best model per series picked by
   a rolling-origin backtest (WAPE).
2. Reconciliation: WLS (variance-scaled MinT) so every level adds up. The
   system S'W⁻¹S x = S'W⁻¹ŷ is solved with preconditioned conjugate gradient
   on sparse matrices, which scales to tens of thousands of series.
3. Uncertainty: bootstrap whole cross-sectional residual vectors (keeping the
   correlation between series), reconcile every sample, take P10/P50/P90.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
import scipy.sparse as sp
from statsforecast import StatsForecast
from statsforecast.models import AutoETS, AutoTheta, CrostonOptimized, Naive, SeasonalNaive

H = 3
Z80 = 1.2816
BASELINE = "SeasonalNaive"
N_BOOT = 200
# Demand quantiles kept for the first horizon month (purchase planning).
Q_LEVELS = np.round(np.arange(0.05, 0.951, 0.05), 2)


# --------------------------------------------------------------------------- hierarchy


@dataclass
class Hierarchy:
    nodes: list[str]  # aggregates first, then bottom
    level: list[str]
    S: sp.csr_matrix  # (n_nodes, n_bottom)
    bottom: list[str]


def build_hierarchy(pairs: pd.DataFrame) -> Hierarchy:
    """pairs: columns region, store_id, sku_id (one row per bottom series)."""
    pairs = pairs.sort_values(["region", "store_id", "sku_id"]).reset_index(drop=True)
    bottom = [f"sku:{s}/{k}" for s, k in zip(pairs["store_id"], pairs["sku_id"])]
    groups: dict[str, np.ndarray] = {"total": np.arange(len(pairs))}
    levels = ["total"]
    for r, idx in pairs.groupby("region").indices.items():
        groups[f"region:{r}"] = idx
        levels.append("region")
    for s, idx in pairs.groupby("store_id").indices.items():
        groups[f"store:{s}"] = idx
        levels.append("store")
    rows = np.concatenate([np.full(len(v), i) for i, v in enumerate(groups.values())] + [len(groups) + np.arange(len(bottom))])
    cols = np.concatenate(list(groups.values()) + [np.arange(len(bottom))])
    S = sp.csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(len(groups) + len(bottom), len(bottom)))
    return Hierarchy(list(groups) + bottom, levels + ["sku"] * len(bottom), S, bottom)


# --------------------------------------------------------------------------- base forecasts


@dataclass
class BaseForecast:
    mean: pd.DataFrame  # node x H
    sigma: pd.DataFrame  # node x H
    residuals: pd.DataFrame  # month x node
    model: pd.Series
    backtest: pd.DataFrame  # node -> wape_model, wape_baseline


def to_long(wide: pd.DataFrame) -> pd.DataFrame:
    """Wide (month x series) -> statsforecast long format, trimming leading zeros."""
    arr = wide.to_numpy()
    started = np.cumsum(arr != 0, axis=0) > 0
    t, j = np.nonzero(started)
    ds = pd.PeriodIndex(wide.index, freq="M").to_timestamp()
    return pd.DataFrame({"unique_id": wide.columns.to_numpy()[j], "ds": ds[t], "y": arr[t, j]}).sort_values(
        ["unique_id", "ds"], kind="stable", ignore_index=True
    )


def _wape(df: pd.DataFrame, col: str) -> pd.Series:
    s = df.assign(err=(df["y"] - df[col]).abs()).groupby("unique_id")[["err", "y"]].sum()
    return s["err"] / s["y"].replace(0, np.nan)


def _pick(frame: pd.DataFrame, model: pd.Series, suffix: str = "") -> np.ndarray:
    chosen = model.reindex(frame["unique_id"]).to_numpy()
    out = np.full(len(frame), np.nan)
    for m in np.unique(chosen):
        mask = chosen == m
        out[mask] = frame.loc[mask, f"{m}{suffix}"].to_numpy()
    return out


def _base_stat(long: pd.DataFrame, h: int) -> BaseForecast:
    models = [AutoETS(season_length=12), AutoTheta(season_length=12), SeasonalNaive(season_length=12), CrostonOptimized()]
    sf = StatsForecast(models=models, freq="MS", n_jobs=-1, fallback_model=Naive())
    names = [repr(m) for m in models]
    ids = long["unique_id"].unique()

    long_enough = long.groupby("unique_id")["y"].transform("size") >= 18 + 3 * h
    cv = sf.cross_validation(df=long[long_enough], h=h, n_windows=3, step_size=h)
    scores = pd.DataFrame({m: _wape(cv, m) for m in names})
    model = scores.fillna(np.inf).idxmin(axis=1).reindex(ids).fillna("AutoETS")

    fc = sf.forecast(df=long, h=h, level=[80], fitted=True)
    fitted = sf.forecast_fitted_values()
    fc = fc.assign(mean=_pick(fc, model), hi=_pick(fc, model, "-hi-80"))
    fitted = fitted.assign(resid=fitted["y"] - _pick(fitted, model))

    mean = fc.pivot(index="unique_id", columns="ds", values="mean")
    sigma = ((fc.pivot(index="unique_id", columns="ds", values="hi") - mean) / Z80).clip(lower=1e-6)
    residuals = fitted.pivot(index="ds", columns="unique_id", values="resid")
    backtest = pd.DataFrame(
        {"wape_model": scores.min(axis=1), "wape_baseline": scores[BASELINE]}
    ).reindex(ids)
    return BaseForecast(mean.clip(lower=0), sigma, residuals, model, backtest)


def base_forecasts(long: pd.DataFrame, h: int = H) -> BaseForecast:
    n_obs = long.groupby("unique_id")["y"].transform("size")
    fc = _base_stat(long[n_obs >= 4], h)
    short = long[n_obs < 4]
    if short.empty:
        return fc
    # Brand-new series: flat forecast at the recent mean, wide uncertainty.
    last = short.groupby("unique_id")["y"].mean()
    mean = pd.DataFrame(np.repeat(last.to_numpy()[:, None], h, 1), index=last.index, columns=fc.mean.columns)
    return BaseForecast(
        pd.concat([fc.mean, mean]),
        pd.concat([fc.sigma, (mean * 0.5).clip(lower=1)]),
        fc.residuals,
        pd.concat([fc.model, pd.Series("RecentMean", index=last.index)]),
        fc.backtest.reindex(list(fc.backtest.index) + list(last.index)),
    )


# --------------------------------------------------------------------------- reconciliation


def _pcg(A_mv, b: np.ndarray, diag: np.ndarray, tol: float = 1e-8, maxiter: int = 500) -> np.ndarray:
    """Jacobi-preconditioned conjugate gradient, vectorised over the columns of b."""
    x = np.zeros_like(b)
    r = b - A_mv(x)
    z = r / diag[:, None]
    p = z.copy()
    rz = (r * z).sum(0)
    bnorm = np.linalg.norm(b, axis=0) + 1e-12
    for _ in range(maxiter):
        Ap = A_mv(p)
        alpha = rz / np.where((p * Ap).sum(0) == 0, 1, (p * Ap).sum(0))
        x += alpha * p
        r -= alpha * Ap
        if (np.linalg.norm(r, axis=0) / bnorm).max() < tol:
            break
        z = r / diag[:, None]
        rz_new = (r * z).sum(0)
        p = z + (rz_new / np.where(rz == 0, 1, rz)) * p
        rz = rz_new
    return x


def reconcile(base: BaseForecast, hier: Hierarchy, seed: int = 0) -> dict[str, np.ndarray]:
    """Returns node x H arrays p10, p50, p90, base, and q0: node x Q_LEVELS
    demand quantiles for the first horizon month, centred on the reconciled mean."""
    S, St = hier.S, hier.S.T.tocsr()
    yhat = base.mean.reindex(hier.nodes).fillna(0).to_numpy()
    sigma = base.sigma.reindex(hier.nodes).fillna(1e-6).to_numpy()
    resid = base.residuals.reindex(columns=hier.nodes).to_numpy()

    # WLS weights: in-sample residual variance per node.
    var = np.nan_to_num(np.nanvar(resid, axis=0), nan=0.0)
    var = np.where(var > 0, var, np.maximum(sigma[:, 0] ** 2, 1e-6))
    winv = 1 / var

    def A_mv(x):
        return St @ (winv[:, None] * (S @ x))

    diag = np.asarray(St @ winv).ravel()

    def rec(Y):
        return S @ _pcg(A_mv, St @ (winv[:, None] * Y), diag)

    mean = np.clip(rec(yhat), 0, None)

    # Bootstrap: one residual month for all nodes keeps cross-series correlation.
    rng = np.random.default_rng(seed)
    std = np.nan_to_num(resid / np.sqrt(var))
    rows = rng.integers(0, len(std), size=(N_BOOT, yhat.shape[1]))
    samples = np.stack([yhat + std[rows[b]].T * sigma for b in range(N_BOOT)], axis=2)  # node x H x B
    n, h, B = samples.shape
    rs = rec(samples.reshape(n, h * B)).reshape(n, h, B)
    rs = np.clip(rs, 0, None)
    p10, p90 = np.percentile(rs, 10, axis=2), np.percentile(rs, 90, axis=2)
    q0 = np.percentile(rs[:, 0, :], Q_LEVELS * 100, axis=1).T  # node x Q
    q0 = np.clip(q0 + (mean[:, :1] - np.median(rs[:, 0, :], axis=1, keepdims=True)), 0, None)
    return {"p50": mean, "p10": np.minimum(p10, mean), "p90": np.maximum(p90, mean), "base": yhat, "q0": q0}


# --------------------------------------------------------------------------- inputs


def splice_transitions(sales: pd.DataFrame, transitions: pd.DataFrame, skus: pd.DataFrame, current: str) -> pd.DataFrame:
    """Give replacement SKUs the scaled history of the SKU they replace, and drop
    SKUs that are already discontinued (their demand now lives in the successor)."""
    sales = sales[["month", "store_id", "sku_id", "units"]].copy()
    sales["units"] = sales["units"].astype(float)
    extra = []
    for _, t in transitions.iterrows():
        old = sales[(sales["sku_id"] == t["from_sku"]) & (sales["month"] < t["effective"])]
        extra.append(old.assign(sku_id=t["to_sku"], units=old["units"] * t["transfer_ratio"]))
    if extra:
        sales = pd.concat([sales, *extra]).groupby(["month", "store_id", "sku_id"], as_index=False)["units"].sum()
    gone = set(skus.loc[skus["discontinued"].notna() & (skus["discontinued"] <= current), "sku_id"])
    return sales[~sales["sku_id"].isin(gone)]


# --------------------------------------------------------------------------- run


def run_forecast(sales: pd.DataFrame, stores: pd.DataFrame, h: int = H, seed: int = 0) -> tuple[pd.DataFrame, BaseForecast, Hierarchy, dict]:
    """sales: month, store_id, sku_id, units (already spliced)."""
    region = stores.set_index("store_id")["region"]
    pairs = sales[["store_id", "sku_id"]].drop_duplicates().assign(region=lambda d: d["store_id"].map(region))
    hier = build_hierarchy(pairs)
    bottom = sales.assign(node="sku:" + sales["store_id"] + "/" + sales["sku_id"]).pivot_table(
        index="month", columns="node", values="units", aggfunc="sum", fill_value=0
    )[hier.bottom]
    wide = pd.DataFrame((hier.S @ bottom.to_numpy().T).T, index=bottom.index, columns=hier.nodes)
    base = base_forecasts(to_long(wide), h)
    rec = reconcile(base, hier, seed)
    return wide, base, hier, rec
