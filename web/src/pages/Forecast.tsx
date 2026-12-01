import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, type Network, type Series, type Summary, useJSON } from "../api";
import { FanChart, Legend } from "../components/FanChart";
import { type Col, Kpi, Load, Seg, SortTable } from "../components/ui";
import { compact, monthLabel, num, pct, signedPct } from "../format";
import { horizon, MODEL_LABEL } from "../metrics";

const WINDOWS = [
  { value: 24, label: "2 years" },
  { value: 0, label: "All history" },
];

export default function Forecast() {
  const summary = useJSON<Summary>(api.summary);
  const network = useJSON<Network>(api.network);

  return (
    <div className="page">
      <section className="hero">
        <span className="eyebrow">Demo · Demand forecast</span>
        <h1>Hierarchical demand forecast</h1>
        <p className="lede">
          Monthly unit forecasts for every level of a 48-store franchise network: the total, five regions, each store and
          each store × SKU. Every series gets its own model, picked by backtest. The forecasts are then reconciled so they
          add up, from SKUs to stores to regions.
        </p>
      </section>
      <Load r={summary} height={96}>{(s) => <Kpis s={s} network={network.data} />}</Load>
      <Load r={network} height={420}>{(n) => <NetworkView n={n} />}</Load>
      <Method />
    </div>
  );
}

function Kpis({ s, network }: { s: Summary; network?: Network }) {
  const total = network?.series.find((x) => x.level === "total");
  const h = total && horizon(total);
  const st = s.backtest.store;
  const sku = s.backtest.sku;
  return (
    <section className="grid grid-4">
      <Kpi
        label={`Network forecast, ${network ? `${monthLabel(network.horizon[0])} – ${monthLabel(network.horizon.at(-1)!)}` : "next 3 months"}`}
        value={h ? compact(h.next) : "–"}
        sub={h ? <>units · <span className={h.yoy! >= 0 ? "good" : "bad"}>{signedPct(h.yoy)}</span> vs last year</> : "units"}
      />
      <Kpi label="Store-level error (WAPE)" value={pct(st?.median_wape)} sub={<>median of 48 stores · baseline {pct(st?.median_baseline_wape)}</>} />
      <Kpi label="Store × SKU error (WAPE)" value={pct(sku?.median_wape)} sub={<>median series · baseline {pct(sku?.median_baseline_wape)}</>} />
      <Kpi
        label="Series forecast"
        value={num(s.n_series)}
        sub={<>trained {new Date(s.finished_at).toLocaleDateString("en-US", { day: "numeric", month: "short" })} in {Math.round(s.duration_s / 60)} min</>}
      />
    </section>
  );
}

