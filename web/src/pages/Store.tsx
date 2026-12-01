import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type Series, type StoreForecast, useJSON } from "../api";
import { FanChart, Legend } from "../components/FanChart";
import { type Col, Kpi, Load, Seg, SortTable } from "../components/ui";
import { compact, num, pct, signedPct } from "../format";
import { horizon, MODEL_LABEL } from "../metrics";

export default function Store() {
  const { id = "" } = useParams();
  const r = useJSON<StoreForecast>(api.store(id));
  return (
    <div className="page">
      <nav className="crumbs"><Link to="/forecast">Demand forecast</Link><span>/</span><span>{r.data?.series[0]?.name ?? id}</span></nav>
      {r.error?.startsWith("404") ? (
        <p className="muted">No store {id}. <Link to="/forecast">Back to all stores</Link></p>
      ) : (
        <Load r={r} height={480}>{(d) => <StoreView d={d} />}</Load>
      )}
    </div>
  );
}

function StoreView({ d }: { d: StoreForecast }) {
  const store = d.series.find((s) => s.level === "store")!;
  const skus = d.series.filter((s) => s.level === "sku");
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("");
  const [months, setMonths] = useState(24);
  const [sort, setSort] = useState({ key: "next", desc: true });
  const [picked, setPicked] = useState<string | null>(null);

  const cats = [...new Set(skus.map((s) => s.category!))].sort();
  const shown = skus.filter(
    (s) => (!cat || s.category === cat) && (!q || `${s.name} ${s.sku_id}`.toLowerCase().includes(q.toLowerCase())),
  );
  const sku = skus.find((s) => s.id === picked) ?? [...skus].sort((a, b) => horizon(b).next - horizon(a).next)[0];
  const h = horizon(store);
  const replaced = new Map(d.replaced_skus.map((t) => [t.to_sku, t]));

  const cols = useMemo<Col<Series>[]>(
    () => [
      {
        key: "name", label: "SKU", value: (s) => s.name,
        render: (s) => <>{s.name} <span className="faint mono">{s.sku_id}</span>{replaced.has(s.sku_id!) && <span className="pill" title={`Replaces ${replaced.get(s.sku_id!)!.from_sku}`} style={{ marginLeft: 6 }}>replacement</span>}</>,
      },
      { key: "category", label: "Category", hideSm: true, value: (s) => s.category ?? "" },
      { key: "next", label: "Next 3 months", num: true, value: (s) => horizon(s).next, render: (s) => num(horizon(s).next) },
      {
        key: "yoy", label: "vs last year", num: true, value: (s) => horizon(s).yoy,
        render: (s) => { const y = horizon(s).yoy; return <span className={y == null ? "faint" : y >= 0 ? "good" : "bad"}>{signedPct(y)}</span>; },
      },
      { key: "wape", label: "WAPE", num: true, value: (s) => s.backtest_wape, render: (s) => pct(s.backtest_wape, 0) },
      { key: "model", label: "Model", hideSm: true, value: (s) => MODEL_LABEL[s.model] ?? s.model },
    ],
    [replaced],
  );

  return (
    <>
      <section className="hero" style={{ paddingTop: 0 }}>
        <span className="eyebrow">{store.region} region · {store.store_id}</span>
        <h1>{store.name}</h1>
      </section>
      <section className="grid grid-4">
        <Kpi label="Forecast, next 3 months" value={compact(h.next)} sub={<>units · <span className={(h.yoy ?? 0) >= 0 ? "good" : "bad"}>{signedPct(h.yoy)}</span> vs last year</>} />
        <Kpi label="Store backtest WAPE" value={pct(store.backtest_wape)} sub={<>baseline {pct(store.baseline_wape)}</>} />
        <Kpi label="Active SKUs" value={skus.length} sub={`${cats.length} categories`} />
        <Kpi label="Replacement SKUs" value={skus.filter((s) => replaced.has(s.sku_id!)).length} sub="history carried over from the old SKU" />
      </section>

      <section className="grid grid-2">
        <div className="card">
          <div className="card-head">
            <div><h2>Store total</h2><p className="faint" style={{ fontSize: "0.85rem" }}>{MODEL_LABEL[store.model]} · reconciled with its SKUs</p></div>
            <Seg label="History window" value={months} options={[{ value: 24, label: "2y" }, { value: 0, label: "All" }]} onChange={setMonths} />
          </div>
          <FanChart series={store} months={months || undefined} height={260} />
        </div>
        <div className="card">
          <div className="card-head">
            <div><h2>{sku.name}</h2><p className="faint" style={{ fontSize: "0.85rem" }}>{sku.category} · {MODEL_LABEL[sku.model]} · WAPE {pct(sku.backtest_wape, 0)}</p></div>
          </div>
          <FanChart series={sku} months={months || undefined} height={260} />
        </div>
      </section>
      <Legend />

      <section className="card">
        <div className="card-head">
          <div><h2>SKUs</h2><p className="faint" style={{ fontSize: "0.85rem" }}>Select a row to chart it.</p></div>
          <div className="controls">
            <input type="search" placeholder="Search SKUs" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search SKUs" />
            <select value={cat} onChange={(e) => setCat(e.target.value)} aria-label="Category">
              <option value="">All categories</option>
              {cats.map((c) => <option key={c}>{c}</option>)}
            </select>
          </div>
        </div>
        <SortTable rows={shown} cols={cols} sort={sort} onSort={setSort} rowKey={(s) => s.id} selected={sku.id}
          onRow={(s) => { setPicked(s.id); window.scrollTo({ top: 0, behavior: "smooth" }); }} />
      </section>
    </>
  );
}
