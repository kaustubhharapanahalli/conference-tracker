// Submission planner: a plan is an ordered chain of paper deadlines, each the
// fallback if the one before is rejected. Each step's decision date says when
// the next can begin. It replaces the resubmit view (docs/resubmit.md).
//
// Pure functions, no DOM; tested with Node's test runner:
// node --test tests/js/*.test.mjs. The page wiring is in app.js.

const DAY = 86_400_000;
const ms = (due) => Date.parse(due);
const pad = (n) => String(n).padStart(2, "0");

/** A deadline's track or round: its label before any ";" note. */
export const track = (d) => (d.label || "").split(";")[0].trim();

/** Whether a deadline is one a paper is submitted to (an abstract or the paper). */
export const SUBMIT = (d) => d.kind === "abstract" || d.kind === "paper";

/** ARR-style commitment deadlines take only papers already reviewed there, so they are never a next step. */
export const commitOnly = (d) => /commit/i.test(d.label || "");

/** Revision times a plan can allow, in days. */
export const REVISE = [7, 14, 21, 28];

/**
 * The calendar date `days` after an ISO date.
 *
 * @param {string} date YYYY-MM-DD.
 * @param {number} days May be negative.
 * @returns {string} YYYY-MM-DD.
 */
export function addDays(date, days) {
  const t = new Date(`${date}T12:00:00Z`);
  t.setUTCDate(t.getUTCDate() + days);
  return `${t.getUTCFullYear()}-${pad(t.getUTCMonth() + 1)}-${pad(t.getUTCDate())}`;
}

/** Whole calendar days from ISO date `a` to `b` (negative when `b` is earlier). */
export const daysBetween = (a, b) => Math.round((Date.parse(`${b}T12:00:00Z`) - Date.parse(`${a}T12:00:00Z`)) / DAY);

/** The abstract that belongs to a paper deadline: the same track, due on or before it. */
function abstractFor(ed, paper) {
  const abs = (ed.deadlines || []).filter((d) => d.kind === "abstract" && track(d) === track(paper) && ms(d.due) <= ms(paper.due));
  return abs.sort((a, b) => ms(b.due) - ms(a.due))[0] || null;
}

/**
 * When the decision on a paper is expected, and how that is known.
 *
 * The chain: a notification after the paper deadline for the paper's own
 * track, else an unlabelled one ("announced", or "estimated" when the date is
 * an estimate); then the venue's typical review time counted from the paper
 * deadline ("typical"); then 90 days ("assumed"). An earlier round of a
 * multi-round edition does not take the notification a later round shares.
 *
 * @param {object} v The venue.
 * @param {object} ed The edition the paper deadline belongs to.
 * @param {object} paper The paper deadline.
 * @param {{median: number, n: number}|null} typical From `reviewDays` in insights.js.
 * @returns {{date: string, how: "announced"|"estimated"|"typical"|"assumed", source_url?: string, days?: number, n?: number}}
 */
export function decisionFor(v, ed, paper, typical) {
  const notes = (ed.deadlines || []).filter((d) => d.kind === "notification" && ms(d.due) > ms(paper.due));
  const own = notes.filter((d) => track(d) === track(paper));
  const n = (own.length ? own : notes.filter((d) => !track(d))).sort((a, b) => ms(a.due) - ms(b.due))[0];
  const rounds = (ed.deadlines || []).filter((d) => d.kind === "paper" && track(d) === track(paper)).length;
  const later = (ed.deadlines || []).some((d) => d.kind === "paper" && track(d) === track(paper) && ms(d.due) > ms(paper.due) && (!n || ms(d.due) < ms(n.due)));
  if (n && !(rounds > 1 && later)) return { date: n.due.slice(0, 10), how: n.estimated ? "estimated" : "announced", source_url: n.source_url || ed.source_url };
  const days = typical ? typical.median : 90;
  return { date: addDays(paper.due.slice(0, 10), days), how: typical ? "typical" : "assumed", days, n: typical ? typical.n : 0 };
}

/**
 * Every paper deadline of a venue as a plan step, in time order.
 *
 * @param {object} v The venue.
 * @param {number} [after] Only deadlines after this instant (milliseconds).
 * @returns {{v: object, ed: object, paper: object, abstract: object|null, ms: number}[]}
 */
export function paperSteps(v, after = -Infinity) {
  const out = [];
  for (const ed of v.editions || []) {
    for (const d of ed.deadlines || []) if (d.kind === "paper" && ms(d.due) > after) out.push({ v, ed, paper: d, abstract: abstractFor(ed, d), ms: ms(d.due) });
  }
  return out.sort((a, b) => a.ms - b.ms);
}

