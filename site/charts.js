// Small acceptance-rate charts (card #13), as SVG text built from numbers only.
//
// One series, so one hue and no legend. Bars and the line start from zero:
// a rate scale that does not start at zero would make a drop from 26% to 24%
// look like a collapse. Colours come from the page's CSS (`.chart-mark`), so
// light and dark mode are chosen there, not here. Each bar carries a <title>,
// which browsers show on hover; the venue page's editions table is the
// table view of the same numbers.

const pct = (r) => `${(100 * r).toFixed(1)}%`;
const n = (x) => x.toLocaleString("en-US");
const r2 = (x) => Math.round(x * 100) / 100;

/**
 * A sparkline of acceptance rate by year, for a card.
 *
 * @param {Array<{year: number, rate: number}>} series Oldest first.
 * @param {{width?: number, height?: number, pad?: number}} [size]
 * @returns {string} SVG markup, or "" for fewer than two years: one point is
 *   not a trend.
 */
export function sparkline(series, { width = 72, height = 18, pad = 2 } = {}) {
  if (series.length < 2) return "";
  const top = Math.max(...series.map((s) => s.rate)) || 1;
  const w = width - 2 * pad, h = height - 2 * pad;
  const pts = series.map((s, i) => [r2(pad + (i * w) / (series.length - 1)), r2(pad + h - (s.rate / top) * h)]);
  const [lx, ly] = pts.at(-1);
  const label = `Acceptance rate ${series[0].year}–${series.at(-1).year}: ${pct(series[0].rate)} to ${pct(series.at(-1).rate)}`;
  return (
    `<svg class="spark" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="${label}">` +
    `<polyline class="chart-line" fill="none" points="${pts.map((p) => p.join(",")).join(" ")}"/>` +
    `<circle class="chart-dot" cx="${lx}" cy="${ly}" r="2.5"/></svg>`
  );
}

/**
 * Acceptance rate by year as bars, for a venue page.
 *
 * @param {Array<{year: number, rate: number, accepted: number, submitted: number}>} series Oldest first.
 * @returns {string} SVG markup, or "" with no years.
 */
export function rateBars(series, { height = 170, bar = 34, gap = 14 } = {}) {
  if (!series.length) return "";
  const top = Math.max(...series.map((s) => s.rate)) || 1;
  const plot = height - 34; // room for the value above and the year below
  const width = series.length * (bar + gap) + gap;
  const parts = series.map((s, i) => {
    const x = gap + i * (bar + gap);
    const bh = Math.max(2, r2((s.rate / top) * plot));
    const y = r2(16 + plot - bh);
    return (
      `<g><title>${s.year}: ${pct(s.rate)} (${n(s.accepted)} of ${n(s.submitted)})</title>` +
      `<rect class="chart-mark" x="${x}" y="${y}" width="${bar}" height="${bh}" rx="4"/>` +
      `<text class="chart-value" x="${x + bar / 2}" y="${r2(y - 5)}">${(100 * s.rate).toFixed(1)}%</text>` +
      `<text class="chart-axis" x="${x + bar / 2}" y="${height - 4}">${s.year}</text></g>`
    );
  });
  const base = 16 + plot;
  return (
    `<svg class="bars" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="Acceptance rate by year">` +
    `<line class="chart-base" x1="0" x2="${width}" y1="${base}" y2="${base}"/>${parts.join("")}</svg>`
  );
}
