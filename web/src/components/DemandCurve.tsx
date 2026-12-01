import * as Plot from "@observablehq/plot";
import { useEffect, useRef } from "react";
import type { Line } from "../purchase";
import { num } from "../format";
import { useThemeColors, useWidth } from "./FanChart";

/** P(demand > x) for one SKU, with today's stock and the stock after the order. */
export function DemandCurve({ line, levels, height = 200 }: { line: Line; levels: number[]; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const width = useWidth(ref);
  const c = useThemeColors();

  useEffect(() => {
    const el = ref.current;
    if (!el || !width) return;
    const mid = Math.floor(levels.length / 2);
    const tail = line.q.at(-1)! + (line.q.at(-1)! - line.q[mid]) + 1;
    const pts = [{ x: 0, s: 1 }, ...line.q.map((x, i) => ({ x, s: 1 - levels[i] })), { x: tail, s: 0 }];
    const after = line.position + line.order_units;
    const xmax = Math.max(tail, after) * 1.05;
    const chart = Plot.plot({
      width, height, marginLeft: 40, marginBottom: 30, marginTop: 14,
      style: { background: "transparent", color: c.muted, fontSize: "11px" },
      x: { domain: [0, xmax], label: "units this month →", labelAnchor: "right" },
      y: { domain: [0, 1], label: "↑ P(demand > x)", tickFormat: "%", grid: true },
      marks: [
        Plot.areaY(pts, { x: "x", y: "s", fill: c.band, fillOpacity: 0.15 }),
        Plot.lineY(pts, { x: "x", y: "s", stroke: c.band, strokeWidth: 2 }),
        Plot.ruleX([line.position], { stroke: c.muted, strokeDasharray: "3,3" }),
        Plot.text([line.position], { x: (d: number) => d, y: 0.1, text: () => `stock ${num(line.position)}`, textAnchor: "start", dx: 4, fill: c.muted }),
        line.order_units > 0 ? Plot.ruleX([after], { stroke: c.text, strokeWidth: 1.5 }) : null,
        line.order_units > 0
          ? Plot.text([after], { x: (d: number) => d, y: 0.85, text: () => `after order ${num(after)}`, textAnchor: "start", dx: 4, fill: c.text })
          : null,
      ],
    });
    el.replaceChildren(chart);
    return () => chart.remove();
  }, [line, levels, width, height, c]);

  return <div ref={ref} className="chart" style={{ height }} role="img" aria-label={`Demand distribution for ${line.name}`} />;
}
