// Budget-constrained newsvendor: a port of ml/ml/purchase.py so the page can
// re-plan in the browser when the user changes the budget or holding cost.
// Keep the two in sync (tail rule, gain formula, marginal allocation).

export type Line = {
  sku_id: string; name: string; category: string;
  price: number; cost: number; holding: number; pack: number;
  on_hand: number; in_transit: number; position: number; forecast: number;
  orderable: boolean; phase_out: boolean; replaces: string | null;
  order_units: number; order_value: number; unconstrained_units: number;
  service: number; fill_rate: number; cover_months: number | null;
  trimmed: boolean; below_min: boolean; overstock: boolean; excess_units: number;
  q: number[];
};
export type PlanSummary = {
  budget: number; order_value: number; unconstrained_value: number; lines: number;
  expected_fill_rate: number | null; unconstrained_fill_rate: number | null;
  expected_margin: number; shadow_price: number; overstock_value: number;
};
export type StorePlan = {
  month: string; store_id: string; name: string; region: string;
  summary: PlanSummary; params: { holding_factor: number; min_line_value: number; budget: number };
  q_levels: number[]; lines: Line[];
};
export type NetworkPlan = {
  month: string;
  totals: { budget: number; order_value: number; unconstrained_value: number; overstock_value: number; stores_constrained: number };
  stores: ({ store_id: string; name: string; region: string } & PlanSummary)[];
};

const MAX_PACKS = 200;
const OVERSTOCK_MONTHS = 3;

function grid(q: number[], levels: number[]) {
  const mid = Math.floor(levels.length / 2);
  const tail = q[q.length - 1] + (q[q.length - 1] - q[mid]) + 1;
  const xs = [0, ...q, tail];
  const ps = [0, ...levels, 1];
  let prev = -Infinity;
  for (let i = 0; i < xs.length; i++) {
    xs[i] = Math.max(xs[i] + i * 1e-9, prev);
    prev = xs[i];
  }
  return { xs, ps, tail };
}

function interp(y: number, xs: number[], ps: number[]) {
  if (y <= xs[0]) return ps[0];
  if (y >= xs[xs.length - 1]) return ps[ps.length - 1];
  let i = 1;
  while (xs[i] < y) i++;
  const t = (y - xs[i - 1]) / (xs[i] - xs[i - 1] || 1);
  return ps[i - 1] + t * (ps[i] - ps[i - 1]);
}

function expectedSales(y: number, g: ReturnType<typeof grid>, steps = 64) {
  const top = Math.min(y, g.tail);
  if (top <= 0) return 0;
  let area = 0;
  let prevS = 1 - interp(0, g.xs, g.ps);
  for (let k = 1; k < steps; k++) {
    const x = (top * k) / (steps - 1);
    const s = 1 - interp(x, g.xs, g.ps);
    area += ((prevS + s) / 2) * (top / (steps - 1));
    prevS = s;
  }
  return area;
}

export type WhatIf = { budget: number; holdingFactor: number; minLineValue: number };

export function plan(store: StorePlan, w: WhatIf) {
  const lv = store.q_levels;
  const grids = store.lines.map((l) => grid(l.q, lv));
  const cand: { li: number; ratio: number; cost: number }[] = [];
  const free = store.lines.map(() => 0);

  store.lines.forEach((l, li) => {
    if (!l.orderable) return;
    const h = l.holding * w.holdingFactor;
    for (let j = 1; j <= MAX_PACKS; j++) {
      const F = interp(l.position + (j - 0.5) * l.pack, grids[li].xs, grids[li].ps);
      const gain = l.pack * ((l.price - l.cost) * (1 - F) - h * l.cost * F);
      if (gain <= 0) break;
      free[li] = j;
      cand.push({ li, ratio: gain / (l.pack * l.cost), cost: l.pack * l.cost });
    }
  });
  cand.sort((a, b) => b.ratio - a.ratio);

  const packs = store.lines.map(() => 0);
  let spent = 0;
  let shadow = 0;
  for (let i = 0; i < cand.length; i++) {
    if (spent + cand[i].cost > w.budget) {
      shadow = i > 0 ? cand[i - 1].ratio : 0;
      break;
    }
    spent += cand[i].cost;
    packs[cand[i].li]++;
  }

  let expS = 0, expD = 0, expS0 = 0, margin = 0, value = 0, unconstrained = 0, n = 0, overstock = 0;
  const lines = store.lines.map((l, i) => {
    let p = packs[i];
    const belowMin = p > 0 && p * l.pack * l.cost < w.minLineValue;
    if (belowMin) p = 0;
    const units = p * l.pack;
    const stock = l.position + units;
    const g = grids[i];
    const es = expectedSales(stock, g), ed = expectedSales(Infinity, g);
    expS += es; expD += ed; expS0 += expectedSales(l.position + free[i] * l.pack, g);
    margin += (l.price - l.cost) * es;
    value += units * l.cost;
    unconstrained += free[i] * l.pack * l.cost;
    if (units > 0) n++;
    const p50 = l.q[Math.floor(lv.length / 2)];
    const over = l.orderable && p50 > 0 && l.position > OVERSTOCK_MONTHS * p50;
    const excess = Math.max(0, Math.round(l.position - OVERSTOCK_MONTHS * p50));
    if (over) overstock += excess * l.cost;
    return {
      ...l,
      order_units: units,
      order_value: Math.round(units * l.cost * 100) / 100,
      unconstrained_units: free[i] * l.pack,
      service: interp(stock, g.xs, g.ps),
      fill_rate: ed > 0 ? es / ed : 1,
      cover_months: p50 > 0 ? stock / p50 : null,
      trimmed: l.orderable && units < free[i] * l.pack,
      below_min: belowMin,
      overstock: over,
      excess_units: excess,
    };
  });
  const summary: PlanSummary = {
    budget: w.budget, order_value: value, unconstrained_value: unconstrained, lines: n,
    expected_fill_rate: expD ? expS / expD : null, unconstrained_fill_rate: expD ? expS0 / expD : null,
    expected_margin: margin, shadow_price: shadow, overstock_value: overstock,
  };
  return { lines, summary };
}
