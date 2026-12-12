// Deadline countdown view (card #8): every upcoming deadline in time order,
// shown as the venue states it and in the viewer's own time zone.
//
// A deadline is stored with the UTC offset the venue gave (Anywhere on Earth,
// AoE, is -12:00), so it names one instant. Ordering and countdowns use that
// instant; display converts it with the browser's time-zone database. Output
// strings are assembled here from numeric parts, not from the browser's
// locale names, so they read the same in every browser and in the tests.

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/** Deadline kinds in the order they fall within one submission round. */
export const KINDS = [
  { id: "abstract", label: "Abstract" },
  { id: "paper", label: "Full paper" },
  { id: "supplementary", label: "Supplementary" },
  { id: "rebuttal-start", label: "Rebuttal opens" },
  { id: "rebuttal-end", label: "Rebuttal closes" },
  { id: "notification", label: "Notification" },
  { id: "camera-ready", label: "Camera-ready" },
  { id: "other", label: "Other" },
];
const ORDER = new Map(KINDS.map((k, i) => [k.id, i]));

/**
 * A UTC offset in minutes as a zone name: "AoE", "UTC", "UTC+5:45", "UTC−7".
 * Negative offsets use the minus sign (U+2212), as typeset times do.
 */
export function zoneName(minutes) {
  if (minutes === -720) return "AoE";
  if (minutes === 0) return "UTC";
  const a = Math.abs(minutes);
  const mm = a % 60 ? `:${String(a % 60).padStart(2, "0")}` : "";
  return `UTC${minutes < 0 ? "−" : "+"}${Math.floor(a / 60)}${mm}`;
}

function wallClock(y, m, d, hh, mi, zone) {
  const wd = WEEKDAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()];
  const time = `${String(hh).padStart(2, "0")}:${String(mi).padStart(2, "0")}`;
  return `${wd} ${d} ${MONTHS[m - 1]} ${y}, ${time} ${zone}`;
}

const DUE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::\d{2})?(Z|([+-])(\d{2}):(\d{2}))$/;

/**
 * A deadline as the venue states it: its own wall clock and zone, unconverted.
 * `label` is the zone name the source gave (e.g. "PT"); AoE and UTC need none.
 */
export function stated(due, label) {
  const m = DUE.exec(due);
  if (!m) throw new RangeError(`not a deadline time: ${due}`);
  const off = m[6] === "Z" ? 0 : (m[7] === "-" ? -1 : 1) * (Number(m[8]) * 60 + Number(m[9]));
  let zone = zoneName(off);
  if (label && !/^(AoE|UTC.*)$/.test(label) && zone !== "AoE") zone = `${label} (${zone})`;
  return wallClock(+m[1], +m[2], +m[3], +m[4], +m[5], zone);
}

const formatters = new Map();
function formatter(timeZone) {
  if (!formatters.has(timeZone)) {
    // Throws RangeError for an unknown zone: no silent fall back to UTC.
    formatters.set(
      timeZone,
      new Intl.DateTimeFormat("en-US", {
        timeZone,
        hourCycle: "h23",
        year: "numeric",
        month: "numeric",
        day: "numeric",
        hour: "numeric",
        minute: "numeric",
        second: "numeric",
      }),
    );
  }
  return formatters.get(timeZone);
}

/**
 * An instant (milliseconds) on the wall clock of `timeZone`, an IANA name such
 * as "Asia/Kolkata", with that zone's offset on that date (daylight saving
 * included).
 */
export function inZone(ms, timeZone) {
  const at = Math.floor(ms / 1000) * 1000;
  const p = Object.fromEntries(formatter(timeZone).formatToParts(at).map((x) => [x.type, Number(x.value)]));
  const offset = Math.round((Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - at) / MINUTE);
  return wallClock(p.year, p.month, p.day, p.hour, p.minute, zoneName(offset));
}

/**
 * Time left until `ms`, from `now`. Days are 24 real hours, so a countdown
 * across a daylight-saving change stays exact. A deadline is closed at its
 * exact time.
 *
 * @returns {{text: string, urgency: ""|"near"|"soon"|"closed"}} "soon" is
 *   under 3 days, "near" under 14.
 */
export function countdown(ms, now) {
  const left = ms - now;
  if (left <= 0) return { text: "closed", urgency: "closed" };
  const days = Math.floor(left / DAY);
  const hours = Math.floor((left % DAY) / HOUR);
  const mins = Math.floor((left % HOUR) / MINUTE);
  const urgency = left < 3 * DAY ? "soon" : left < 14 * DAY ? "near" : "";
  let text;
  if (days >= 14) text = `${days} days`;
  else if (days >= 2) text = `${days} days ${hours} h`;
  else if (days === 1) text = `1 day ${hours} h ${mins} min`;
  else if (hours > 0) text = `${hours} h ${mins} min`;
  else text = mins > 0 ? `${mins} min` : "under 1 min";
  return { text, urgency };
}

/**
 * Every deadline after `now`, from all venues, in time order (ties: acronym,
 * then kind order).
 *
 * @param {object} [opts]
 * @param {Set<string>} [opts.kinds] Kinds to keep; all when omitted.
 * @param {boolean} [opts.estimated=true] Keep dates estimated from the previous edition.
 * @returns {Array<{venue: object, kind: string, label?: string, due: string,
 *   timezone_label?: string, ms: number, year: number, estimated: boolean,
 *   checked: boolean, source: string}>}
 */
export function upcoming(venues, now, { kinds = null, estimated = true } = {}) {
  const rows = [];
  for (const venue of venues) {
    for (const ed of venue.editions || []) {
      for (const d of ed.deadlines || []) {
        if (kinds && !kinds.has(d.kind)) continue;
        if (!estimated && d.estimated) continue;
        const ms = new Date(d.due).getTime();
        if (ms <= now) continue;
        rows.push({
          venue,
          kind: d.kind,
          label: d.label,
          due: d.due,
          timezone_label: d.timezone_label,
          ms,
          year: ed.year,
          estimated: !!d.estimated,
          // A WikiCFP date cites WikiCFP, not the venue's page (card #18).
          checked: !!d.source_url && d.basis !== "wikicfp",
          basis: d.basis,
          source: d.source_url || ed.source_url,
        });
      }
    }
  }
  const key = (r) => r.venue.acronym || r.venue.id;
  return rows.sort(
    (a, b) =>
      a.ms - b.ms ||
      key(a).localeCompare(key(b)) ||
      ORDER.get(a.kind) - ORDER.get(b.kind) ||
      a.venue.id.localeCompare(b.venue.id),
  );
}
