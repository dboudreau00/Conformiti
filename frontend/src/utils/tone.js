// Status colours (success / warning / danger) are deliberately independent of the accent pack, so they stay meaningful in
// evidence exports.

export const TONES = ["accent", "success", "warning", "danger", "info", "muted", "faint", "line-strong"];

export const TONE_TEXT = {
  accent: "text-accent",
  success: "text-success",
  warning: "text-warning",
  danger: "text-danger",
  info: "text-info",
  muted: "text-muted",
  faint: "text-faint",
  // A border colour is not an ink (1.5:1 as text on a dark pack), so line-strong text reads in muted.
  "line-strong": "text-muted",
};

export const TONE_WASH = {
  accent: "bg-accent/10",
  success: "bg-success/[0.12]",
  warning: "bg-warning/[0.14]",
  danger: "bg-danger/[0.14]",
  info: "bg-info/[0.12]",
  muted: "bg-muted/10",
  faint: "bg-faint/10",
  "line-strong": "bg-line-strong/20",
};

export const TONE_RING = {
  accent: "ring-accent/25",
  success: "ring-success/25",
  warning: "ring-warning/30",
  danger: "ring-danger/30",
  info: "ring-info/25",
  muted: "ring-muted/20",
  faint: "ring-faint/20",
  "line-strong": "ring-line-strong/30",
};

export const TONE_FILL = {
  accent: "bg-accent",
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-danger",
  info: "bg-info",
  muted: "bg-muted",
  faint: "bg-faint",
  "line-strong": "bg-line-strong",
};

export function toneVar(tone, alpha) {
  return alpha === undefined ? `rgb(var(--${tone}))` : `rgb(var(--${tone}) / ${alpha})`;
}

export const CONTROL_STATUS = {
  not_started: { label: "Not started", tone: "faint" },
  in_progress: { label: "In progress", tone: "warning" },
  implemented: { label: "Implemented", tone: "success" },
  not_applicable: { label: "Not applicable", tone: "line-strong" },
};

export const DOC_STATUS = {
  draft: { label: "Draft", tone: "faint" },
  in_review: { label: "In review", tone: "warning" },
  approved: { label: "Approved", tone: "success" },
  expired: { label: "Expired", tone: "danger" },
};

export const RISK_STATUS = {
  open: { label: "Open", tone: "danger" },
  mitigating: { label: "Mitigating", tone: "warning" },
  accepted: { label: "Accepted", tone: "muted" },
  closed: { label: "Closed", tone: "success" },
};

export const RISK_RATING = {
  low: "muted",
  moderate: "info",
  high: "warning",
  critical: "danger",
};

// [value, label]. One list for the public form and the vendor file that reads it back, so they cannot disagree.
export const QUESTIONNAIRE_ANSWERS = [["yes", "Yes"], ["partial", "Partial"], ["no", "No"], ["n/a", "N/A"]];

export function dueTone(days) {
  if (days == null) return "muted";
  if (days < 0) return "danger";
  if (days <= 7) return "warning";
  if (days <= 30) return "info";
  return "success";
}

export function dueLabel(days) {
  if (days == null) return "no review";
  if (days < 0) return `${-days}d over`;
  return `${days}d`;
}

/** `dueLabel` in words, for a badge wide enough to hold them: "12 days overdue", "today", "in 5 days". */
export function dueWords(days) {
  if (days == null) return "no review";
  const n = Math.abs(days);
  const span = `${n} ${n === 1 ? "day" : "days"}`;
  if (days < 0) return `${span} overdue`;
  return days === 0 ? "today" : `in ${span}`;
}

const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
  "November", "December"];

// "2026-10" -> a month count, so December to January is one month apart; null for anything else.
function monthIndex(key) {
  const m = /^(\d{4})-(\d{2})$/.exec(typeof key === "string" ? key : "");
  if (!m || Number(m[2]) < 1 || Number(m[2]) > 12) return null;
  return Number(m[1]) * 12 + Number(m[2]) - 1;
}

function monthName(index, current) {
  const year = Math.floor(index / 12);
  const name = MONTH_NAMES[index % 12];
  return year === Math.floor(current / 12) ? name : `${name} ${year}`;
}

/** The span a change between two snapshot months covers, in words: "this month" only from last month to this one,
 * "since October" from an older month to this one, "from September to October" when the latest is not this month
 * (history has gaps: a month without a snapshot is skipped, never counted as zero). null when a month is missing or
 * out of order, so no change is claimed that cannot be named. Months are "YYYY-MM", as the trend API sends them. */
export function changeSpan(from, to, current) {
  const f = monthIndex(from);
  const t = monthIndex(to);
  const c = monthIndex(current);
  if (f === null || t === null || c === null || f >= t || t > c) return null;
  if (t === c) return f === c - 1 ? "this month" : `since ${monthName(f, c)}`;
  return `from ${monthName(f, c)} to ${monthName(t, c)}`;
}

/** A readiness change between two snapshot months, as the tone and words every screen shows for it: "+3 pts this
 * month", "-7 pts since October", "Unchanged since October". null when there is no comparison to make. */
export function trendChange(delta, from, to, current) {
  const span = typeof delta === "number" ? changeSpan(from, to, current) : null;
  if (!span) return null;
  if (delta > 0) return { tone: "success", text: `+${delta} pts ${span}` };
  if (delta < 0) return { tone: "danger", text: `${delta} pts ${span}` };
  return { tone: "muted", text: `Unchanged ${span}` };
}

const MEASURE_PREFIX = { score: "score_delta", share: "delta" };

/** `trendChange` for one measure of a trend payload (the summary's `readiness`): "score" is the weighted readiness
 * score, "share" the share of controls implemented. The two can move in opposite directions, so a screen asks for
 * the one it shows. */
export function readinessChange(trend, measure) {
  const prefix = MEASURE_PREFIX[measure];
  if (!trend || !prefix) return null;
  return trendChange(trend[`${prefix}_pts`], trend[`${prefix}_from`], trend[`${prefix}_to`], trend.current_month);
}

// Labels avoid "Not started" and "Not applicable": CONTROL_STATUS uses them, and both render as buttons on one row.
export const READINESS_BAND = {
  not_started: { label: "Not ready", tone: "faint" },
  at_risk: { label: "At risk", tone: "danger" },
  nearly: { label: "Nearly there", tone: "warning" },
  ready: { label: "Ready", tone: "success" },
  not_applicable: { label: "Excluded", tone: "muted" },
};
