// Typed clients for the demos APIs (same origin: CloudFront routes /sim and /ml).
import { useEffect, useState } from "react";

export type Point = { month: string; units: number };
export type Band = { month: string; p10: number; p50: number; p90: number; base: number };
export type Level = "total" | "region" | "store" | "sku";

export type Series = {
  id: string;
  level: Level;
  name: string;
  region?: string;
  store_id?: string;
  sku_id?: string;
  category?: string;
  model: string;
  backtest_wape: number | null;
  baseline_wape: number | null;
  history: Point[];
  forecast: Band[];
};

export type Network = { month: string; horizon: string[]; series: Series[] };
export type StoreForecast = Network & {
  replaced_skus: { from_sku: string; to_sku: string; effective: string; transfer_ratio: number }[];
};
export type Summary = {
  month: string;
  finished_at: string;
  duration_s: number;
  n_series: number;
  models: Record<string, number>;
  backtest: Record<string, { median_wape: number; median_baseline_wape: number }>;
};
export type Health = { status: string; through: string | null };

const cache = new Map<string, Promise<unknown>>();

export function getJSON<T>(url: string): Promise<T> {
  if (!cache.has(url)) {
    const p = fetch(url).then((r) => {
      if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
      return r.json();
    });
    p.catch(() => cache.delete(url));
    cache.set(url, p);
  }
  return cache.get(url) as Promise<T>;
}

export type Remote<T> = { data?: T; error?: string; loading: boolean };

export function useJSON<T>(url: string | null): Remote<T> {
  const [state, setState] = useState<Remote<T>>({ loading: !!url });
  useEffect(() => {
    if (!url) return;
    let live = true;
    setState((s) => ({ data: s.data, loading: true }));
    getJSON<T>(url).then(
      (data) => live && setState({ data, loading: false }),
      (e: Error) => live && setState({ error: e.message, loading: false }),
    );
    return () => {
      live = false;
    };
  }, [url]);
  return state;
}

export const api = {
  health: "/sim/health",
  summary: "/ml/forecast/summary",
  network: "/ml/forecast/network",
  store: (id: string) => `/ml/forecast/store/${encodeURIComponent(id)}`,
};

export const purchaseApi = {
  network: "/ml/purchase/network",
  store: (id: string) => `/ml/purchase/store/${encodeURIComponent(id)}`,
};
