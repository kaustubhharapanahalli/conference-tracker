// Figures a researcher reads off a venue (cards #13, #14, #15): its acceptance
// rate over the years, how long it takes to review, the month its paper
// deadline usually falls in, whether software can be the contribution, its
// next edition, a journal's open special issues, and the explorer's sorts.
//
// Every figure is computed from dates and counts already in the venue file,
// each of which carries its own source. Nothing here blends signals into one
// score: card #13 asks for signals side by side, not a ranking of our own.

import { coreRank, compareVenues, nextDeadline } from "./filters.js";
import { monthOf } from "./timeline.js";

const DAY = 86_400_000;
const ms = (due) => new Date(due).getTime();

/**
 * Acceptance counts by year, oldest first.
 *
 * @param {object} venue A venue from venues.json.
 * @returns {Array<{year: number, rate: number, submitted: number,
 *   accepted: number, source_url: string, via_url: string}>}
 */
export function acceptanceSeries(venue) {
  return (venue.editions || [])
    .filter((ed) => ed.acceptance)
    .map((ed) => ({ year: ed.year, rate: ed.acceptance.accepted / ed.acceptance.submitted, ...ed.acceptance }))
    .sort((a, b) => a.year - b.year);
}

/** The newest year's acceptance counts, or null when none is recorded. */
export function latestAcceptance(venue) {
  return acceptanceSeries(venue).at(-1) || null;
}

const median = (xs) => {
  const s = [...xs].sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};

/**
 * Typical review time: days from an edition's last paper deadline to its
 * first notification after it, the median over editions, rounded to a day.
 *
 * Estimated dates are left out: a projected gap says nothing about how long
 * the venue really took. An edition whose notification falls before its
 * paper deadline gives no gap.
 *
 * @returns {{median: number, n: number}|null} `n` is how many editions the
 *   median is taken over.
 */
export function reviewDays(venue) {
  const gaps = [];
  for (const ed of venue.editions || []) {
    const real = (ed.deadlines || []).filter((d) => !d.estimated);
    const papers = real.filter((d) => d.kind === "paper").map((d) => ms(d.due));
    if (!papers.length) continue;
    const last = Math.max(...papers);
    const notes = real.filter((d) => d.kind === "notification").map((d) => ms(d.due)).filter((t) => t > last);
    if (notes.length) gaps.push((Math.min(...notes) - last) / DAY);
  }
  return gaps.length ? { median: Math.round(median(gaps)), n: gaps.length } : null;
}

/**
 * The month (1–12) an edition's first paper deadline most often falls in, as
 * the venue states it, over editions whose date is not estimated. A tie goes
 * to the month earlier in the year.
 *
 * @returns {{month: number, count: number, of: number}|null}
 */
export function usualMonth(venue) {
  const months = [];
  for (const ed of venue.editions || []) {
    const papers = (ed.deadlines || []).filter((d) => d.kind === "paper" && !d.estimated);
    if (!papers.length) continue;
    const first = papers.reduce((a, b) => (ms(b.due) < ms(a.due) ? b : a));
    months.push(Number(monthOf(first.due).slice(5)));
  }
  if (!months.length) return null;
  const count = new Map();
  for (const m of months) count.set(m, (count.get(m) || 0) + 1);
  const [month, n] = [...count].sort((a, b) => b[1] - a[1] || a[0] - b[0])[0];
  return { month, count: n, of: months.length };
}

/** Whether one of the venue's tracks takes software, a tool or a dataset as the contribution. */
export function acceptsSoftware(venue) {
  return (venue.tracks || []).some((t) => t.accepts_software);
}

/**
 * The edition to plan for: the one with a deadline still ahead of `now`,
 * else the next one to start, else null.
 */
export function nextEdition(venue, now) {
  const eds = [...(venue.editions || [])].sort((a, b) => a.year - b.year);
  const open = eds.find((ed) => (ed.deadlines || []).some((d) => ms(d.due) > now));
  if (open) return open;
  return eds.find((ed) => ed.start && Date.parse(`${ed.start}T23:59:59-12:00`) > now) || null;
}

/**
 * Journals' special issues still open at `now`, soonest first, shaped like
 * the rows `upcoming()` in countdown.js returns so the same tables show them.
 */
export function specialIssues(venues, now) {
  const rows = [];
  for (const venue of venues) {
    for (const si of venue.special_issues || []) {
      const t = ms(si.due);
      if (t > now) rows.push({ venue, kind: "special-issue", label: si.title, due: si.due, timezone_label: si.timezone_label, ms: t, url: si.url, source_url: si.source_url, estimated: false });
    }
  }
  return rows.sort((a, b) => a.ms - b.ms || a.venue.id.localeCompare(b.venue.id));
}

/** The explorer's sort orders. */
export const SORTS = [
  { id: "rank", label: "CORE rank" },
  { id: "deadline", label: "Next deadline" },
  { id: "acceptance", label: "Acceptance rate (lowest first)" },
  { id: "name", label: "Name" },
];

const byName = (a, b) => (a.acronym || a.name || a.id).localeCompare(b.acronym || b.name || b.id) || a.id.localeCompare(b.id);
const last = (x) => (x === null ? Infinity : x);
const cmp = (x, y) => (x === y ? 0 : x < y ? -1 : 1);

/**
 * A sorted copy of `venues`. Venues lacking the figure sorted on come last,
 * in name order.
 *
 * @param {object[]} venues
 * @param {"rank"|"deadline"|"acceptance"|"name"} key
 * @param {number} now For "deadline".
 * @throws {RangeError} On an unknown key: an ignored sort would look like a
 *   working one.
 */
export function sortVenues(venues, key, now) {
  const by = {
    rank: compareVenues,
    name: byName,
    acceptance: (a, b) => cmp(last(latestAcceptance(a)?.rate ?? null), last(latestAcceptance(b)?.rate ?? null)) || byName(a, b),
    deadline: (a, b) => {
      const ta = nextDeadline(a, now), tb = nextDeadline(b, now);
      return cmp(last(ta ? ms(ta.due) : null), last(tb ? ms(tb.due) : null)) || byName(a, b);
    },
  }[key];
  if (!by) throw new RangeError(`unknown sort: ${key}`);
  return [...venues].sort(by);
}

export { coreRank };
