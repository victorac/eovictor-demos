import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { purchaseApi, useJSON } from "../api";
import { type Col, Kpi, Load, SortTable } from "../components/ui";
import { monthLabel, money, moneyCompact, pct } from "../format";
import type { NetworkPlan } from "../purchase";

type Row = NetworkPlan["stores"][number];

export default function Purchase() {
  const r = useJSON<NetworkPlan>(purchaseApi.network);
  return (
    <div className="page">
      <section className="hero">
        <span className="eyebrow">Demo · Purchase recommendations</span>
        <h1>Monthly purchase plan</h1>
        <p className="lede">
          What each franchise store should order this month, SKU by SKU. The plan weighs forecast demand and its
          uncertainty against margins and the cost of excess stock, within each store's purchasing budget. It orders in
          whole case packs and skips SKUs being phased out.
        </p>
      </section>
      <Load r={r} height={420}>{(d) => <Overview d={d} />}</Load>
      <Method />
    </div>
  );
}

function Overview({ d }: { d: NetworkPlan }) {
  const navigate = useNavigate();
  const [region, setRegion] = useState("");
  const [sort, setSort] = useState({ key: "gap", desc: true });
  const regions = [...new Set(d.stores.map((s) => s.region))].sort();
  const rows = d.stores.filter((s) => !region || s.region === region);
  const t = d.totals;
  const fill = d.stores.reduce((a, s) => a + (s.expected_fill_rate ?? 0) * s.budget, 0) / t.budget;

  const cols = useMemo<Col<Row>[]>(
    () => [
      { key: "name", label: "Store", value: (s) => s.name },
      { key: "region", label: "Region", hideSm: true, value: (s) => s.region },
      { key: "budget", label: "Budget", num: true, value: (s) => s.budget, render: (s) => money(s.budget) },
      { key: "order", label: "Order", num: true, value: (s) => s.order_value, render: (s) => money(s.order_value) },
      {
        key: "gap", label: "Cut by budget", num: true, value: (s) => s.unconstrained_value - s.order_value,
        render: (s) => { const g = s.unconstrained_value - s.order_value; return g > 1 ? <span className="bad">{money(g)}</span> : <span className="faint">–</span>; },
      },
      { key: "fill", label: "Expected fill rate", num: true, value: (s) => s.expected_fill_rate, render: (s) => pct(s.expected_fill_rate) },
      { key: "over", label: "Overstock", num: true, hideSm: true, value: (s) => s.overstock_value, render: (s) => (s.overstock_value > 0 ? money(s.overstock_value) : <span className="faint">–</span>) },
    ],
    [],
  );

  return (
    <>
      <section className="grid grid-4">
        <Kpi label={`Orders, ${monthLabel(d.month, true)}`} value={moneyCompact(t.order_value)} sub={<>of {moneyCompact(t.budget)} total budget</>} />
        <Kpi label="Stores limited by budget" value={`${t.stores_constrained} / ${d.stores.length}`} sub={<>{moneyCompact(t.unconstrained_value - t.order_value)} of worthwhile orders cut</>} />
        <Kpi label="Expected fill rate" value={pct(fill)} sub="share of forecast demand covered by stock" />
        <Kpi label="Overstock to move" value={moneyCompact(t.overstock_value)} sub="at cost, above 3 months of demand" />
      </section>
      <section className="card">
        <div className="card-head">
          <div>
            <h2>Stores</h2>
            <p className="faint" style={{ fontSize: "0.85rem" }}>Open a store to review its order lines and try other budgets.</p>
          </div>
          <select value={region} onChange={(e) => setRegion(e.target.value)} aria-label="Region filter">
            <option value="">All regions ({d.stores.length})</option>
            {regions.map((r) => <option key={r}>{r}</option>)}
          </select>
        </div>
        <SortTable rows={rows} cols={cols} sort={sort} onSort={setSort} rowKey={(s) => s.store_id} onRow={(s) => navigate(`/recommendations/store/${s.store_id}`)} />
      </section>
    </>
  );
}

function Method() {
  return (
    <section className="card">
      <div className="card-head"><h2>How the plan is made</h2></div>
      <div className="method">
        <ol>
          <li><strong>Demand as a distribution.</strong> Each store × SKU gets this month's demand from the reconciled forecast as 19 quantiles, taken from the bootstrap behind the forecast's uncertainty bands.</li>
          <li><strong>Each case pack is valued.</strong> One more unit on the shelf earns its margin if it sells (probability P(demand &gt; stock)) and costs its holding and markdown risk if it doesn't. Each extra pack is worth less than the one before.</li>
          <li><strong>The budget goes to the best packs first.</strong> Every candidate pack in the store is ranked by expected profit per R$ and bought from the top until the budget runs out. For this kind of problem (separable and concave), this marginal allocation finds the optimum. The value of the last pack bought is the budget's shadow price: what one more real of budget would earn.</li>
          <li><strong>Business rules.</strong> Orders are whole case packs. Lines under R$ 40 at cost are dropped. SKUs being phased out next month aren't reordered: their successors already carry their demand history. Stock above 3 months of demand is flagged for transfer or markdown.</li>
          <li><strong>Inputs.</strong> Stock on hand and in transit come from the lake's start-of-month inventory snapshot. Each store's budget is a classic open-to-buy, set from last year rather than from this forecast: last year's cost of sales for the month, plus half a month of closing stock, minus the stock already held. Growing or understocked stores run into it, and the plan shows what that costs. The plan is produced by the same monthly job as the forecast.</li>
        </ol>
      </div>
    </section>
  );
}