/**
 * A saved step found again from its venue and the date its paper deadline named.
 * An estimated date moves once the venue announces it, so when no deadline has
 * that exact date the nearest paper deadline within 60 days is taken, with
 * `moved` set to the saved date.
 *
 * @returns {object|null} The step, or null when nothing is within 60 days.
 */
export function findStep(v, date) {
  const all = paperSteps(v);
  const exact = all.find((s) => s.paper.due.slice(0, 10) === date);
  if (exact) return exact;
  const near = all
    .map((s) => ({ s, d: Math.abs(daysBetween(date, s.paper.due.slice(0, 10))) }))
    .filter((x) => x.d <= 60)
    .sort((a, b) => a.d - b.d)[0];
  return near ? { ...near.s, moved: date } : null;
}

/**
 * Where a paper can go once a decision is in: each venue's earliest paper
 * deadline after the decision day, up to `window` days after it, soonest first.
 * One with less than `revise` days is kept but flagged `tight` (ICML to
 * NeurIPS is four days, and people do it); one whose abstract is due before the
 * decision is flagged `early`. Commitment deadlines are left out.
 *
 * @param {object[]} venues
 * @param {string} decision YYYY-MM-DD.
 * @param {{revise?: number, window?: number, keep?: Function, exclude?: Set, estimated?: boolean}} [opt]
 * @returns {object[]} Steps with `gap` (days after the decision), `tight` and `early`.
 */
export function candidates(venues, decision, { revise = 14, window = 120, keep = () => true, exclude = new Set(), estimated = true } = {}) {
  const from = ms(`${addDays(decision, 1)}T00:00:00+14:00`);
  const to = ms(`${addDays(decision, window)}T23:59:59-12:00`);
  const decided = ms(`${decision}T23:59:59-12:00`);
  const out = [];
  for (const v of venues) {
    if (exclude.has(v.id) || !keep(v)) continue;
    const s = paperSteps(v, from).find((x) => !commitOnly(x.paper) && x.paper.due.slice(0, 10) > decision && x.ms <= to && (estimated || !x.paper.estimated));
    if (s) {
      const gap = daysBetween(decision, s.paper.due.slice(0, 10));
      out.push({ ...s, gap, tight: gap < revise, early: !!(s.abstract && ms(s.abstract.due) < decided) });
    }
  }
  return out.sort((a, b) => a.ms - b.ms || a.v.id.localeCompare(b.v.id));
}

/**
 * The gap between one step's decision and the next step: a dual submission
 * (paper due before the decision), an abstract due before it, too little time
 * to revise, or fine.
 *
 * @returns {{gap: number, level: "ok"|"warn"|"bad", text: string}}
 */
export function gapCheck(prevDecision, next, revise) {
  const gap = daysBetween(prevDecision, next.paper.due.slice(0, 10));
  const days = (n) => `${n} ${n === 1 ? "day" : "days"}`;
  if (gap < 0) return { gap, level: "bad", text: `Paper due ${days(-gap)} before the previous decision: a dual submission` };
  const abs = next.abstract ? daysBetween(prevDecision, next.abstract.due.slice(0, 10)) : 1;
  if (abs < 0) return { gap, level: "warn", text: `Abstract due ${days(-abs)} before the previous decision; ${days(gap)} to revise` };
  if (gap < revise) return { gap, level: "warn", text: `Only ${days(gap)} to revise` };
  return { gap, level: "ok", text: `${days(gap)} to revise` };
}

// --- export ------------------------------------------------------------------------

const icsEsc = (s) => String(s).replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\n/g, "\\n");
const utc = (t) => new Date(t).toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
// RFC 5545 folds lines at 75 octets; continuation lines start with a space.
const fold = (line) => line.match(/.{1,73}/g).join("\r\n ");

/**
 * The plan as an iCalendar file. Each abstract and paper deadline still ahead
 * of `now` is an event at its exact moment (calendars show it in the reader's
 * zone) with a reminder a week before; each decision is an all-day event.
 * Deadlines already passed are left out.
 *
 * @param {object[]} steps Resolved steps, each with `decision`.
 * @param {number} stamp DTSTAMP, in milliseconds.
 * @param {number} [now] Deadlines at or before this instant are left out.
 * @returns {string}
 */
