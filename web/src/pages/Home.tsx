import { Link } from "react-router-dom";
import { api, purchaseApi, type Health, type Network, useJSON } from "../api";
import type { NetworkPlan } from "../purchase";
import { FanChart } from "../components/FanChart";
import { monthLabel } from "../format";

const SOON = [
  {
    title: "Coupon and resale anomalies",
    text: "Hourly e-commerce orders screened for coupon abuse and resellers: unusual baskets, shared addresses and bursts of discounted orders.",
  },
];

export default function Home() {
  const health = useJSON<Health>(api.health);
  const network = useJSON<Network>(api.network);
  const total = network.data?.series.find((s) => s.level === "total");

  return (
    <div className="page">
      <section className="hero">
        <span className="eyebrow">Data science demos</span>
        <h1>Retail forecasting and analytics on a living, simulated network</h1>
        <p className="lede">
          Each demo runs on synthetic data from a simulated Brazilian franchise network with 48 stores and about 280
          SKUs. New sales land every night, and models retrain on a schedule in background jobs, never in your request.
        </p>
        <div className="controls">
          {health.data?.through && <span className="pill live">Data through {new Date(health.data.through + "T12:00:00Z").toLocaleDateString("en-US", { day: "numeric", month: "short", year: "numeric" })}</span>}
          {network.data && <span className="pill">Forecast run: {monthLabel(network.data.month, true)}</span>}
        </div>
      </section>

      <section className="grid grid-3">
        <Link to="/forecast" className="card demo-card">
          <div className="thumb">{total ? <FanChart series={total} months={24} height={120} sparkline /> : <div className="skeleton" style={{ minHeight: 120 }} />}</div>
          <div className="controls"><h2>Hierarchical demand forecast</h2><span className="pill live">Live</span></div>
          <p className="muted">
            About 11,800 forecasts from the whole network down to each store and SKU. They add up across levels and come
            with uncertainty bands and backtested accuracy.
          </p>
          <span>Open the demo →</span>
        </Link>
        <Link to="/recommendations" className="card demo-card">
          <div className="thumb"><PlanThumb /></div>
          <div className="controls"><h2>Purchase recommendations</h2><span className="pill live">Live</span></div>
          <p className="muted">
            Monthly order plans per store and SKU. They weigh forecast demand and its uncertainty against margins, stock
            on hand, case packs and each store's budget, and you can try other budgets yourself.
          </p>
          <span>Open the demo →</span>
        </Link>
        {SOON.map((d) => (
          <div key={d.title} className="card demo-card soon">
            <div className="thumb skeleton" style={{ minHeight: 120, animation: "none" }} />
            <div className="controls"><h2>{d.title}</h2><span className="pill">Coming soon</span></div>
            <p className="muted">{d.text}</p>
          </div>
        ))}
      </section>

      <section className="card">
        <div className="card-head"><h2>How it works</h2><span className="faint" style={{ fontSize: "0.85rem" }}>Open source, on AWS</span></div>
        <div className="pipeline">
          <div className="step"><strong>1. Simulator</strong>A deterministic world: stores, SKUs, Brazilian seasonality, promotions, stockouts and product replacements. <code>sim/</code></div>
          <div className="step"><strong>2. Daily data lake</strong>A nightly job writes each new day as Parquet on S3, from sales to inventory. <code>sales_daily/date=…</code></div>
          <div className="step"><strong>3. Model jobs</strong>Scheduled Fargate tasks read the lake, fit and backtest models, then write the results. <code>ml/jobs/</code></div>
          <div className="step"><strong>4. Read APIs</strong>DuckDB serves the raw data and a small API serves model results, both cached at the edge. <code>/sim · /ml</code></div>
        </div>
      </section>
    </div>
  );
}

/** Budget vs order value for each store, as a small bar strip. */
function PlanThumb() {
  const r = useJSON<NetworkPlan>(purchaseApi.network);
  if (!r.data) return <div className="skeleton" style={{ minHeight: 120 }} />;
  const stores = [...r.data.stores].sort((a, b) => b.budget - a.budget);
  const max = stores[0].budget;
  return (
    <svg viewBox={`0 0 ${stores.length * 6} 100`} preserveAspectRatio="none" width="100%" height="120" aria-hidden>
      {stores.map((s, i) => (
        <g key={s.store_id}>
          <rect x={i * 6} y={100 - (s.budget / max) * 96} width={4} height={(s.budget / max) * 96} fill="var(--border)" />
          <rect x={i * 6} y={100 - (s.order_value / max) * 96} width={4} height={(s.order_value / max) * 96} fill="var(--accent)" opacity={0.85} />
        </g>
      ))}
    </svg>
  );
}
