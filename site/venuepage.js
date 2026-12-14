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

/** The submission facts the venue page lists (card #24), as [key, label]. */
export const SUBMIT_FACTS = [
  ["page_limit", "Page limit"],
  ["double_blind", "Double-blind review"],
  ["rebuttal", "Rebuttal"],
  ["preprints_allowed", "Preprints allowed"],
  ["open_access", "Open access"],
];

/**
 * The edition whose facts the site shows: the one whose deadline is next (on
 * or after `today`), if it has facts, else the latest edition with facts. The
 * same choice as `published_submission` in src/conftrack/facts.py, which
 * builds the venue-level `submission` the filters use.
 */
function factEdition(venue, today) {
  const eds = venue.editions || [];
  const upcoming = eds
    .map((e) => ({ e, due: (e.deadlines || []).map((d) => d.due.slice(0, 10)).filter((d) => d >= today).sort()[0] }))
    .filter((x) => x.due)
    .sort((a, b) => (a.due < b.due ? -1 : a.due > b.due ? 1 : a.e.year - b.e.year));
  const next = upcoming.length ? upcoming[0].e : null;
  if (next && next.submission) return next;
  const withFacts = eds.filter((e) => e.submission);
  return withFacts.length ? withFacts.reduce((a, b) => (b.year > a.year ? b : a)) : null;
}

/**
 * Rows for the venue page's "Submitting" block: one per fact in
 * `SUBMIT_FACTS`, each with its value, its words and the page it was read
 * from. A fact not on record is "Unknown" with `value: null`; a fact recorded
 * as false is "No". Unknown is never shown as no.
 *
 * @param {object} venue A venue from venues.json.
 * @param {string} today YYYY-MM-DD (the data's build date).
 * @returns {{key: string, label: string, value: boolean|number|null, text: string,
 *   source_url: string|null, verified: string|null, basis: string|null, year: number|null}[]}
 */
export function submissionFacts(venue, today) {
  const ed = factEdition(venue, today);
  const sub = (ed && ed.submission) || {};
  return SUBMIT_FACTS.map(([key, label]) => {
    const f = sub[key];
    const known = f && f.value !== null && f.value !== undefined;
    let text = "Unknown";
    if (known && key === "page_limit") {
      const refs = sub.references_excluded && sub.references_excluded.value === true ? ", references excluded" : "";
      text = `${f.value} pages${refs}`;
    } else if (known) text = f.value === true ? "Yes" : "No";
    return {
      key,
      label,
      value: known ? f.value : null,
      text,
      source_url: known ? f.source_url || null : null,
      verified: known ? f.verified || null : null,
      basis: known ? f.basis || null : null,
      year: known ? ed.year : null,
    };
  });
}
