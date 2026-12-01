const nf = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const cf = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });

export const num = (v: number) => nf.format(v);
export const compact = (v: number) => (Math.abs(v) >= 10_000 ? cf.format(v) : nf.format(v));
export const pct = (v: number | null | undefined, digits = 1) =>
  v == null ? "–" : `${(v * 100).toFixed(digits)}%`;
export const signedPct = (v: number | null | undefined) =>
  v == null || !isFinite(v) ? "–" : `${v >= 0 ? "+" : "−"}${Math.abs(v * 100).toFixed(1)}%`;

export function monthLabel(m: string, long = false) {
  const [y, mo] = m.split("-").map(Number);
  return new Date(Date.UTC(y, mo - 1, 1)).toLocaleDateString("en-US", {
    month: long ? "long" : "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

export const parseMonth = (m: string) => new Date(`${m}-01T00:00:00Z`);

const brl = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const brlC = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
export const money = (v: number) => `R$ ${brl.format(v)}`;
export const moneyCompact = (v: number) => (Math.abs(v) >= 10_000 ? `R$ ${brlC.format(v)}` : money(v));
