import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { purchaseApi, useJSON } from "../api";
import { DemandCurve } from "../components/DemandCurve";
import { type Col, Kpi, Load, Seg, SortTable } from "../components/ui";
import { money, moneyCompact, num, pct } from "../format";
import { type Line, plan, type StorePlan } from "../purchase";

export default function PurchaseStore() {
  const { id = "" } = useParams();
  const r = useJSON<StorePlan>(purchaseApi.store(id));
  return (
    <div className="page">
      <nav className="crumbs"><Link to="/recommendations">Purchase plan</Link><span>/</span><span>{r.data?.name ?? id}</span></nav>
      {r.error?.startsWith("404") ? (
        <p className="muted">No store {id}. <Link to="/recommendations">Back to all stores</Link></p>
      ) : (
        <Load r={r} height={480}>{(d) => <StoreView d={d} />}</Load>
      )}
    </div>
  );
}

type Show = "orders" | "flags" | "all";

function Flags({ l }: { l: Line }) {
  return (
    <span className="controls" style={{ gap: 4, flexWrap: "nowrap" }}>
      {l.trimmed && <span className="pill bad-pill" title="The budget cut this line below its unconstrained optimum">budget cut</span>}
      {l.phase_out && <span className="pill" title="Discontinued next month: sell down, don't reorder">phase-out</span>}
      {l.replaces && <span className="pill" title={`Replaces ${l.replaces}; forecast uses its history`}>replacement</span>}
      {l.overstock && <span className="pill warn-pill" title={`${num(l.excess_units)} units above 3 months of demand`}>overstock</span>}
      {l.below_min && <span className="pill" title="Below the R$ 40 minimum line value">below min</span>}
    </span>
  );
}

