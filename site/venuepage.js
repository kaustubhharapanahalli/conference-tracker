// Venue history page (card #12): one row per edition, newest first, with its
// key dates, where it was held, and how many papers it accepted.
//
// Past editions and acceptance counts come from ccf-deadlines. Each count
// keeps the page it was first published on (`source_url`) and the file it was
// read from (`via_url`), and the page shows both.

const KEY_KINDS = ["abstract", "paper", "notification"];

/**
 * A venue's editions as rows for its history table, newest first.
 *
 * @param {object} venue A venue from venues.json.
 * @returns {Array<{year: number, url: string|null, location: string|null,
 *   source_url: string, dates: Array<{kind: string, due: string,
 *   timezone_label?: string, label?: string, estimated: boolean}>,
 *   acceptance: {submitted: number, accepted: number, rate: number,
 *   source_url: string, via_url: string}|null}>}
 *   `dates` holds the abstract, paper and notification deadlines, in the
 *   venue file's order.
 */
export function editionRows(venue) {
  return [...(venue.editions || [])]
    .sort((a, b) => b.year - a.year)
    .map((ed) => ({
      year: ed.year,
      url: ed.url || null,
      location: ed.location || null,
      source_url: ed.source_url,
      dates: (ed.deadlines || [])
        .filter((d) => KEY_KINDS.includes(d.kind))
        .map((d) => ({ kind: d.kind, due: d.due, timezone_label: d.timezone_label, label: d.label, estimated: !!d.estimated })),
      acceptance: ed.acceptance ? { ...ed.acceptance, rate: ed.acceptance.accepted / ed.acceptance.submitted } : null,
    }));
}

/** "25.8% (4,037 of 15,671)": a rate with the counts it comes from. */
export function rateText({ submitted, accepted }) {
  const n = (x) => x.toLocaleString("en-US");
  return `${((100 * accepted) / submitted).toFixed(1)}% (${n(accepted)} of ${n(submitted)})`;
}
