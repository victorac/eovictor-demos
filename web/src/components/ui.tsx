import type { ReactNode } from "react";
import type { Remote } from "../api";

export function Kpi({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="card kpi">
      <div className="label">{label}</div>
      <div className="value">{value}</div>
      {sub && <div className="sub">{sub}</div>}
    </div>
  );
}

export function Seg<T extends string | number>({ value, options, onChange, label }: {
  value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string;
}) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} aria-pressed={o.value === value} onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  );
}

/** Render remote data, with a skeleton while loading and a message on error. */
export function Load<T>({ r, height = 240, children }: { r: Remote<T>; height?: number; children: (d: T) => ReactNode }) {
  if (r.data) return <>{children(r.data)}</>;
  if (r.error) return <p className="error">Couldn't load this data ({r.error}). Try again in a moment.</p>;
  return <div className="skeleton" style={{ minHeight: height }} />;
}

export type Col<T> = { key: string; label: string; num?: boolean; hideSm?: boolean; value: (r: T) => number | string | null; render?: (r: T) => ReactNode };

export function SortTable<T>({ rows, cols, sort, onSort, onRow, selected, rowKey }: {
  rows: T[]; cols: Col<T>[]; sort: { key: string; desc: boolean }; onSort: (s: { key: string; desc: boolean }) => void;
  onRow?: (r: T) => void; selected?: string; rowKey: (r: T) => string;
}) {
  const col = cols.find((c) => c.key === sort.key) ?? cols[0];
  const sorted = [...rows].sort((a, b) => {
    const x = col.value(a), y = col.value(b);
    if (x == null) return 1;
    if (y == null) return -1;
    const d = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
    return sort.desc ? -d : d;
  });
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {cols.map((c) => (
              <th
                key={c.key}
                className={`sortable ${c.num ? "num" : ""} ${c.hideSm ? "hide-sm" : ""}`}
                aria-sort={c.key === sort.key ? (sort.desc ? "descending" : "ascending") : "none"}
                onClick={() => onSort({ key: c.key, desc: c.key === sort.key ? !sort.desc : !!c.num })}
              >
                {c.label}{c.key === sort.key ? (sort.desc ? " ↓" : " ↑") : ""}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r) => (
            <tr key={rowKey(r)} className={selected === rowKey(r) ? "selected" : ""} onClick={() => onRow?.(r)}>
              {cols.map((c) => (
                <td key={c.key} className={`${c.num ? "num" : ""} ${c.hideSm ? "hide-sm" : ""}`}>{c.render ? c.render(r) : c.value(r) ?? "–"}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
