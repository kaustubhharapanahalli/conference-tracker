// Resubmit next (card #12): after a rejection, the venues in the same subfield
// whose submission deadlines fall soon after the notification date.
//
// "Same subfield" is the rejecting venue's own category nodes, their sibling
// nodes (the other children of the same parent), and every node under those.
// A top-level area is not widened to its siblings: those are other areas.

import { upcoming } from "./countdown.js";

const SUBMISSION = new Set(["abstract", "paper"]);

/**
 * The notification date to plan from: the latest already out at `now`,
 * else the next one to come.
 *
 * @param {object} venue A venue from venues.json.
 * @param {number} now The current instant, in milliseconds.
 * @returns {{due: string, ms: number, year: number, estimated: boolean}|null}
 *   Null when no edition states a notification date.
 */
export function notificationOf(venue, now) {
  const all = [];
  for (const ed of venue.editions || []) {
    for (const d of ed.deadlines || []) {
      if (d.kind === "notification") all.push({ due: d.due, ms: new Date(d.due).getTime(), year: ed.year, estimated: !!d.estimated });
    }
  }
  const past = all.filter((n) => n.ms <= now).sort((a, b) => b.ms - a.ms);
  const next = all.filter((n) => n.ms > now).sort((a, b) => a.ms - b.ms);
  return past[0] || next[0] || null;
}

/**
 * The nodes a resubmission may aim at, as a Set of node ids.
 *
 * @param {{byId: Map}} tree From `buildTree`.
 * @param {string[]} nodes The rejecting venue's category nodes. Ids missing
 *   from the tree are dropped: matching them loosely would list venues from
 *   an unrelated area.
 */
export function nearbyNodes(tree, nodes) {
  const out = new Set();
  const under = (id) => {
    out.add(id);
    for (const n of tree.nodes) if (n.parent === id && !out.has(n.id)) under(n.id);
  };
  for (const id of nodes) {
    const node = tree.byId.get(id);
    if (!node) continue;
    under(id);
    if (node.parent) for (const n of tree.nodes) if (n.parent === node.parent) under(n.id);
  }
  return out;
}

/**
 * `ms` moved on by `n` calendar months, kept on the same time of day; a day
 * past the end of the target month becomes its last day (30 Nov + 3 = 28 Feb).
 *
 * @throws {RangeError} Unless `n` is a whole number from 1 to 12.
 */
export function addMonths(ms, n) {
  if (!Number.isInteger(n) || n < 1 || n > 12) throw new RangeError(`window must be 1 to 12 whole months, not ${n}`);
  const d = new Date(ms);
  const day = d.getUTCDate();
  d.setUTCDate(1);
  d.setUTCMonth(d.getUTCMonth() + n);
  const last = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate();
  d.setUTCDate(Math.min(day, last));
  return d.getTime();
}

/**
 * Venues to resubmit to: each venue in `nodes` with an abstract or paper
 * deadline after the notification, and before `months` months after it,
 * listed once at its first such deadline, soonest first.
 *
 * @param {object[]} venues Venues from venues.json.
 * @param {object} opts
 * @param {number} opts.from The notification instant, in milliseconds.
 * @param {number} opts.now The current instant: deadlines already passed are
 *   never listed, even inside the window.
 * @param {Set<string>} opts.nodes Category nodes to match (`nearbyNodes`).
 * @param {number} [opts.months=3] Window length, 1 to 12 months.
 * @param {string} [opts.exclude] A venue id to leave out: the one that rejected.
 * @param {boolean} [opts.estimated=true] Keep dates estimated from the previous edition.
 * @returns {Array} Rows as `upcoming()` in countdown.js returns them.
 */
export function resubmitNext(venues, { from, now, nodes, months = 3, exclude = null, estimated = true }) {
  const end = addMonths(from, months);
  const near = venues.filter((v) => v.id !== exclude && (v.categories || []).some((c) => nodes.has(c.node)));
  const seen = new Set();
  const rows = [];
  for (const r of upcoming(near, Math.max(from, now), { kinds: SUBMISSION, estimated })) {
    if (r.ms >= end || seen.has(r.venue.id)) continue;
    seen.add(r.venue.id);
    rows.push(r);
  }
  return rows;
}
