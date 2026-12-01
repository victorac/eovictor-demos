import type { Series } from "./api";

/** Forecast total over the horizon (P50) and the same months a year earlier. */
export function horizon(s: Series) {
  const next = s.forecast.reduce((a, f) => a + f.p50, 0);
  const byMonth = new Map(s.history.map((h) => [h.month, h.units]));
  let prev = 0;
  let complete = true;
  for (const f of s.forecast) {
    const [y, m] = f.month.split("-");
    const v = byMonth.get(`${Number(y) - 1}-${m}`);
    if (v == null) complete = false;
    else prev += v;
  }
  return { next, prev, yoy: complete && prev > 0 ? next / prev - 1 : null };
}

export const MODEL_LABEL: Record<string, string> = {
  AutoETS: "ETS",
  AutoTheta: "Theta",
  SeasonalNaive: "Seasonal naive",
  CrostonOptimized: "Croston",
  RecentMean: "Recent mean",
  Zero: "Zero",
};
