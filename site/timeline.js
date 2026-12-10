// Year timeline (card #11): upcoming deadlines laid out month by month, for
// planning which venue to aim a paper at.
//
// A deadline is placed in the month the venue states it in, on the venue's own
// clock: "31 Jan 23:59 AoE" is a January deadline, though in UTC it falls on
// 1 February. That is where a call for papers puts it, and where a reader
// planning from it expects to find it.

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DUE = /^(\d{4})-(\d{2})-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})$/;
const AOE = -12 * 60 * 60_000;
const MAX_MONTHS = 36;

/**
 * The month a deadline is stated in, as "YYYY-MM".
 *
 * @throws {RangeError} If `due` has no explicit UTC offset: such a time names
 *   no single instant, and reading it as the viewer's local time would be a
 *   silent guess.
 */
export function monthOf(due) {
  const m = DUE.exec(due);
  if (!m) throw new RangeError(`deadline time needs an explicit UTC offset: ${due}`);
  return `${m[1]}-${m[2]}`;
}

/**
 * The month it is now in Anywhere on Earth (AoE, UTC−12), as "YYYY-MM".
 *
 * A venue's stated clock is at most 12 hours behind UTC, so a deadline still
 * open at `now` is never stated on a date before today's AoE date. Starting
 * the timeline here therefore never leaves an open deadline out.
 */
export function firstMonth(now) {
  const d = new Date(now + AOE);
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
}

function span(start, n) {
  let [y, m] = start.split("-").map(Number);
  const out = [];
  for (let i = 0; i < n; i++) {
    out.push({ key: `${y}-${String(m).padStart(2, "0")}`, label: `${MONTHS[m - 1]} ${y}`, rows: [] });
    [y, m] = m === 12 ? [y + 1, 1] : [y, m + 1];
  }
  return out;
}

/**
 * Lay deadlines out over `n` months, starting with the current AoE month.
 *
 * @param {Array<{due: string}>} rows Upcoming deadlines, in the order to keep
 *   within a month (as `upcoming()` in countdown.js returns them).
 * @param {number} now The current instant, in milliseconds.
 * @param {number} [n=12] Months to show, a whole number from 1 to 36.
 * @returns {{months: Array<{key: string, label: string, rows: Array}>,
 *   later: number, total: number}} Every month in the window, empty ones
 *   included; `later` counts deadlines past the window, so none vanish
 *   unnoticed; `total` counts those placed.
 * @throws {RangeError} For a window that is not a whole number of months from
 *   1 to 36, a deadline time without an offset, or a deadline stated before
 *   the window (it has closed; the caller passed more than upcoming rows).
 */
export function timeline(rows, now, n = 12) {
  if (!Number.isInteger(n) || n < 1 || n > MAX_MONTHS) throw new RangeError(`months must be a whole number from 1 to ${MAX_MONTHS}: ${n}`);
  const months = span(firstMonth(now), n);
  const byKey = new Map(months.map((m) => [m.key, m]));
  const last = months[months.length - 1].key;
  let later = 0;
  let total = 0;
  for (const r of rows) {
    const key = monthOf(r.due);
    const month = byKey.get(key);
    if (month) {
      month.rows.push(r);
      total++;
    } else if (key > last) {
      later++;
    } else {
      throw new RangeError(`deadline ${r.due} is stated before ${months[0].label}, so it has closed; pass upcoming deadlines only`);
    }
  }
  return { months, later, total };
}