function NetworkView({ n }: { n: Network }) {
  const navigate = useNavigate();
  const [focus, setFocus] = useState("total");
  const [months, setMonths] = useState(24);
  const [region, setRegion] = useState("");
  const [sort, setSort] = useState({ key: "next", desc: true });

  const regions = n.series.filter((s) => s.level === "region");
  const stores = n.series.filter((s) => s.level === "store" && (!region || s.region === region));
  const current = n.series.find((s) => s.id === focus) ?? n.series[0];

  const cols = useMemo<Col<Series>[]>(
    () => [
      { key: "name", label: "Store", value: (s) => s.name },
      { key: "region", label: "Region", hideSm: true, value: (s) => s.region ?? "" },
      { key: "next", label: "Next 3 months", num: true, value: (s) => horizon(s).next, render: (s) => num(horizon(s).next) },
      {
        key: "yoy", label: "vs last year", num: true, value: (s) => horizon(s).yoy,
        render: (s) => { const y = horizon(s).yoy; return <span className={y == null ? "" : y >= 0 ? "good" : "bad"}>{signedPct(y)}</span>; },
      },
      { key: "wape", label: "Backtest WAPE", num: true, value: (s) => s.backtest_wape, render: (s) => pct(s.backtest_wape) },
      { key: "base", label: "Baseline", num: true, hideSm: true, value: (s) => s.baseline_wape, render: (s) => <span className="faint">{pct(s.baseline_wape)}</span> },
      { key: "model", label: "Model", hideSm: true, value: (s) => MODEL_LABEL[s.model] ?? s.model },
    ],
    [],
  );

  return (
    <>
      <section className="card">
        <div className="card-head">
          <div>
            <h2>{current.level === "total" ? "Whole network" : `${current.name} region`}</h2>
            <p className="faint" style={{ fontSize: "0.85rem" }}>
              Monthly units · model: {MODEL_LABEL[current.model] ?? current.model} · backtest WAPE {pct(current.backtest_wape)} vs {pct(current.baseline_wape)} baseline
            </p>
          </div>
          <div className="controls">
            <select value={focus} onChange={(e) => setFocus(e.target.value)} aria-label="Series">
              <option value="total">Whole network</option>
              {regions.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
            </select>
            <Seg label="History window" value={months} options={WINDOWS} onChange={setMonths} />
          </div>
        </div>
        <FanChart series={current} months={months || undefined} height={320} />
        <Legend />
      </section>

      <section className="grid grid-3" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 170px), 1fr))" }}>
        {regions.map((r) => {
          const h = horizon(r);
          return (
            <button
              key={r.id}
              className="card demo-card"
              style={{ textAlign: "left", font: "inherit", color: "inherit", cursor: "pointer", borderColor: focus === r.id ? "var(--accent)" : undefined }}
              onClick={() => { setFocus(r.id); setRegion(r.name); }}
            >
              <div className="controls" style={{ justifyContent: "space-between" }}>
                <h3>{r.name}</h3>
                <span className={`num ${h.yoy == null ? "" : h.yoy >= 0 ? "good" : "bad"}`} style={{ fontSize: "0.8rem" }}>{signedPct(h.yoy)}</span>
              </div>
              <FanChart series={r} months={24} height={60} sparkline />
              <span className="faint num" style={{ fontSize: "0.8rem" }}>{compact(h.next)} units · WAPE {pct(r.backtest_wape)}</span>
            </button>
          );
        })}
      </section>

      <section className="card">
        <div className="card-head">
          <div>
            <h2>Stores</h2>
            <p className="faint" style={{ fontSize: "0.85rem" }}>Open a store to see the forecast for each of its SKUs.</p>
          </div>
          <select value={region} onChange={(e) => setRegion(e.target.value)} aria-label="Region filter">
            <option value="">All regions ({n.series.filter((s) => s.level === "store").length})</option>
            {regions.map((r) => <option key={r.id} value={r.name}>{r.name}</option>)}
          </select>
        </div>
        <SortTable rows={stores} cols={cols} sort={sort} onSort={setSort} rowKey={(s) => s.id} onRow={(s) => navigate(`/forecast/store/${s.store_id}`)} />
      </section>
    </>
  );
}

function Method() {
  return (
    <section className="card">
      <div className="card-head"><h2>How the forecast is made</h2></div>
      <div className="method">
        <ol>
          <li><strong>Product replacements are joined up.</strong> When a SKU is replaced, the old SKU's history carries over to the new one, scaled by the share of demand that transfers. New products start with a usable history instead of a blank.</li>
          <li><strong>Each series gets its own model.</strong> ETS, Theta, seasonal naive and Croston (for sparse, intermittent demand) are tried on rolling-origin backtests over the last months. The model with the lowest weighted error (WAPE) wins.</li>
          <li><strong>Forecasts are reconciled.</strong> Independent forecasts don't add up: stores won't sum to their region. MinT (WLS) reconciliation adjusts all 11,800 forecasts at once so every level is coherent, which usually makes each level more accurate too.</li>
          <li><strong>Intervals come from the backtest.</strong> P10–P90 bands bootstrap the real backtest errors across the hierarchy, so the uncertainty reflects how the models actually perform.</li>
          <li><strong>It runs as a batch job.</strong> On the 1st of each month a Fargate task reads the data lake, refits everything in about 5–9 minutes and publishes JSON that this page reads.</li>
        </ol>
        <p>
          <strong>Baseline:</strong> a seasonal naive forecast (same month last year), the usual starting point in retail planning. WAPE is total absolute error divided by total actual units.
        </p>
      </div>
    </section>
  );
}
