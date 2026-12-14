// "Describe your paper" (card #26): typed words become filters by plain rules,
// with no model behind them. What was understood comes back as phrases; when
// nothing matched, the caller says so.
//
// Pure functions, tested with Node's test runner: node --test tests/js/*.test.mjs

import { emptyFilters, filterParts } from "./facets.js";

/**
 * Words for each topic, keyed by topic id. A topic in the data whose id is
 * not listed here is matched on its own name instead.
 */
export const THEME_WORDS = [
  ["av", /autonom|self.driving|driving|vehicle|traffic|transport|mobility/],
  ["robots", /robot|embodied|manipulat/],
  ["llm", /language model|\bllms?\b|\bnlp\b|generative|chatbot/],
  ["trust", /trustworth|safety|fairness|robustness|explainab/],
  ["st", /spatio|urban|sensor|time.series|forecast|trajector/],
  ["graphs", /\bgraphs?\b|\bgnns?\b/],
  ["edge", /\biot\b|edge|cyber.physical/],
  ["wireless", /wireless|\b[56]g\b/],
  ["mlsys", /accelerat|ml systems|hardware|\bgpus?\b/],
  ["health", /health|medic|clinic|biolog|bioinf/],
  ["chain", /blockchain|crypto|decentrali/],
  ["edu", /educat|teaching/],
  ["data-sets", /dataset|benchmark/],
];

/** Words for each top-level area. */
export const AREA_WORDS = [
  ["ai", /\bai\b|artificial intel|machine learning|\bml\b|vision|learning/],
  ["systems", /systems|operating sys|networking|architecture/],
  ["theory", /theory|algorithm/],
  ["software-pl", /software|programming lang/],
  ["security", /security|privacy/],
  ["data", /database|data mining|\bdata management/],
  ["hci", /\bhci\b|human.computer|interaction|user stud/],
];

/** Words for each region. */
export const REGION_WORDS = [
  ["eu", /europe/],
  ["na", /north america|\busa?\b|united states|canada/],
  ["asia", /\basia/],
  ["oc", /oceania|australia|new zealand/],
  ["sa", /south america|latin america/],
  ["af", /africa/],
  ["online", /online|virtual/],
];

/** Words for each venue kind. */
export const TYPE_WORDS = [
  ["journal", /journal/],
  ["conference", /conference/],
  ["workshop", /workshop/],
];

/** Words for each submission fact. */
export const FACT_WORDS = [
  ["double_blind", /double.blind|anonymi[sz]ed review/],
  ["rebuttal", /rebuttal|author response/],
  ["preprints_allowed", /preprint|arxiv/],
  ["open_access", /open.access/],
];

const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/**
 * Turn a description into filters.
 *
 * Rules: topic words set topics (only topics the data has); area words set
 * areas, but not when a topic also matched (a topic is the finer of the two,
 * and both would narrow twice); a region also lets in venues whose location
 * is not announced; "A or better" style phrases set the rank; "25%" or
 * "selective" set an acceptance ceiling; "6 months" or "8 weeks" set the
 * deadline window; "tool", "demo" or "artifact" ask for a software track; and
 * "double-blind", "rebuttal", "preprint" or "open access" ask for that fact
 * (only when the data has submission facts).
 *
 * @param {string} text What the reader typed.
 * @param {{themes?: {id: string, name: string}[], facts?: boolean, names?: object}} [opt]
 *   `themes`: the topics in the data (none: topic words are ignored);
 *   `facts`: whether the data has submission facts; `names`: as for
 *   `filterParts`, for the phrases returned.
 * @returns {{f: object, got: string[]}} A fresh state, and what it understood
 *   in words (empty when nothing matched).
 */
export function describe(text, opt = {}) {
  const themes = opt.themes || [];
  const s = ` ${String(text || "").toLowerCase()} `;
  const f = emptyFilters();
  const known = new Set(themes.map((t) => t.id));
  for (const [id, re] of THEME_WORDS) if (known.has(id) && re.test(s)) f.themes.add(id);
  const listed = new Set(THEME_WORDS.map(([id]) => id));
  for (const t of themes) if (!listed.has(t.id) && new RegExp(`\\b${escape(t.name.toLowerCase())}\\b`).test(s)) f.themes.add(t.id);
  for (const [id, re] of AREA_WORDS) {
    // "learning" alone, beside a topic ("robot learning"), is the topic's word, not the AI area's.
    if (id === "ai" && f.themes.size && /learning/.test(s) && !/\bai\b|machine learning|\bml\b/.test(s)) continue;
    if (re.test(s)) f.areas.add(id);
  }
  if (f.themes.size && f.areas.size) f.areas.clear();
  for (const [id, re] of REGION_WORDS) if (re.test(s)) f.regions.add(id);
  if (f.regions.size) f.regionUnknown = true;
  for (const [id, re] of TYPE_WORDS) if (re.test(s)) f.types.add(id);
  if (/a\*|a star|astar/.test(s)) f.rank = /a\* or a\b|a or a\*/.test(s) ? "a" : "astar";
  else if (/\b(rank(ed)? a|a.ranked|a or (better|above|higher)|a and (up|above)|at least a)\b/.test(s)) f.rank = "a";
  else if (/\b(rank(ed)? b|b.ranked|b or (better|above|higher)|b and (up|above)|at least b)\b/.test(s)) f.rank = "b";
  const pc = s.match(/(\d{1,2})\s*%/);
  if (pc) {
    const n = Number(pc[1]);
    f.acc = n <= 20 ? 20 : n <= 30 ? 30 : 40;
  } else if (/selective/.test(s)) f.acc = 30;
  const mo = s.match(/(\d+)\s*months?/);
  const wk = s.match(/(\d+)\s*weeks?/);
  const days = mo ? Number(mo[1]) * 30.5 : wk ? Number(wk[1]) * 7 : /next year|a year/.test(s) ? 365 : /this month|next month/.test(s) ? 30 : 0;
  // A few days' slack, so "3 months" (about 91 days) is the 90-day window, not the next one.
  if (days) f.within = [30, 90, 182, 365].find((n) => n >= days - 3) || 365;
  if (/\btools?\b|\bdemos?\b|artifact|software track/.test(s)) f.sw = true;
  if (opt.facts) for (const [id, re] of FACT_WORDS) if (re.test(s)) f.facts.add(id);
  return { f, got: filterParts(f, opt.names).map((p) => p.text) };
}