function StoreView({ d }: { d: StorePlan }) {
  const base = d.params.budget;
  const [budgetPct, setBudgetPct] = useState(100);
  const [holding, setHolding] = useState(1);
  const [show, setShow] = useState<Show>("orders");
  const [cat, setCat] = useState("");
  const [sort, setSort] = useState({ key: "value", desc: true });
  const [picked, setPicked] = useState<string | null>(null);

  const edited = budgetPct !== 100 || holding !== 1;
  const p = useMemo(
    () => (edited ? plan(d, { budget: (base * budgetPct) / 100, holdingFactor: holding, minLineValue: d.params.min_line_value }) : { lines: d.lines, summary: d.summary }),
    [d, base, budgetPct, holding, edited],
  );
  const s = p.summary;
  const cats = [...new Set(d.lines.map((l) => l.category))].sort();
  const rows = p.lines.filter(
    (l) => (!cat || l.category === cat) &&
      (show === "all" || (show === "orders" ? l.order_units > 0 : l.trimmed || l.phase_out || l.overstock || !!l.replaces || l.below_min)),
  );
  const line = p.lines.find((l) => l.sku_id === picked) ?? [...p.lines].sort((a, b) => b.order_value - a.order_value)[0];
  const cut = s.unconstrained_value - s.order_value;

  const cols = useMemo<Col<Line>[]>(
    () => [
      { key: "name", label: "SKU", value: (l) => l.name, render: (l) => <>{l.name} <span className="faint mono">{l.sku_id}</span></> },
      { key: "stock", label: "Stock", num: true, value: (l) => l.position, render: (l) => <span title={`${l.on_hand} on hand + ${l.in_transit} in transit`}>{num(l.position)}</span> },
      { key: "fc", label: "Forecast", num: true, value: (l) => l.forecast, render: (l) => num(l.forecast) },
      { key: "units", label: "Order", num: true, value: (l) => l.order_units, render: (l) => l.order_units ? <>{num(l.order_units)} <span className="faint">({l.order_units / l.pack}×{l.pack})</span></> : <span className="faint">–</span> },
      { key: "value", label: "Value", num: true, value: (l) => l.order_value, render: (l) => (l.order_value ? money(l.order_value) : <span className="faint">–</span>) },
      { key: "service", label: "In stock", num: true, hideSm: true, value: (l) => l.service, render: (l) => pct(l.service, 0) },
      { key: "cover", label: "Cover", num: true, hideSm: true, value: (l) => l.cover_months, render: (l) => (l.cover_months == null ? "–" : `${l.cover_months.toFixed(1)} mo`) },
      { key: "flags", label: "", value: (l) => Number(l.trimmed) + Number(l.overstock), render: (l) => <Flags l={l} /> },
    ],
    [],
  );

  return (
    <>
      <section className="hero" style={{ paddingTop: 0 }}>
        <span className="eyebrow">{d.region} region · {d.store_id}</span>
        <h1>{d.name}</h1>
      </section>

      <section className="card whatif">
        <div className="card-head">
          <div><h2>What if…</h2><p className="faint" style={{ fontSize: "0.85rem" }}>The plan is re-optimised in your browser as you move the sliders.</p></div>
          {edited && <button className="link-btn" onClick={() => { setBudgetPct(100); setHolding(1); }}>Reset to the published plan</button>}
        </div>
        <div className="grid grid-2">
          <label className="slider">
            <span>Budget <strong className="num">{money((base * budgetPct) / 100)}</strong> <span className="faint">({budgetPct}% of {moneyCompact(base)})</span></span>
            <input type="range" min={40} max={200} step={5} value={budgetPct} onChange={(e) => setBudgetPct(+e.target.value)} />
          </label>
          <label className="slider">
            <span>Cost of excess stock <strong className="num">{holding.toFixed(1)}×</strong> <span className="faint">(holding, shrink, markdown)</span></span>
            <input type="range" min={0.25} max={4} step={0.25} value={holding} onChange={(e) => setHolding(+e.target.value)} />
          </label>
        </div>
      </section>

      <section className="grid grid-4">
        <Kpi label="Order value" value={money(s.order_value)} sub={<>{pct(s.order_value / s.budget, 0)} of budget · {s.lines} lines</>} />
        <Kpi label="Expected fill rate" value={pct(s.expected_fill_rate)} sub={<>{pct(s.unconstrained_fill_rate)} with no budget limit</>} />
        <Kpi
          label="Cut by budget"
          value={cut > 1 ? money(cut) : "Nothing"}
          sub={s.shadow_price >= 0.005 ? <>each extra R$ 1 would earn R$ {s.shadow_price.toFixed(2)}</> : cut > 1 ? "only small lines left out" : "the budget isn't binding"}
        />
        <Kpi label="Expected gross margin" value={moneyCompact(s.expected_margin)} sub={s.overstock_value > 0 ? <>{moneyCompact(s.overstock_value)} overstock to move</> : "on expected sales this month"} />
      </section>

      {line && (
        <section className="card">
          <div className="card-head">
            <div>
              <h2>{line.name}</h2>
              <p className="faint" style={{ fontSize: "0.85rem" }}>
                {line.category} · price {money(line.price)} · cost {money(line.cost)} · pack of {line.pack} · forecast {num(line.forecast)} units
              </p>
            </div>
            <Flags l={line} />
          </div>
          <DemandCurve line={line} levels={d.q_levels} />
          <p className="faint" style={{ fontSize: "0.82rem", marginTop: 8 }}>
            {line.order_units > 0
              ? <>Ordering {num(line.order_units)} units brings stock to {num(line.position + line.order_units)}, with a {pct(line.service, 0)} chance of not running out this month.</>
              : line.phase_out ? <>Being phased out: no reorder, sell down the remaining {num(line.position)} units.</>
              : <>Current stock of {num(line.position)} already covers demand at this cost of excess stock: no order.</>}
          </p>
        </section>
      )}

      <section className="card">
        <div className="card-head">
          <div><h2>Order lines</h2><p className="faint" style={{ fontSize: "0.85rem" }}>Select a line to see its demand curve.</p></div>
          <div className="controls">
            <Seg<Show> label="Lines shown" value={show} onChange={setShow} options={[{ value: "orders", label: "Orders" }, { value: "flags", label: "Flagged" }, { value: "all", label: "All SKUs" }]} />
            <select value={cat} onChange={(e) => setCat(e.target.value)} aria-label="Category">
              <option value="">All categories</option>
              {cats.map((c) => <option key={c}>{c}</option>)}
            </select>
          </div>
        </div>
        <SortTable rows={rows} cols={cols} sort={sort} onSort={setSort} rowKey={(l) => l.sku_id} selected={line?.sku_id}
          onRow={(l) => { setPicked(l.sku_id); window.scrollTo({ top: 0, behavior: "smooth" }); }} />
        {!rows.length && <p className="faint" style={{ padding: "12px 0" }}>No lines match.</p>}
      </section>
    </>
  );
}
