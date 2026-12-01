"""Split monthly sales into days.

A month's units for each (store, SKU) are spread over its days with a
multinomial draw, so daily rows always add up to the monthly table exactly.
Day weights follow Brazilian shopping habits: busy Fridays and Saturdays,
payday (5th-10th business days), Mother's Day weekend, Black Friday and
the run-up to Christmas.
"""

import numpy as np
import pandas as pd

from .rng import rng
from .world import HISTORY_START

WEEKDAY = np.array([0.88, 0.86, 0.9, 0.95, 1.12, 1.32, 0.97])  # Mon..Sun


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> pd.Timestamp:
    first = pd.Timestamp(year=year, month=month, day=1)
    return first + pd.Timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def day_weights(period: pd.Period) -> np.ndarray:
    """Relative weight of each day in the month (sums to 1)."""
    days = pd.date_range(period.start_time, period.end_time.normalize(), freq="D")
    w = WEEKDAY[days.weekday].copy()
    w[(days.day >= 5) & (days.day <= 10)] *= 1.12  # payday
    w[days.day == 20] *= 1.06  # mid-month advance (vale)
    y, m = period.year, period.month
    if m == 5:  # Mother's Day: 2nd Sunday of May, shopping on the days before
        md = _nth_weekday(y, 5, 6, 2)
        w[(days >= md - pd.Timedelta(days=3)) & (days <= md)] *= 1.6
    if m == 11:  # Black Friday: the Friday after the 4th Thursday
        bf = _nth_weekday(y, 11, 3, 4) + pd.Timedelta(days=1)
        w[days == bf] *= 3.0
        w[(days > bf) & (days <= bf + pd.Timedelta(days=3))] *= 1.5
    if m == 12:
        w[(days.day >= 18) & (days.day <= 23)] *= 1.5
        w[days.day == 24] *= 1.8
        w[days.day == 25] *= 0.15  # most stores close on Christmas Day
    if m == 1:
        w[days.day == 1] *= 0.15
    return w / w.sum()


def split_month(month: pd.DataFrame, seed: int) -> pd.DataFrame:
    """Daily rows (date, store, SKU) for one month's sales; zero days dropped."""
    period = pd.Period(month["month"].iloc[0], freq="M")
    p = day_weights(period)
    r = rng(seed, "daily", (period - HISTORY_START).n)
    counts = r.multinomial(month["units"].to_numpy(), p)  # (rows, days)
    ri, di = np.nonzero(counts)
    units = counts[ri, di]
    out = month.iloc[ri][["store_id", "sku_id", "region", "category", "promo"]].reset_index(drop=True)
    out.insert(0, "date", (period.start_time + pd.to_timedelta(di, unit="D")).date)
    out["units"] = units.astype(int)
    out["revenue"] = np.round(units * month["unit_price"].to_numpy()[ri], 2)
    return out
