import * as Plot from "@observablehq/plot";
import { useEffect, useRef, useState } from "react";
import type { Series } from "../api";
import { compact, monthLabel, num, parseMonth } from "../format";

type Row = { date: Date; month: string; units?: number; p10?: number; p50?: number; p90?: number };

export function useThemeColors() {
  const read = () => {
    const s = getComputedStyle(document.documentElement);
    const v = (k: string) => s.getPropertyValue(k).trim();
    return { band: v("--band"), history: v("--history"), muted: v("--faint"), border: v("--border"), surface: v("--surface"), text: v("--text") };
  };
  const [c, setC] = useState(read);
  useEffect(() => {
    const mq = matchMedia("(prefers-color-scheme: dark)");
    const on = () => setC(read());
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return c;
}

export function useWidth(ref: React.RefObject<HTMLElement | null>) {
  const [w, setW] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.floor(e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, [ref]);
  return w;
}

export function rows(s: Series, months?: number): Row[] {
  const hist = months ? s.history.slice(-months) : s.history;
  const out: Row[] = hist.map((h) => ({ date: parseMonth(h.month), month: h.month, units: h.units }));
  const last = hist.at(-1);
  if (last) Object.assign(out[out.length - 1], { p10: last.units, p50: last.units, p90: last.units });
  for (const f of s.forecast) out.push({ date: parseMonth(f.month), month: f.month, p10: f.p10, p50: f.p50, p90: f.p90 });
  return out;
}

type Props = { series: Series; months?: number; height?: number; sparkline?: boolean };

/** History line, P10-P90 band and P50 forecast for one series. */
export function FanChart({ series, months = 36, height = 280, sparkline = false }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const width = useWidth(ref);
  const c = useThemeColors();

  useEffect(() => {
    const el = ref.current;
    if (!el || !width) return;
    const data = rows(series, months);
    const fc = data.filter((d) => d.p50 != null);
    const hist = data.filter((d) => d.units != null);
    const start = fc[0]?.date;
    const chart = Plot.plot({
      width,
      height,
      marginLeft: sparkline ? 0 : 48,
      marginRight: sparkline ? 0 : 12,
      marginTop: sparkline ? 4 : 12,
      marginBottom: sparkline ? 4 : 28,
      style: { background: "transparent", color: c.muted, fontSize: "11px" },
      x: { type: "utc", axis: sparkline ? null : "bottom", ticks: width < 500 ? 4 : 8, tickFormat: "%b %Y" },
      y: {
        axis: sparkline ? null : "left",
        grid: !sparkline,
        zero: !sparkline,
        ticks: 5,
        tickFormat: (v: number) => compact(v),
      },
      marks: [
        start && !sparkline ? Plot.rectX([0], { x1: start, x2: fc.at(-1)!.date, fill: c.band, fillOpacity: 0.04 }) : null,
        Plot.areaY(fc, { x: "date", y1: "p10", y2: "p90", fill: c.band, fillOpacity: 0.2 }),
        Plot.lineY(hist, { x: "date", y: "units", stroke: c.history, strokeWidth: 1.6 }),
        Plot.lineY(fc, { x: "date", y: "p50", stroke: c.band, strokeWidth: 2, strokeDasharray: "4,3" }),
        Plot.dot(fc.slice(1), { x: "date", y: "p50", fill: c.band, r: sparkline ? 0 : 2.5 }),
        sparkline
          ? null
          : Plot.tip(
              data,
              Plot.pointerX({
                x: "date",
                y: (d: Row) => d.units ?? d.p50,
                fill: c.surface,
                stroke: c.border,
                textPadding: 8,
                title: (d: Row) =>
                  d.units != null
                    ? `${monthLabel(d.month, true)}\nActual  ${num(d.units)}`
                    : `${monthLabel(d.month, true)} · forecast\nP50  ${num(d.p50!)}\nP10–P90  ${num(d.p10!)} – ${num(d.p90!)}`,
              }),
            ),
        sparkline ? null : Plot.ruleX(data, Plot.pointerX({ x: "date", stroke: c.muted, strokeOpacity: 0.4 })),
      ],
    });
    // Tip text inherits the page colour.
    chart.querySelectorAll?.("g[aria-label=tip]").forEach((g) => g.setAttribute("color", c.text));
    el.replaceChildren(chart);
    return () => chart.remove();
  }, [series, months, height, sparkline, width, c]);

  return <div ref={ref} className="chart" style={{ height }} role="img" aria-label={`Sales history and forecast for ${series.name}`} />;
}

export function Legend() {
  return (
    <div className="legend">
      <span><i className="swatch" /> Actual units</span>
      <span><i className="swatch p50" /> Forecast (P50)</span>
      <span><i className="swatch band" /> 80% interval (P10–P90)</span>
    </div>
  );
}