export function toICS(steps, stamp, now = stamp) {
  const ev = [];
  steps.forEach((s, i) => {
    const name = `${s.v.acronym || s.v.name} ${s.ed.year}`;
    const est = (d) => (d.estimated ? " (estimated)" : "");
    const src = s.paper.source_url || s.ed.source_url || "";
    for (const d of [s.abstract, s.paper].filter((x) => x && ms(x.due) > now)) {
      ev.push([
        "BEGIN:VEVENT",
        `UID:${s.v.id}-${d.kind}-${d.due.slice(0, 10)}@conftrack-plan`,
        `DTSTAMP:${utc(stamp)}`,
        `DTSTART:${utc(ms(d.due))}`,
        `DTEND:${utc(ms(d.due))}`,
        `SUMMARY:${icsEsc(`${name} ${d.kind} deadline${est(d)}, plan step ${i + 1}`)}`,
        `DESCRIPTION:${icsEsc(`${d.due} as stated${d.timezone_label ? ` (${d.timezone_label})` : ""}. ${src}`)}`,
        ...(src ? [`URL:${src}`] : []),
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        "TRIGGER:-P7D",
        `DESCRIPTION:${icsEsc(`${name} ${d.kind} deadline in a week`)}`,
        "END:VALARM",
        "END:VEVENT",
      ]);
    }
    const next = steps[i + 1];
    ev.push([
      "BEGIN:VEVENT",
      `UID:${s.v.id}-decision-${s.decision.date}@conftrack-plan`,
      `DTSTAMP:${utc(stamp)}`,
      `DTSTART;VALUE=DATE:${s.decision.date.replace(/-/g, "")}`,
      `DTEND;VALUE=DATE:${addDays(s.decision.date, 1).replace(/-/g, "")}`,
      `SUMMARY:${icsEsc(`${name} decision (${s.decision.how})`)}`,
      `DESCRIPTION:${icsEsc(next ? `If rejected, next: ${next.v.acronym || next.v.name} ${next.ed.year}, paper due ${next.paper.due.slice(0, 10)}.` : "Last step of the plan.")}`,
      "TRANSP:TRANSPARENT",
      "END:VEVENT",
    ]);
  });
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//conftrack//submission plan//EN", "CALSCALE:GREGORIAN", "X-WR-CALNAME:Submission plan", ...ev.flat(), "END:VCALENDAR"];
  return lines.map(fold).join("\r\n") + "\r\n";
}

/** The plan as a Markdown table, for notes or an email. */
export function toMarkdown(steps, revise) {
  const e = (d) => (d && d.estimated ? " (est.)" : "");
  const rows = steps.map(
    (s, i) =>
      `| ${i + 1} | ${s.v.acronym || s.v.name} ${s.ed.year} | ${s.abstract ? `${s.abstract.due.slice(0, 10)}${e(s.abstract)}` : ""} | ${s.paper.due.slice(0, 10)}${e(s.paper)} | ${s.decision.date} (${s.decision.how}) | ${s.paper.source_url || s.ed.source_url || ""} |`,
  );
  return [
    "# Submission plan",
    "",
    `Each step is the fallback if the one before is rejected. Revision time allowed: ${revise} days. Dates as each call announces them.`,
    "",
    "| Step | Venue | Abstract | Paper | Decision | Source |",
    "| --- | --- | --- | --- | --- | --- |",
    ...rows,
    "",
  ].join("\n");
}

/**
 * The plan for the address bar: `plan=<venue>@<paper date>[!<decision date>],…[&r=<days>]`.
 * The default revision time, 14 days, is left out.
 */
export const encode = (plan) => `plan=${plan.steps.map((s) => `${s.id}@${s.date}${s.dec ? `!${s.dec}` : ""}`).join(",")}${plan.revise !== 14 ? `&r=${plan.revise}` : ""}`;

/**
 * A plan read back from the address. Steps without an id or a YYYY-MM-DD date
 * are dropped; a revision time other than 7, 14, 21 or 28 days reads as 14.
 *
 * @param {string} h The hash, without "#".
 * @returns {{steps: {id: string, date: string, dec: string|null}[], revise: number}|null} null when `h` is not a plan.
 */
export function decode(h) {
  const m = /^plan=([^&]*)(?:&r=(\d+))?$/.exec(h);
  if (!m) return null;
  const iso = (x) => /^\d{4}-\d{2}-\d{2}$/.test(x || "");
  const steps = m[1]
    ? m[1].split(",").map((x) => {
        const [a, dec] = x.split("!");
        const [id, date] = a.split("@");
        return { id, date, dec: iso(dec) ? dec : null };
      })
    : [];
  return { steps: steps.filter((s) => s.id && iso(s.date)), revise: REVISE.includes(Number(m[2])) ? Number(m[2]) : 14 };
}
