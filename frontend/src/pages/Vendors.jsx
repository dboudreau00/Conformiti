import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { Building2Icon, DownloadIcon, FileUpIcon, SparklesIcon } from "lucide-react";
import api, { downloadFile, fetchAll } from "../api/client.js";
import { Collapse, EASE, PanelTransition } from "../components/layout/PanelTransition.jsx";
import DocumentViewer from "../components/documents/DocumentViewer.jsx";
import { Badge } from "../components/ui/Badge.jsx";
import { Button } from "../components/ui/Button.jsx";
import { ControlPicker } from "../components/controls/ControlPicker.jsx";
import { DateField } from "../components/ui/DateField.jsx";
import { Meter } from "../components/ui/Meter.jsx";
import { useConfirm } from "../components/ui/Dialog.jsx";
import { Notice } from "../components/ui/Notice.jsx";
import { Empty, Label, LoadError, Loading, Panel, PanelHeader } from "../components/ui/Panel.jsx";
import { Chip, SegmentedControl } from "../components/ui/SegmentedControl.jsx";
import { StatCard } from "../components/ui/StatCard.jsx";
import { errorText } from "../utils/a11y.js";
import { cn } from "../utils/cn.js";
import { fmtDate, localDay } from "../utils/format.js";
import { QUESTIONNAIRE_ANSWERS } from "../utils/tone.js";

const INSTANT_FMT = new Intl.DateTimeFormat("en-GB", { day: "2-digit", month: "short", year: "numeric" });
/** An instant (created_at, expires_at ...) as the viewer's local calendar day. fmtDate reads a date-only value and
 * would show the UTC day. */
const fmtInstant = (iso) => {
  if (!iso) return "-";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : INSTANT_FMT.format(d);
};

const TIERS = [["critical", "Critical"], ["high", "High"], ["medium", "Medium"], ["low", "Low"]];
const TIER_TONE = { critical: "danger", high: "warning", medium: "info", low: "muted" };
const STATUSES = [["prospective", "Prospective"], ["active", "Active"], ["offboarding", "Offboarding"], ["offboarded", "Offboarded"]];
const CADENCES = [["quarterly", "Quarterly"], ["semiannual", "Every 6 months"], ["annual", "Annual"], ["biennial", "Every 2 years"]];
const POSTURE = {
  current: { label: "Current", tone: "success" },
  partial: { label: "Partial", tone: "warning" },
  expired: { label: "Expired", tone: "danger" },
  unsatisfactory: { label: "Unsatisfactory", tone: "danger" },
  awaiting_review: { label: "Awaiting review", tone: "info" },
  none: { label: "No assurance", tone: "muted" },
};
const RATING = {
  critical: { label: "Critical", tone: "danger" },
  high: { label: "High", tone: "warning" },
  moderate: { label: "Moderate", tone: "info" },
  low: { label: "Low", tone: "success" },
};
const KINDS = [
  ["soc2_type2", "SOC 2 Type II"], ["soc2_type1", "SOC 2 Type I"], ["iso27001", "ISO 27001 certificate"],
  ["pci_aoc", "PCI DSS Attestation of Compliance"], ["pentest", "Penetration test"],
  ["questionnaire", "Security questionnaire"], ["dpa", "Data processing agreement"],
  ["contract", "Contract / MSA"], ["resp_matrix", "Their shared responsibility matrix"],
  ["bridge_letter", "Bridge letter"], ["other", "Other"],
];
const KIND_LABEL = Object.fromEntries(KINDS);
const RESULTS = [
  ["pending", "Pending review"],
  ["satisfactory", "Satisfactory"],
  ["exceptions", "Exceptions noted"],
  ["unsatisfactory", "Unsatisfactory"],
];
const RESULT_TONE = { pending: "faint", satisfactory: "success", exceptions: "warning", unsatisfactory: "danger" };
const RESP = [["provider", "Provider"], ["customer", "Us"], ["shared", "Shared"], ["not_applicable", "N/A"]];
const RESP_LABEL = { provider: "Provider", customer: "Us", shared: "Shared", not_applicable: "N/A" };
const RESP_TONE = { provider: "info", customer: "accent", shared: "warning", not_applicable: "muted" };
const TABS = [
  { id: "overview", label: "Overview" },
  { id: "assessments", label: "Assurance" },
  { id: "questionnaire", label: "Questionnaire" },
  { id: "matrix", label: "Responsibility matrix" },
];
const EMPTY_VENDOR = {
  name: "", category: "", website: "", contact_name: "", contact_email: "", tier: "medium", status: "active",
  data_handled: "", services: "", owner: "", review_cadence: "annual", notes: "",
};

const slug = (s) => String(s || "vendor").replace(/[^\w-]+/g, "-").toLowerCase();
function hostOf(url) {
  try { return new URL(url).host; } catch { return url; }
}

const count = (n, noun) => `${n} ${noun}${n === 1 ? "" : "s"}`;
const TIER_LABEL = Object.fromEntries(TIERS);
const INVITE_LABEL = { open: "Open", submitted: "Submitted", expired: "Expired", revoked: "Revoked" };
const SOURCE_LABEL = { manual: "Manual", import: "Imported" };

function Field({ id, label, children, className }) {
  return (
    <div className={className}>
      <label htmlFor={id} className="field-label">{label}</label>
      {children}
    </div>
  );
}

/** The form's own fields as the API takes them. An empty website is sent as empty, so a bad address can be cleared. */
function vendorBody(v) {
  const body = Object.fromEntries(Object.keys(EMPTY_VENDOR).map((k) => [k, v[k] ?? ""]));
  body.website = String(body.website).trim();
  body.owner = v.owner ? Number(v.owner) : null;
  return body;
}

/** With `initial` (an edit), `onSubmit` gets only the fields changed here: the rest of the vendor read when the form
 * opened (the last review among them) may have changed since, and sending it back would undo that. */
function VendorForm({ initial, users, busy, onSubmit, onCancel, submitLabel = "Save", autoFocus = false }) {
  const [v, setV] = useState(() => ({ ...EMPTY_VENDOR, ...initial, owner: initial?.owner ?? "" }));
  const [start] = useState(() => vendorBody(v));
  const set = (k) => (e) => setV((cur) => ({ ...cur, [k]: e.target.value }));
  const id = (k) => `vendor-${k}`;
  return (
    <form
      className="grid gap-3 sm:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault();
        const body = vendorBody(v);
        onSubmit(initial ? Object.fromEntries(Object.entries(body).filter(([k, x]) => x !== start[k])) : body);
      }}
    >
      <Field id={id("name")} label="Vendor name" className="sm:col-span-2">
        <input
          id={id("name")}
          className="input input-sm"
          required
          value={v.name}
          onChange={set("name")}
          placeholder="Amazon Web Services"
          autoFocus={autoFocus}
        />
      </Field>
      <Field id={id("category")} label="What they do for us">
        <input id={id("category")} className="input input-sm" value={v.category} onChange={set("category")} placeholder="Cloud hosting" />
      </Field>
      <Field id={id("website")} label="Website (https)">
        <input id={id("website")} className="input input-sm" value={v.website} onChange={set("website")} placeholder="https://" />
      </Field>
      <Field id={id("tier")} label="Criticality tier">
        <select id={id("tier")} className="input input-sm" value={v.tier} onChange={set("tier")}>
          {TIERS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </Field>
      <Field id={id("status")} label="Status">
        <select id={id("status")} className="input input-sm" value={v.status} onChange={set("status")}>
          {STATUSES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </Field>
      <Field id={id("data")} label="Data of ours they touch" className="sm:col-span-2">
        <input
          id={id("data")}
          className="input input-sm"
          value={v.data_handled}
          onChange={set("data_handled")}
          placeholder="customer PII, cardholder data"
        />
      </Field>
      <Field id={id("services")} label="Services in scope" className="sm:col-span-2">
        <input
          id={id("services")}
          className="input input-sm"
          value={v.services}
          onChange={set("services")}
          placeholder="EC2, RDS, S3 in eu-west-1"
        />
      </Field>
      <Field id={id("contact")} label="Contact name">
        <input id={id("contact")} className="input input-sm" value={v.contact_name} onChange={set("contact_name")} />
      </Field>
      <Field id={id("email")} label="Contact email">
        <input id={id("email")} type="email" className="input input-sm" value={v.contact_email} onChange={set("contact_email")} />
      </Field>
      <Field id={id("owner")} label="Relationship owner">
        <select id={id("owner")} className="input input-sm" value={v.owner} onChange={set("owner")}>
          <option value="">Unassigned</option>
          {users.map((u) => <option key={u.id} value={u.id}>{u.full_name || u.username}</option>)}
        </select>
      </Field>
      <Field id={id("cadence")} label="Review cadence">
        <select id={id("cadence")} className="input input-sm" value={v.review_cadence} onChange={set("review_cadence")}>
          {CADENCES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </Field>
      <Field id={id("notes")} label="Notes" className="sm:col-span-2">
        <textarea id={id("notes")} className="input input-sm min-h-[64px]" value={v.notes} onChange={set("notes")} />
      </Field>
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" size="sm" variant="primary" disabled={busy || !v.name.trim()}>{busy ? "Saving…" : submitLabel}</Button>
        {onCancel ? <Button type="button" size="sm" variant="ghost" onClick={onCancel} disabled={busy}>Cancel</Button> : null}
      </div>
    </form>
  );
}

function OverviewTab({ vendor, users, canManage, busy, onSave, onReviewed }) {
  const [editing, setEditing] = useState(false);
  const a = vendor.assurance || {};
  const posture = POSTURE[a.posture] || POSTURE.none;
  const rating = RATING[vendor.risk_rating] || RATING.moderate;
  const unsatisfactoryNote = a.unsatisfactory ? ` · ${a.unsatisfactory} unsatisfactory` : "";
  const awaitingNote = a.unread ? ` · ${a.unread} awaiting review` : "";
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Risk rating" value={rating.label} tone={rating.tone} />
        <StatCard label="Assurance" value={posture.label} tone={posture.tone}
                  detail={`${a.current || 0} current · ${a.expired || 0} expired${unsatisfactoryNote}${awaitingNote}`} />
        <StatCard label="Next review" value={fmtDate(vendor.next_review_date)} tone={vendor.is_review_overdue ? "danger" : "muted"}
                  detail={vendor.last_reviewed ? `Last reviewed ${fmtDate(vendor.last_reviewed)}` : "Never reviewed"} />
        <StatCard
          label="Controls stated"
          value={vendor.control_count}
          detail={count(vendor.open_risk_count, "open risk")}
          tone={vendor.control_count ? "accent" : "warning"}
        />
      </div>

      <Panel className="p-5">
        <div className="mb-3 flex items-center justify-between gap-3">
          <Label>Register entry</Label>
          {canManage && !editing ? (
            <div className="flex gap-2">
              <Button size="sm" variant="ghost" onClick={onReviewed} disabled={busy}>Mark reviewed</Button>
              <Button size="sm" onClick={() => setEditing(true)}>Edit</Button>
            </div>
          ) : null}
        </div>
        {editing ? (
          <VendorForm initial={vendor} users={users} busy={busy} submitLabel="Save changes"
                      onSubmit={async (body) => { if (!Object.keys(body).length || await onSave(body)) setEditing(false); }}
                      onCancel={() => setEditing(false)} />
        ) : (
          <dl className="grid gap-x-6 gap-y-3 text-[13px] sm:grid-cols-2">
            {[
              ["Category", vendor.category], ["Website", vendor.website], ["Data of ours they touch", vendor.data_handled],
              ["Services in scope", vendor.services], ["Contact", [vendor.contact_name, vendor.contact_email].filter(Boolean).join(" · ")],
              ["Relationship owner", vendor.owner_name], ["Review cadence", CADENCES.find(([k]) => k === vendor.review_cadence)?.[1]],
              ["Onboarded", fmtInstant(vendor.created_at)],
            ].map(([k, v]) => (
              <div key={k}>
                <Label as="dt">{k}</Label>
                <dd className={cn("mt-0.5 break-words", v ? "text-ink" : "text-faint")}>{v || "-"}</dd>
              </div>
            ))}
            {vendor.notes ? (
              <div className="sm:col-span-2">
                <Label as="dt">Notes</Label>
                <dd className="mt-0.5 whitespace-pre-line text-muted">{vendor.notes}</dd>
              </div>
            ) : null}
          </dl>
        )}
      </Panel>
    </div>
  );
}

const EMPTY_ASSESSMENT = {
  kind: "soc2_type2", title: "", issued_at: "", expires_at: "", period_start: "", period_end: "",
  result: "pending", document: "", findings: "",
};

// A questionnaire the vendor returned, or one filed with no outcome, that nobody here has reviewed: not assurance.
const awaitsReview = (r) => r.kind === "questionnaire" && r.result === "pending";
const ANSWER_LABEL = Object.fromEntries(QUESTIONNAIRE_ANSWERS);

// The outcomes a questionnaire awaiting review can be given. `about` names the row in each button's accessible name
// where several rows carry the same three buttons.
function OutcomeButtons({ busy, onPick, about }) {
  return (
    <span className="flex flex-wrap gap-2">
      {OUTCOMES.map(([k, l]) => (
        <Button
          key={k}
          size="sm"
          variant={k === "unsatisfactory" ? "danger" : k === "satisfactory" ? "primary" : "secondary"}
          disabled={busy}
          aria-label={about ? `${l}: ${about}` : undefined}
          onClick={() => onPick(k, l)}
        >
          {l}
        </Button>
      ))}
    </span>
  );
}

function AwaitingReviewRow({ r, position, total, questions, canManage, busy, onOutcome, onRemove }) {
  const [open, setOpen] = useState(false);
  const answers = r.answers || {};
  const given = questions.filter((q) => answers[q.id]?.answer);
  const noes = given.filter((q) => answers[q.id].answer === "no").length;
  const name = r.title || KIND_LABEL.questionnaire;
  // Every questionnaire returned by link carries the same title, so each control names its row by date and place too:
  // an outcome cannot be changed here once recorded.
  const about = `${name}, filed ${fmtInstant(r.created_at)}, ${position} of ${total}`;
  return (
    <li data-row className="flex flex-wrap items-start justify-between gap-3 px-5 py-3">
      <div className="min-w-0">
        <p className="text-[13px] font-medium text-ink">{name}</p>
        <Label className="mt-0.5 block whitespace-normal">
          Filed {fmtInstant(r.created_at)}
          {r.expires_at ? ` · expiry date ${fmtDate(r.expires_at)}` : ""}
          {` · ${given.length} of ${questions.length} answered`}
          {noes ? `, ${noes} answered No` : ""}
        </Label>
        {r.findings ? <p className="mt-1 text-xs text-muted">{r.findings}</p> : null}
        {given.length ? (
          <Button size="sm" variant="ghost" className="mt-1" aria-expanded={open}
                  aria-label={`${open ? "Hide" : "Show"} the answers: ${about}`} onClick={() => setOpen((x) => !x)}>
            {open ? "Hide the answers" : "Show the answers"}
          </Button>
        ) : null}
        {open ? (
          <ul className="mt-2 space-y-1.5 text-xs" aria-label={`Answers in ${about}`}>
            {given.map((q) => (
              <li key={q.id}>
                <span className="text-ink">{q.text}</span>{" "}
                <span className="font-medium text-ink">{ANSWER_LABEL[answers[q.id].answer] || answers[q.id].answer}</span>
                {answers[q.id].note ? <span className="block text-muted">{answers[q.id].note}</span> : null}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone="info" dot>Awaiting review</Badge>
        {canManage ? <OutcomeButtons busy={busy} about={about} onPick={(k, l) => onOutcome(r, k, l)} /> : null}
        {canManage ? (
          <Button size="sm" variant="ghost" onClick={() => onRemove(r)} disabled={busy} aria-label={`Remove ${about}`}>
            Remove
          </Button>
        ) : null}
      </div>
    </li>
  );
}

function AssessmentsTab({ vendor, docs, canManage, busy, onFile, onRemove, onOpen, onOutcome }) {
  const [adding, setAdding] = useState(false);
  const [a, setA] = useState(EMPTY_ASSESSMENT);
  const set = (k) => (e) => setA((cur) => ({ ...cur, [k]: e.target.value }));
  const rows = (vendor.assessments || []).filter((x) => x.kind !== "questionnaire");
  // Every questionnaire awaiting review, not only the latest returned by link: an older one, or one filed with no
  // outcome, holds the vendor's posture at "awaiting review" until somebody records one here.
  const waiting = (vendor.assessments || []).filter(awaitsReview)
    .sort((x, y) => (x.created_at < y.created_at ? 1 : -1));
  // A recorded outcome or a removal takes its row away, and the focus with it: it goes to the row that takes its place
  // (or the one above, after the last), and to the panel's heading once none is left. The questionnaires panel stays
  // up until the tab is left, so its heading is there to take the focus.
  const [reviewedHere, setReviewedHere] = useState(0);
  // Bumped when a report leaves, to draw again and move the focus: a count of its own, so it never puts up the
  // questionnaires panel on a vendor that has none.
  const [, setReportsLeft] = useState(0);
  const waitingBox = useRef(null);
  const reportsBox = useRef(null);
  // { box, at }: the list a row left and where it was.
  const focusAt = useRef(null);
  useEffect(() => {
    const next = focusAt.current;
    if (next === null || busy || !next.box.current) return;
    const rows = next.box.current.querySelectorAll("li[data-row]");
    const row = rows[Math.min(next.at, rows.length - 1)];
    focusAt.current = null;
    const heading = next.box.current.querySelector("h2");
    const target = row ? row.querySelector("button:not([disabled])") : heading;
    if (target === heading) heading?.setAttribute("tabindex", "-1");
    target?.focus();
  });
  const left = (box, list, r) => {
    focusAt.current = { box, at: list.findIndex((x) => x.id === r.id) };
    (box === waitingBox ? setReviewedHere : setReportsLeft)((n) => n + 1);
  };
  const pick = async (r, result, label) => {
    const before = waiting;
    if (await onOutcome(r, result, label)) left(waitingBox, before, r);
  };
  // The confirmation dialog would hand the focus back to the Remove button, which left with its row.
  const remove = (box, list) => (r) => onRemove(r, () => left(box, list, r));

  return (
    <div className="space-y-4">
      {waiting.length || reviewedHere ? (
        <div ref={waitingBox}>
          <Panel className="overflow-hidden" aria-label="Questionnaires awaiting review">
            <PanelHeader title="Questionnaires awaiting review"
                         meta={waiting.length ? `${waiting.length} not yet reviewed` : "All reviewed"} />
            {waiting.length ? (
              <ul className="divide-y divide-line">
                {waiting.map((r, i) => (
                  <AwaitingReviewRow key={r.id} r={r} position={i + 1} total={waiting.length}
                                     questions={vendor.questionnaire || []} canManage={canManage}
                                     busy={busy} onOutcome={pick} onRemove={remove(waitingBox, waiting)} />
                ))}
              </ul>
            ) : (
              <p className="px-5 py-4 text-[13px] text-muted">Every questionnaire on file has an outcome.</p>
            )}
          </Panel>
        </div>
      ) : null}
      <Panel ref={reportsBox} className="overflow-hidden">
        <PanelHeader title="Assurance reports" meta={`${rows.length} on file`}>
          {canManage ? (
            <Button size="sm" variant={adding ? "secondary" : "primary"} aria-expanded={adding} onClick={() => setAdding((x) => !x)}
                    icon={<FileUpIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />}>
              Add report
            </Button>
          ) : null}
        </PanelHeader>
        <AnimatePresence initial={false}>
          {adding ? (
            <Collapse key="file" open>
              <form
                className="grid gap-3 border-b border-line bg-surface-2 px-5 py-4 sm:grid-cols-2"
                onSubmit={async (e) => {
                  e.preventDefault();
                  const body = { ...a, vendor: vendor.id, document: a.document ? Number(a.document) : null };
                  for (const k of ["issued_at", "expires_at", "period_start", "period_end"]) if (!body[k]) body[k] = null;
                  if (await onFile(body)) { setA(EMPTY_ASSESSMENT); setAdding(false); }
                }}
              >
                <Field id="as-kind" label="Kind">
                  <select id="as-kind" className="input input-sm" value={a.kind} onChange={set("kind")}>
                    {KINDS.filter(([k]) => k !== "questionnaire").map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                  </select>
                </Field>
                <Field id="as-title" label="Title">
                  <input
                    id="as-title"
                    className="input input-sm"
                    value={a.title}
                    onChange={set("title")}
                    placeholder="SOC 2 Type II, FY2026"
                  />
                </Field>
                <Field id="as-issued" label="Issued">
                  <DateField id="as-issued" className="input input-sm" value={a.issued_at} onChange={set("issued_at")} />
                </Field>
                <Field id="as-expires" label="Expires / next due">
                  <DateField id="as-expires" className="input input-sm" value={a.expires_at} onChange={set("expires_at")} />
                </Field>
                <Field id="as-pstart" label="Period start">
                  <DateField id="as-pstart" className="input input-sm" value={a.period_start} onChange={set("period_start")} />
                </Field>
                <Field id="as-pend" label="Period end">
                  <DateField id="as-pend" className="input input-sm" value={a.period_end} onChange={set("period_end")} />
                </Field>
                <Field id="as-result" label="Our conclusion">
                  <select id="as-result" className="input input-sm" value={a.result} onChange={set("result")}>
                    {RESULTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                  </select>
                </Field>
                <Field id="as-doc" label="Document">
                  <select id="as-doc" className="input input-sm" value={a.document} onChange={set("document")}>
                    <option value="">{docs ? "None, not uploaded yet" : "Loading documents…"}</option>
                    {(docs || []).map((d) => <option key={d.id} value={d.id}>{d.path} / {d.name}</option>)}
                  </select>
                </Field>
                <Field id="as-findings" label="Findings / exceptions" className="sm:col-span-2">
                  <textarea id="as-findings" className="input input-sm min-h-[56px]" value={a.findings} onChange={set("findings")} />
                </Field>
                <div className="flex gap-2 sm:col-span-2">
                  <Button type="submit" size="sm" variant="primary" disabled={busy}>{busy ? "Adding…" : "Add"}</Button>
                  <Button type="button" size="sm" variant="ghost" onClick={() => setAdding(false)}>Cancel</Button>
                </div>
              </form>
            </Collapse>
          ) : null}
        </AnimatePresence>
        {rows.length === 0 ? (
          <Empty
            title="Nothing on file"
            action={canManage && !adding ? <Button size="sm" variant="primary" onClick={() => setAdding(true)}>Add report</Button> : null}
          />
        ) : (
          <ul className="divide-y divide-line">
            {rows.map((r) => (
              <li key={r.id} data-row className="flex flex-wrap items-start justify-between gap-3 px-5 py-3">
                <div className="min-w-0">
                  <p className="text-[13px] font-medium text-ink">
                    {KIND_LABEL[r.kind] || r.kind_display}{r.title ? `, ${r.title}` : ""}
                  </p>
                  <Label className="mt-0.5 block whitespace-normal">
                    {r.period_start || r.period_end ? `Period ${fmtDate(r.period_start)} to ${fmtDate(r.period_end)} · ` : ""}
                    {r.issued_at ? `Issued ${fmtDate(r.issued_at)} · ` : ""}
                    {r.expires_at ? `${r.is_expired ? "Expired" : "Expires"} ${fmtDate(r.expires_at)}` : "No expiry"}
                    {r.reviewed_by_name ? ` · reviewed by ${r.reviewed_by_name}` : ""}
                  </Label>
                  {r.findings ? <p className="mt-1 text-xs text-muted">{r.findings}</p> : null}
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge tone={RESULT_TONE[r.result] || "muted"} dot>{r.result_display}</Badge>
                  {r.is_expired ? <Badge tone="danger">Expired</Badge> : null}
                  {r.document ? (
                    <Button size="sm" variant="ghost" onClick={() => onOpen(r)}>Open {r.document_name}</Button>
                  ) : r.document_hidden ? (
                    <Badge tone="muted">Document not visible to you</Badge>
                  ) : <Badge tone="faint">No document</Badge>}
                  {canManage ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => remove(reportsBox, rows)(r)}
                      disabled={busy}
                      aria-label={`Remove ${KIND_LABEL[r.kind] || r.kind}`}
                    >
                      Remove
                    </Button>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}

const INVITE_TONE = { open: "info", submitted: "success", expired: "warning", revoked: "muted" };
const OUTCOMES = [["satisfactory", "Satisfactory"], ["exceptions", "Exceptions noted"], ["unsatisfactory", "Unsatisfactory"]];

const answeredBy = (inv) => {
  if (!inv.respondent_name) return "-";
  const title = inv.respondent_title ? ` (${inv.respondent_title})` : "";
  return `${inv.respondent_name}${title} · ${fmtInstant(inv.submitted_at)}`;
};

function SendToVendor({ vendor, busy, act, refresh, ask }) {
  const invites = vendor.questionnaire_invites || [];
  const [sending, setSending] = useState(false);
  const [form, setForm] = useState({ email: vendor.contact_email || "", days: 14, message: "" });
  const [sent, setSent] = useState(null);
  const openCount = invites.filter((i) => i.status === "open").length;

  const deliver = () =>
    act(async () => {
      const { data } = await api.post(`/vendors/${vendor.id}/questionnaire/send/`, {
        email: form.email.trim(), days: Number(form.days) || 14, message: form.message,
      });
      setSent(data);
      setSending(false);
      await refresh();
    }, "Questionnaire link created.", "Couldn't send the questionnaire.");
  // A second send revokes the live link, so it asks first; the first send does not.
  const send = (e) => {
    e.preventDefault();
    if (!openCount) return deliver();
    return ask({
      title: "Send a new link?",
      description: "The link already sent to the vendor stops working.",
      confirmLabel: "Send",
      onConfirm: async () => { await deliver(); },
    });
  };
  const revoke = (inv) =>
    ask({
      title: `Revoke the link sent to ${inv.sent_to}?`,
      description: "The vendor can no longer open it. Send a new link if they still need to answer.",
      confirmLabel: "Revoke link",
      onConfirm: async () => {
        await act(async () => {
          await api.post(`/questionnaire-invites/${inv.id}/revoke/`);
          await refresh();
        }, "Link revoked.", "Couldn't revoke the link.");
      },
    });

  return (
    <Panel className="overflow-hidden" aria-label="Send to the vendor">
      <PanelHeader title="Sent to the vendor" meta={openCount ? `${openCount} open link${openCount === 1 ? "" : "s"}` : "No open link"}>
        <Button
          size="sm"
          variant={sending ? "secondary" : "primary"}
          aria-expanded={sending}
          disabled={busy}
          onClick={() => { setSending((x) => !x); setSent(null); }}
        >
          Send to the vendor
        </Button>
      </PanelHeader>
      {sending ? (
        <form onSubmit={send} className="grid gap-3 border-b border-line bg-surface-2 px-5 py-4 sm:grid-cols-[minmax(0,1fr)_120px]">
          <Field id="qsend-email" label="Their contact's email">
            <input id="qsend-email" type="email" className="input" required value={form.email} placeholder="security@vendor.example"
                   onChange={(e) => setForm({ ...form, email: e.target.value })} />
          </Field>
          <Field id="qsend-days" label="Link valid for (days)">
            <input id="qsend-days" type="number" min="1" max="90" className="input" value={form.days}
                   onChange={(e) => setForm({ ...form, days: e.target.value })} />
          </Field>
          <Field id="qsend-message" label="A note to them (optional)" className="sm:col-span-2">
            <textarea
              id="qsend-message"
              className="input min-h-[72px]"
              value={form.message}
              placeholder="We are preparing for our SOC 2 audit and need this back before the 20th."
              onChange={(e) => setForm({ ...form, message: e.target.value })}
            />
          </Field>
          <div className="flex items-center gap-2 sm:col-span-2">
            <Button type="submit" size="sm" variant="primary" disabled={busy || !form.email.trim()}>Send</Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setSending(false)}>Cancel</Button>
          </div>
        </form>
      ) : null}
      {sent ? (
        <div className={cn("notice m-4", sent.email_sent ? "notice-ok" : "notice-warn")} role="status">
          <span className="block font-medium">
            {sent.email_sent ? `Emailed to ${sent.sent_to}.` : "The email could not be sent, paste the link into your own message."}
          </span>
          <span className="mt-1 block text-xs">The link, shown once:</span>
          <code id="questionnaire-link" className="mt-1 block select-all break-all font-mono text-xs text-ink">{sent.link}</code>
        </div>
      ) : null}
      {invites.length ? (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-faint">
                <th className="px-5 py-2 font-normal" scope="col">Sent to</th>
                <th className="py-2 pr-3 font-normal" scope="col">Sent</th>
                <th className="py-2 pr-3 font-normal" scope="col">Valid until</th>
                <th className="py-2 pr-3 font-normal" scope="col">Status</th>
                <th className="py-2 pr-3 font-normal" scope="col">Answered by</th>
                <th className="relative py-2 pr-5 font-normal" scope="col"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {invites.map((inv) => (
                <tr key={inv.id} className="align-top">
                  <td className="px-5 py-2 text-ink">
                    {inv.sent_to}
                    <span className="block text-faint">by {inv.sent_by_name}{inv.email_sent ? "" : " · email not sent"}</span>
                  </td>
                  <td className="py-2 pr-3 text-muted">{fmtInstant(inv.sent_at)}</td>
                  <td className="py-2 pr-3 text-muted">{fmtInstant(inv.expires_at)}</td>
                  <td className="py-2 pr-3">
                    <Badge tone={INVITE_TONE[inv.status] || "muted"} dot>{INVITE_LABEL[inv.status] || inv.status}</Badge>
                    {inv.status === "open" && inv.opened_at ? (
                      <span className="block text-faint">Opened {fmtInstant(inv.opened_at)}{inv.saved_at ? ", draft saved" : ""}</span>
                    ) : null}
                  </td>
                  <td className="py-2 pr-3 text-muted">{answeredBy(inv)}</td>
                  <td className="py-2 pr-5 text-right">
                    {inv.status === "open" ? (
                      <Button size="sm" variant="ghost" disabled={busy} onClick={() => revoke(inv)} aria-label={`Revoke the link sent to ${inv.sent_to}`}>
                        Revoke
                      </Button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Empty
          title="Nothing sent yet"
          className="py-6"
          action={sending ? null : <Button size="sm" variant="primary" disabled={busy} onClick={() => { setSending(true); setSent(null); }}>Send to the vendor</Button>}
        />
      )}
    </Panel>
  );
}

function QuestionnaireTab({ vendor, canManage, busy, onSubmit, onOutcome, act, refresh, ask }) {
  const latest = (vendor.assessments || [])
    .filter((x) => x.kind === "questionnaire")
    .sort((x, y) => (x.created_at < y.created_at ? 1 : -1))[0];
  const [answers, setAnswers] = useState(() => latest?.answers || {});
  useEffect(() => { setAnswers(latest?.answers || {}); }, [latest?.id]);
  const returned = latest && latest.result === "pending"
    ? (vendor.questionnaire_invites || []).find((i) => i.assessment === latest.id) : null;
  const questions = vendor.questionnaire || [];
  const areas = useMemo(() => {
    const out = [];
    for (const q of questions) {
      let a = out.find((x) => x.area === q.area);
      if (!a) { a = { area: q.area, items: [] }; out.push(a); }
      a.items.push(q);
    }
    return out;
  }, [questions]);
  const answered = questions.filter((q) => answers[q.id]?.answer).length;
  const setAnswer = (id, patch) => setAnswers((cur) => ({ ...cur, [id]: { ...(cur[id] || {}), ...patch } }));
  const suggested = Object.values(answers).some((x) => x?.answer === "no") ? "exceptions" : "satisfactory";

  const lastMeta = !latest ? "Not yet completed"
    : returned ? `Returned by ${returned.respondent_name || returned.sent_to} on ${fmtInstant(latest.created_at)} · pending review`
    : `Last submitted ${fmtInstant(latest.created_at)} by ${latest.reviewed_by_name || "the vendor"}`;

  return (
    <div className="flex flex-col gap-4">
      {canManage ? <SendToVendor vendor={vendor} busy={busy} act={act} refresh={refresh} ask={ask} /> : null}
      {returned ? (
        <div className="notice notice-warn flex flex-wrap items-center justify-between gap-3" role="status">
          <span className="font-medium">
            Returned by {returned.respondent_name || returned.sent_to}
            {returned.respondent_title ? ` (${returned.respondent_title})` : ""} on {fmtInstant(latest.created_at)}.
          </span>
          {canManage ? <OutcomeButtons busy={busy} onPick={(k, l) => onOutcome(latest, k, l)} /> : null}
        </div>
      ) : null}
      <Panel className="overflow-hidden">
        <PanelHeader className="flex-wrap" title="Security questionnaire" meta={lastMeta}>
          <div className="flex items-center gap-3">
            <Meter value={answered} total={questions.length || 1} className="w-32" ariaLabel="Questions answered" />
            <Label>{answered}/{questions.length}</Label>
          </div>
        </PanelHeader>
        <div className="divide-y divide-line">
          {areas.map((a) => (
            <fieldset key={a.area} className="px-5 py-4">
              <legend className="mb-2 font-mono text-2xs uppercase tracking-label text-faint">{a.area}</legend>
              <ul className="space-y-3">
                {a.items.map((q) => (
                  <li key={q.id} className="grid gap-2 lg:grid-cols-[minmax(0,1fr)_auto]">
                    <p id={`vq-${q.id}`} className="text-[13px] text-ink">{q.text}</p>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <div className="flex flex-wrap items-center gap-1.5" role="group" aria-labelledby={`vq-${q.id}`}>
                        {QUESTIONNAIRE_ANSWERS.map(([k, l]) => (
                          <Chip
                            key={k}
                            active={answers[q.id]?.answer === k}
                            disabled={!canManage}
                            onClick={() => canManage && setAnswer(q.id, { answer: k })}
                          >
                            {l}
                          </Chip>
                        ))}
                      </div>
                      <input
                        className="input input-sm w-48"
                        placeholder="Note"
                        aria-label={`Note for: ${q.text}`}
                        value={answers[q.id]?.note || ""}
                        disabled={!canManage}
                        onChange={(e) => setAnswer(q.id, { note: e.target.value })}
                      />
                    </div>
                  </li>
                ))}
              </ul>
            </fieldset>
          ))}
        </div>
        {canManage ? (
          <div className="flex flex-wrap items-center gap-3 border-t border-line bg-surface-2 px-5 py-3">
            <Button
              size="sm"
              variant="primary"
              disabled={busy || answered === 0}
              onClick={() =>
                onSubmit({
                  vendor: vendor.id,
                  kind: "questionnaire",
                  title: `Questionnaire ${localDay()}`,
                  result: suggested,
                  answers,
                })
              }
            >
              {busy ? "Saving…" : "Save questionnaire"}
            </Button>
          </div>
        ) : null}
      </Panel>
    </div>
  );
}

function RespPicker({ value, onChange, disabled, compact = false, label = "Responsibility" }) {
  return (
    <div className="flex flex-wrap gap-1" role="group" aria-label={label}>
      {RESP.map(([k, l]) => (
        <Chip key={k} active={value === k} disabled={disabled} onClick={() => onChange(value === k ? null : k)}
              className={cn(compact && "px-2 py-0.5 text-2xs", disabled && "opacity-60")}>
          {l}
        </Chip>
      ))}
    </div>
  );
}

function PromptMode({ rows, vendorName, busy, onSave, onDone }) {
  // `rows` is the live list of unstated controls: a saved one leaves it, so the next takes the same index; only Skip advances.
  const [i, setI] = useState(0);
  const [draft, setDraft] = useState({ responsibility: null, provider_statement: "", customer_statement: "" });
  // Skipped items come round again: past the end of a non-empty list, start over rather than finish.
  const index = rows.length && i >= rows.length ? 0 : i;
  const row = rows[index];
  useEffect(() => { if (rows.length && i >= rows.length) setI(0); }, [i, rows.length]);
  useEffect(() => { setDraft({ responsibility: null, provider_statement: "", customer_statement: "" }); }, [row?.control]);
  if (!row) {
    return (
      <div className="rounded-xl border border-line bg-surface-2 p-6 text-center">
        <p className="text-sm font-medium text-ink">Every control in this view has a stated responsibility.</p>
        <Button size="sm" className="mt-3" onClick={onDone}>Back to the grid</Button>
      </div>
    );
  }
  return (
    <motion.div key={row.control} initial={{ opacity: 0, x: 8 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.18, ease: EASE }}
                className="rounded-xl border border-accent/40 bg-accent/[0.04] p-5" aria-live="polite"
                role="region" aria-label="Responsibility prompt">
      <div className="flex items-center justify-between gap-3">
        <Label>Control {index + 1} of {rows.length} without a statement</Label>
        <Button size="sm" variant="ghost" onClick={onDone}>Exit</Button>
      </div>
      <h3 className="mt-2 text-[15px] font-semibold text-ink">
        <span className="font-mono text-sm text-muted">{row.control_id}</span> {row.title}
      </h3>
      <Label className="mt-0.5 block">{row.framework_name || row.framework} · {row.category}</Label>
      <p className="mt-3 text-[13px] text-muted">Who does this control for the services {vendorName} provides?</p>
      <div className="mt-2">
        <RespPicker value={draft.responsibility} onChange={(v) => setDraft((d) => ({ ...d, responsibility: v }))} />
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <Field id="pm-provider" label={`What ${vendorName} does`}>
          <textarea id="pm-provider" className="input input-sm min-h-[64px]" value={draft.provider_statement}
                    disabled={draft.responsibility === "customer" || draft.responsibility === "not_applicable"}
                    onChange={(e) => setDraft((d) => ({ ...d, provider_statement: e.target.value }))} />
        </Field>
        <Field id="pm-customer" label="What we do">
          <textarea id="pm-customer" className="input input-sm min-h-[64px]" value={draft.customer_statement}
                    disabled={draft.responsibility === "provider" || draft.responsibility === "not_applicable"}
                    onChange={(e) => setDraft((d) => ({ ...d, customer_statement: e.target.value }))} />
        </Field>
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button size="sm" variant="primary" disabled={busy || !draft.responsibility}
                onClick={() => onSave({ control: row.control, ...draft })}>
          {busy ? "Saving…" : "Save and next"}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setI((x) => x + 1)} disabled={busy}>Skip</Button>
      </div>
    </motion.div>
  );
}

/** Matched rows show text plus Change, not a picker, so a 200-row import does not render 200 searchable lists. */
function ImportControlCell({ r, fw, controls, open, onOpen, onClose, onPick }) {
  const chosen = r.control_id ? controls.find((c) => c.id === r.control_id) : null;
  const pickerId = `import-control-${r.key}`;
  const changeRef = useRef(null);
  // The focused button is gone after the swap: focus moves to the search after Change, back to Change after a pick or Keep.
  const focusTo = useRef(null);
  useEffect(() => {
    if (focusTo.current === "picker") document.getElementById(pickerId)?.focus();
    else if (focusTo.current === "change") changeRef.current?.focus();
    focusTo.current = null;
  }, [open, r.control_id, pickerId]);
  const current = chosen ? (
    <span className="min-w-0 truncate"><span className="font-mono text-accent">{chosen.label}</span>: {chosen.title}</span>
  ) : null;
  const linkClass = "shrink-0 text-2xs text-muted underline underline-offset-4 hover:text-ink";
  if (chosen && !open) {
    return (
      <div className="flex items-baseline gap-2">
        {current}
        <button ref={changeRef} type="button" className={linkClass} aria-label={`Change the control for line ${r.line}`}
                onClick={() => { focusTo.current = "picker"; onOpen(); }}>
          Change
        </button>
      </div>
    );
  }
  return (
    <div className="space-y-1.5">
      {chosen ? (
        <div className="flex items-baseline gap-2">
          {current}
          <button type="button" className={linkClass} aria-label={`Keep ${chosen.label} for line ${r.line}`}
                  onClick={() => { focusTo.current = "change"; onClose(); }}>
            Keep
          </button>
        </div>
      ) : null}
      <ControlPicker
        id={pickerId}
        label={`Control for line ${r.line}`}
        placeholder={chosen ? "Find a different control" : "Not matched, find a control"}
        controls={controls}
        framework={fw}
        onPick={(c) => { focusTo.current = "change"; onPick(c); }}
      />
    </div>
  );
}

function ImportWizard({ vendor, framework, frameworks = [], controls, busy, onConfirm, onCancel, setMsg }) {
  const fileRef = useRef(null);
  const [parsing, setParsing] = useState(false);
  const [review, setReview] = useState(null);
  const [openKeys, setOpenKeys] = useState(() => new Set());
  // A bare "6.1" matches several frameworks: only the person knows which, unless there is exactly one.
  const [fw, setFw] = useState(framework || (frameworks.length === 1 ? frameworks[0][0] : ""));

  async function parse(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !fw) return;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("framework", fw);
    setParsing(true);
    try {
      const { data } = await api.post(`/vendors/${vendor.id}/matrix/parse/`, fd);
      setReview({
        ...data,
        file_name: file.name,
        rows: data.rows.map((r, i) => ({ ...r, key: i, include: r.matched && !!r.responsibility })),
      });
      setOpenKeys(new Set());
    } catch (err) {
      setMsg({ ok: false, text: errorText(err, "Couldn't read that file.") });
    } finally {
      setParsing(false);
    }
  }
  const patch = (key, p) => setReview((cur) => ({ ...cur, rows: cur.rows.map((r) => (r.key === key ? { ...r, ...p } : r)) }));
  const closeKey = (key) => setOpenKeys((cur) => { const next = new Set(cur); next.delete(key); return next; });
  const pickControl = (key, c) => {
    patch(key, { control_id: c.id, matched: true, include: true });
    closeKey(key);
  };
  const ready = review ? review.rows.filter((r) => r.include && r.control_id && r.responsibility) : [];

  return (
    <div className="rounded-xl border border-line bg-surface-2 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-[13px] font-medium text-ink">Import {vendor.name}'s responsibility matrix</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="import-framework" className="sr-only">Framework in the file</label>
          <select
            id="import-framework"
            className="input input-sm w-44"
            value={fw}
            onChange={(e) => { setFw(e.target.value); setReview(null); }}
            disabled={parsing || busy}
          >
            <option value="">Framework in the file…</option>
            {frameworks.map(([k, name]) => <option key={k} value={k}>{name}</option>)}
          </select>
          <input ref={fileRef} type="file" accept=".csv,.xlsx" className="hidden" onChange={parse} aria-label="Matrix file" />
          <Button size="sm" variant="primary" onClick={() => fileRef.current?.click()} disabled={parsing || busy || !fw}
                  icon={<FileUpIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />}>
            {parsing ? "Reading…" : review ? "Choose another file" : "Choose file"}
          </Button>
          <Button size="sm" variant="ghost" onClick={onCancel} disabled={busy}>Cancel</Button>
        </div>
      </div>

      {review ? (
        <div className="mt-4 space-y-3">
          {review.summary?.error ? <p className="notice notice-err" role="alert">{review.summary.error}</p> : null}
          {review.summary?.truncated ? (
            <p className="notice notice-warn" role="status">
              Only the first {review.summary.row_limit} rows were read. Split the file and import the rest separately.
            </p>
          ) : null}
          <div className="flex flex-wrap gap-1.5" aria-label="How the columns were read">
            {review.columns.map((c) => (
              <Badge key={c.index} tone={c.role ? (c.role === "control" ? "accent" : "info") : "faint"}>
                {c.column}: {c.role ? c.role.replace("_", " ") : "ignored"}
              </Badge>
            ))}
          </div>
          {!review.summary?.error ? (
            <>
              <div className="flex flex-wrap gap-3">
                <Label>{review.summary.total} rows</Label>
                <Label>{review.summary.matched} matched a control</Label>
                <Label className={review.summary.unmatched ? "text-warning" : ""}>{review.summary.unmatched} unmatched</Label>
                <Label className={review.summary.unrecognised_responsibility ? "text-warning" : ""}>
                  {review.summary.unrecognised_responsibility} without a recognised responsibility
                </Label>
                {review.summary.repeated?.length ? (
                  <Label className="text-warning">
                    On more than one line, keep one: {review.summary.repeated.join(", ")}
                  </Label>
                ) : null}
              </div>
              <div className="max-h-[420px] overflow-auto rounded-lg border border-line bg-surface">
                <table className="w-full text-xs">
                  <thead className="sticky top-0 bg-surface-2">
                    <tr>
                      <th className="px-2 py-1.5 text-left font-normal text-faint" scope="col">Use</th>
                      <th className="px-2 py-1.5 text-left font-normal text-faint" scope="col">Their ref</th>
                      <th className="px-2 py-1.5 text-left font-normal text-faint" scope="col">Control</th>
                      <th className="px-2 py-1.5 text-left font-normal text-faint" scope="col">Responsibility</th>
                      <th className="px-2 py-1.5 text-left font-normal text-faint" scope="col">Provider statement</th>
                      <th className="px-2 py-1.5 text-left font-normal text-faint" scope="col">Customer statement</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {review.rows.map((r) => (
                      <tr key={r.key} className={cn(!r.matched && "bg-warning/[0.06]")}>
                        <td className="px-2 py-1.5">
                          <input
                            type="checkbox"
                            checked={r.include}
                            aria-label={`Import line ${r.line}`}
                            onChange={(e) => patch(r.key, { include: e.target.checked })}
                          />
                        </td>
                        <td className="px-2 py-1.5 font-mono text-muted">{r.raw_ref}</td>
                        <td className="px-2 py-1.5">
                          <ImportControlCell
                            r={r} fw={fw} controls={controls} open={openKeys.has(r.key)}
                            onOpen={() => setOpenKeys((cur) => new Set(cur).add(r.key))}
                            onClose={() => closeKey(r.key)}
                            onPick={(c) => pickControl(r.key, c)}
                          />
                        </td>
                        <td className="px-2 py-1.5">
                          <select
                            className={cn("input input-sm", !r.responsibility && "border-warning")}
                            aria-label={`Responsibility for line ${r.line}`}
                            value={r.responsibility || ""}
                            onChange={(e) =>
                              patch(r.key, { responsibility: e.target.value || null, include: !!e.target.value && !!r.control_id })
                            }
                          >
                            <option value="">Not recognised, choose</option>
                            {RESP.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                          </select>
                        </td>
                        <td className="px-2 py-1.5">
                          <input
                            className="input input-sm"
                            aria-label={`Provider statement for line ${r.line}`}
                            value={r.provider_statement}
                            onChange={(e) => patch(r.key, { provider_statement: e.target.value })}
                          />
                        </td>
                        <td className="px-2 py-1.5">
                          <input
                            className="input input-sm"
                            aria-label={`Customer statement for line ${r.line}`}
                            value={r.customer_statement}
                            onChange={(e) => patch(r.key, { customer_statement: e.target.value })}
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="flex items-center gap-3">
                <Button
                  size="sm"
                  variant="primary"
                  disabled={busy || ready.length === 0}
                  onClick={() =>
                    onConfirm(
                      ready.map((r) => ({
                        control: r.control_id,
                        responsibility: r.responsibility,
                        provider_statement: r.provider_statement,
                        customer_statement: r.customer_statement,
                      })),
                      {
                        layout: review.columns.map((c) => ({ name: c.column, role: c.role, index: c.index })),
                        layout_name: review.file_name || "",
                        framework: fw,
                      },
                    )
                  }
                >
                  {busy ? "Importing…" : `Import ${count(ready.length, "row")}`}
                </Button>
              </div>
            </>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function MatrixTab({ vendor, canManage, intent, onIntentDone, setMsg, onChanged, ask, onDirty }) {
  const [data, setData] = useState(null);
  const [fw, setFw] = useState("");
  const [q, setQ] = useState("");
  const [onlyUnstated, setOnlyUnstated] = useState(false);
  const [edits, setEdits] = useState({});
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState(null);
  const [loadErr, setLoadErr] = useState(false);

  async function load() {
    setLoadErr(false);
    try {
      const { data: d } = await api.get(`/vendors/${vendor.id}/matrix/`);
      setData(d);
    } catch {
      setData(null);
      setLoadErr(true);
    }
  }
  useEffect(() => { setEdits({}); load(); /* eslint-disable-line react-hooks/exhaustive-deps */ }, [vendor.id]);
  useEffect(() => { if (intent) { setMode(intent); onIntentDone(); } }, [intent, onIntentDone]);

  const frameworks = useMemo(() => {
    const seen = new Map();
    for (const r of data?.rows || []) if (!seen.has(r.framework)) seen.set(r.framework, r.framework_name || r.framework);
    return Array.from(seen.entries());
  }, [data]);
  const names = useMemo(() => Object.fromEntries(frameworks), [frameworks]);
  const controls = useMemo(
    () => (data?.rows || []).map((r) => ({ id: r.control, label: r.control_id, title: r.title, framework: r.framework })),
    [data]
  );
  const merged = useMemo(
    () => (data?.rows || []).map((r) => ({ ...r, ...(edits[r.control] || {}), dirty: !!edits[r.control] })),
    [data, edits]
  );
  const visible = useMemo(() => merged.filter((r) =>
    (!fw || r.framework === fw)
    && (!onlyUnstated || !r.responsibility)
    && (!q || `${r.control_id} ${r.title}`.toLowerCase().includes(q.toLowerCase()))
  ), [merged, fw, onlyUnstated, q]);
  const unstated = merged.filter((r) => !r.responsibility && (!fw || r.framework === fw));
  const dirtyCount = Object.keys(edits).length;
  // The page asks before it leaves this tab or this vendor with changes unsaved.
  useEffect(() => {
    onDirty?.(dirtyCount > 0);
    return () => onDirty?.(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dirtyCount > 0]);
  // A statement with nothing to belong to: the server refuses it, so say so first.
  const orphaned = merged.filter(
    (r) => r.dirty && !r.responsibility && ((r.provider_statement || "").trim() || (r.customer_statement || "").trim())
  );

  const edit = (control, patch) => setEdits((cur) => {
    const base = data.rows.find((r) => r.control === control) || {};
    return {
      ...cur,
      [control]: {
        responsibility: base.responsibility,
        provider_statement: base.provider_statement,
        customer_statement: base.customer_statement,
        ...(cur[control] || {}),
        ...patch,
      },
    };
  });

  async function put(rows, source = "manual", okText, extra = {}) {
    setBusy(true);
    try {
      await api.put(`/vendors/${vendor.id}/matrix/`, { rows, source, ...extra });
      await load();
      onChanged();
      if (okText) setMsg({ ok: true, text: okText });
      return true;
    } catch (e) {
      setMsg({ ok: false, text: errorText(e, "Couldn't save the matrix.") });
      return false;
    } finally {
      setBusy(false);
    }
  }
  const saveEdits = async () => {
    const rows = Object.entries(edits).map(([control, e]) => ({ control: Number(control), ...e }));
    if (await put(rows, "manual", `${count(rows.length, "control")} saved.`)) setEdits({});
  };
  // Clearing a stated responsibility deletes its row and statements, so saving that asks first.
  const cleared = Object.entries(edits).filter(
    ([control, e]) => !e.responsibility && (data?.rows || []).some((r) => String(r.control) === control && r.responsibility)
  ).length;
  const askSave = () =>
    cleared
      ? ask({
          title: `Remove ${cleared === 1 ? "this row" : `${cleared} rows`} from the matrix?`,
          description: "The responsibility and its statements are deleted.",
          confirmLabel: "Remove",
          onConfirm: async () => { await saveEdits(); },
        })
      : saveEdits();
  const [exporting, setExporting] = useState(false);
  async function exportMatrix(theirLayout = false) {
    setMsg(null);
    setExporting(true);
    try {
      // What the screen shows: the framework chosen in the filter, when one is.
      const only = fw ? `?framework=${encodeURIComponent(fw)}` : "";
      await downloadFile(
        `/vendors/${vendor.id}/matrix/export/${theirLayout ? "?layout=vendor" : only}`,
        `responsibility-matrix-${slug(vendor.name)}${theirLayout ? "-their-layout" : ""}.csv`,
      );
    } catch (e) {
      setMsg({ ok: false, text: errorText(e, "Couldn't export the responsibility matrix.") });
    } finally {
      setExporting(false);
    }
  }

  if (loadErr) return <Panel><LoadError what="The responsibility matrix" onRetry={load} /></Panel>;
  if (!data) return <Panel><Loading /></Panel>;
  const s = data.summary;

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <StatCard label="Controls in scope" value={s.controls} />
        <StatCard
          label="Stated"
          value={s.stated}
          tone="success"
          detail={`${s.controls ? Math.round((s.stated / s.controls) * 100) : 0}% of the matrix`}
        >
          <Meter value={s.stated} total={s.controls || 1} tone="success" className="mt-2" ariaLabel="Matrix completion" />
        </StatCard>
        <StatCard label="Unstated" value={s.unstated} tone={s.unstated ? "warning" : "muted"} />
      </div>

      {mode === "prompt" ? (
        <PromptMode rows={unstated} vendorName={vendor.name} busy={busy}
                    onSave={(row) => put([row], "manual")} onDone={() => setMode(null)} />
      ) : mode === "import" ? (
        <ImportWizard
          vendor={vendor}
          framework={fw}
          frameworks={frameworks}
          controls={controls}
          busy={busy}
          setMsg={setMsg}
          onCancel={() => setMode(null)}
          onConfirm={(rows, extra) => {
            const run = async () => {
              if (await put(rows, "import", `${count(rows.length, "row")} imported from ${vendor.name}'s matrix.`, extra)) setMode(null);
            };
            // A control that already has a statement takes the imported one, so importing over some asks first.
            const replaced = rows.filter((r) => data.rows.some((m) => m.control === r.control && m.responsibility)).length;
            if (!replaced) return run();
            return ask({
              title: `Replace ${replaced === 1 ? "1 stated responsibility" : `${replaced} stated responsibilities`}?`,
              description: "Controls that already have a statement take the imported one instead.",
              confirmLabel: "Import",
              onConfirm: run,
            });
          }}
        />
      ) : null}

      <Panel className="overflow-hidden">
        <PanelHeader className="flex-wrap" title="Shared responsibility matrix" meta={`${visible.length} of ${merged.length} controls`}>
          <div className="flex flex-wrap items-center gap-2">
            {canManage ? (
              <>
                <Button
                  size="sm"
                  variant={mode === "prompt" ? "secondary" : "primary"}
                  disabled={busy || unstated.length === 0}
                  onClick={() => setMode(mode === "prompt" ? null : "prompt")}
                  icon={<SparklesIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />}
                >
                  Fill in responsibilities{unstated.length ? ` (${unstated.length})` : ""}
                </Button>
                <Button
                  size="sm"
                  variant={mode === "import" ? "secondary" : "ghost"}
                  disabled={busy}
                  onClick={() => setMode(mode === "import" ? null : "import")}
                  icon={<FileUpIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />}
                >
                  Import CSV/XLSX
                </Button>
              </>
            ) : null}
            <Button size="sm" variant="ghost" disabled={exporting} onClick={() => exportMatrix()}
                    icon={<DownloadIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />}>
              Export CSV
            </Button>
            {vendor.matrix_layout ? (
              <Button size="sm" variant="ghost" title={`Columns from ${vendor.matrix_layout.file || "their last file"}`}
                      disabled={exporting} onClick={() => exportMatrix(true)}
                      icon={<DownloadIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />}>
                Export in their layout
              </Button>
            ) : null}
          </div>
        </PanelHeader>
        <div className="flex flex-wrap items-center gap-2 border-b border-line bg-surface-2 px-5 py-2.5">
          <label htmlFor="matrix-framework" className="sr-only">Framework</label>
          <select id="matrix-framework" className="input input-sm w-auto min-w-[220px]" value={fw}
                  onChange={(e) => setFw(e.target.value)}>
            <option value="">All frameworks</option>
            {frameworks.map(([k, name]) => <option key={k} value={k}>{name}</option>)}
          </select>
          <Chip active={onlyUnstated} onClick={() => setOnlyUnstated((x) => !x)} tone="warning">Unstated only</Chip>
          <label htmlFor="matrix-search" className="sr-only">Search controls</label>
          <input
            id="matrix-search"
            className="input input-sm ml-auto w-56"
            placeholder="Search controls…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-xs">
            <thead className="bg-surface-2">
              <tr>
                <th className="px-4 py-2 text-left font-normal text-faint" scope="col">Control</th>
                <th className="px-2 py-2 text-left font-normal text-faint" scope="col">Responsibility</th>
                <th className="px-2 py-2 text-left font-normal text-faint" scope="col" colSpan={2}>Statements</th>
                <th className="px-2 py-2 text-left font-normal text-faint" scope="col">Source</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {visible.length === 0 ? (
                <tr><td colSpan={5}>
                  {fw || onlyUnstated || q ? (
                    <Empty
                      title="No controls match"
                      action={<Button size="sm" onClick={() => { setFw(""); setOnlyUnstated(false); setQ(""); }}>Clear filters</Button>}
                    />
                  ) : (
                    <Empty title="No controls in scope" />
                  )}
                </td></tr>
              ) : visible.map((r) => (
                <tr
                  key={r.control}
                  className={cn("align-top transition-colors duration-150 hover:bg-surface-2", r.dirty && "bg-accent/[0.04]")}
                >
                  <td className="w-[280px] px-4 py-2">
                    <span className="block font-mono text-[11px] text-muted">{names[r.framework] || r.framework} · {r.control_id}</span>
                    <span className="block text-[13px] text-ink">{r.title}</span>
                  </td>
                  <td className="w-[230px] px-2 py-2">
                    {canManage ? (
                      <RespPicker
                        compact
                        label={`Responsibility for ${r.control_id}`}
                        value={r.responsibility}
                        disabled={busy}
                        onChange={(v) => edit(r.control, { responsibility: v })}
                      />
                    ) : r.responsibility ? (
                      <Badge tone={RESP_TONE[r.responsibility]}>{RESP_LABEL[r.responsibility]}</Badge>
                    ) : (
                      <span className="text-faint">-</span>
                    )}
                  </td>
                  <td className="px-2 py-2" colSpan={2}>
                    {canManage ? (
                      <label htmlFor={`matrix-provider-${r.control}`} className="field-label">{vendor.name} does</label>
                    ) : (
                      <Label as="p">{vendor.name} does</Label>
                    )}
                    {canManage ? (
                      <textarea id={`matrix-provider-${r.control}`} aria-label={`${vendor.name} does for ${r.control_id}`}
                                className="input input-sm min-h-[40px] w-full" rows={1} value={r.provider_statement || ""} disabled={busy}
                                onChange={(e) => edit(r.control, { provider_statement: e.target.value })} />
                    ) : <span className="block whitespace-pre-line text-muted">{r.provider_statement || "-"}</span>}
                    {canManage ? (
                      <label htmlFor={`matrix-customer-${r.control}`} className="field-label mt-2">We do</label>
                    ) : (
                      <Label as="p" className="mt-2">We do</Label>
                    )}
                    {canManage ? (
                      <textarea id={`matrix-customer-${r.control}`} aria-label={`We do for ${r.control_id}`}
                                className="input input-sm min-h-[40px] w-full" rows={1} value={r.customer_statement || ""} disabled={busy}
                                onChange={(e) => edit(r.control, { customer_statement: e.target.value })} />
                    ) : <span className="block whitespace-pre-line text-muted">{r.customer_statement || "-"}</span>}
                  </td>
                  <td className="w-[90px] px-2 py-2">
                    {r.dirty ? <Badge tone="accent">Unsaved</Badge> : r.source ? <Badge tone="faint">{SOURCE_LABEL[r.source] || r.source}</Badge> : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {canManage && dirtyCount > 0 ? (
          <div className="flex flex-wrap items-center gap-3 border-t border-line bg-surface-2 px-5 py-3">
            <Button size="sm" variant="primary" disabled={busy || orphaned.length > 0} onClick={askSave}>
              {busy ? "Saving…" : `Save ${count(dirtyCount, "change")}`}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={busy}
              onClick={() => ask({
                title: "Discard changes?",
                description: `${count(dirtyCount, "unsaved change")} to this matrix will be lost.`,
                confirmLabel: "Discard changes",
                cancelLabel: "Keep editing",
                onConfirm: () => setEdits({}),
              })}
            >
              Discard changes
            </Button>
            {orphaned.length ? (
              <span className="text-xs text-warning" role="status">
                {orphaned.map((r) => r.control_id).join(", ")}: pick a responsibility for the statement, or clear it.
              </span>
            ) : null}
          </div>
        ) : null}
      </Panel>
    </div>
  );
}

export default function Vendors({ me }) {
  const { ask, confirmDialog } = useConfirm();
  // Responsibilities changed on the matrix and not saved yet. Leaving the tab or the vendor drops them, so both ask.
  const unsaved = useRef(false);
  function leaveUnsaved(go) {
    if (!unsaved.current) {
      go();
      return;
    }
    ask({
      title: "Discard changes?",
      description: "The responsibilities you changed and have not saved will be lost.",
      confirmLabel: "Discard changes",
      cancelLabel: "Keep editing",
      onConfirm: () => { unsaved.current = false; go(); },
    });
  }
  const [params, setParams] = useSearchParams();
  const { pathname } = useLocation();
  const [vendors, setVendors] = useState(null);
  const [vendorsErr, setVendorsErr] = useState(false);
  const [selectedId, setSelectedId] = useState(() => Number(params.get("vendor")) || null);
  const [detail, setDetail] = useState(null);
  const [detailErr, setDetailErr] = useState(false);
  const [tab, setTab] = useState(() => (TABS.some((t) => t.id === params.get("tab")) ? params.get("tab") : "overview"));
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const [creating, setCreating] = useState(false);
  const [filter, setFilter] = useState({ q: "", tier: "" });
  const [users, setUsers] = useState([]);
  const [docs, setDocs] = useState(null);
  const [choicesErr, setChoicesErr] = useState(false);
  const [viewing, setViewing] = useState(null);
  const [intent, setIntent] = useState(null);
  const canManage = !!(me?.is_superuser || me?.capabilities?.manage_frameworks);
  // me.pro.features comes from an add-on; it is absent on a core-only install, so the portfolio link is not drawn.
  const hasPortfolio = Array.isArray(me?.pro?.features) && me.pro.features.includes("tprm.advanced");
  // The New vendor button is hidden while the form is open: focus returns to it when the form closes.
  const registerRef = useRef(null);
  const wasCreating = useRef(false);
  useEffect(() => {
    if (wasCreating.current && !creating) registerRef.current?.focus();
    wasCreating.current = creating;
  }, [creating]);

  // What is selected when a reload runs, not when the write behind it began: a slow save must neither pull the
  // selection back nor put the previous selection's rows under the one now on screen.
  const selectedNow = useRef(selectedId);
  selectedNow.current = selectedId;
  // `asked` names a vendor to show (one just made); otherwise the one selected once the list is back, which a click made
  // while the list was on its way has changed. Resolves to the id it leaves selected.
  async function loadVendors(asked) {
    const rows = await fetchAll("/vendors/");
    const keep = asked ?? selectedNow.current;
    setVendors(rows);
    setVendorsErr(false);
    const next = rows.find((v) => v.id === keep) || rows[0] || null;
    setSelectedId(next ? next.id : null);
    return next ? next.id : null;
  }
  // A failed load must not read as an empty register: vendorsErr holds the zeros back until a load succeeds.
  function loadRegister() {
    return loadVendors().catch((e) => {
      setVendors([]);
      setVendorsErr(true);
      setMsg({ ok: false, text: errorText(e, "Couldn't load the vendor register.") });
    });
  }
  // A slower reply for a vendor the user has moved off must not overwrite the one now on screen.
  const detailWanted = useRef(null);
  async function loadDetail(id) {
    detailWanted.current = id;
    setDetailErr(false);
    try {
      const { data } = await api.get(`/vendors/${id}/`);
      if (detailWanted.current === id) setDetail(data);
    } catch {
      if (detailWanted.current !== id) return;
      setDetail(null);
      setDetailErr(true);
    }
  }

  // A failed load of the pick lists must not read as "nobody to assign" or "nothing uploaded".
  function loadChoices() {
    setChoicesErr(false);
    fetchAll("/users/").then((u) => setUsers(u.filter((x) => x.is_active))).catch(() => setChoicesErr(true));
    api.get("/control-evidence/choices/").then((r) => setDocs(r.data.documents || []))
      .catch(() => { setDocs([]); setChoicesErr(true); });
  }
  useEffect(() => {
    loadRegister();
    if (canManage) loadChoices();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    if (selectedId) loadDetail(selectedId);
    else { detailWanted.current = null; setDetail(null); }
  }, [selectedId]);

  // Deep links from the notification tray: /vendors?vendor=3&tab=matrix.
  useEffect(() => {
    const v = Number(params.get("vendor")) || null;
    const t = TABS.some((x) => x.id === params.get("tab")) ? params.get("tab") : null;
    if (v && v !== selectedId) setSelectedId(v);
    if (t && t !== tab) setTab(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params]);
  useEffect(() => {
    // The router changes the address before it draws the next page: a replace from here in that moment would send
    // the person back to the vendors they just left.
    if (window.location.pathname !== pathname) return;
    const next = new URLSearchParams();
    if (selectedId) next.set("vendor", String(selectedId));
    if (tab !== "overview") next.set("tab", tab);
    if (next.toString() !== params.toString()) setParams(next, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId, tab]);

  async function act(fn, okText, failText = "Couldn't finish that. Try again.") {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      if (okText) setMsg({ ok: true, text: okText });
      return true;
    } catch (e) {
      setMsg({ ok: false, text: errorText(e, failText) });
      return false;
    } finally {
      setBusy(false);
    }
  }
  // The vendor selected once the write is done: `selectedId` here is the one this render saw, and a person who moved
  // to another vendor while it ran would get the previous vendor's detail drawn back under the new selection.
  const refresh = async () => {
    const id = await loadVendors();
    if (id) await loadDetail(id);
  };
  // The one way a questionnaire awaiting review is given an outcome, from either tab; the API records who reviewed it.
  const recordOutcome = (r, result, label) =>
    act(async () => {
      await api.patch(`/vendor-assessments/${r.id}/`, { result });
      await refresh();
    }, `Outcome recorded: ${label.toLowerCase()}.`, "Couldn't record the outcome.");

  const filtered = useMemo(() => (vendors || []).filter((v) =>
    (!filter.tier || v.tier === filter.tier)
    && (!filter.q || `${v.name} ${v.category} ${v.data_handled}`.toLowerCase().includes(filter.q.toLowerCase()))
  ), [vendors, filter]);
  const counts = useMemo(() => {
    const out = { critical: 0, high: 0, moderate: 0, low: 0 };
    for (const v of vendors || []) out[v.risk_rating] = (out[v.risk_rating] || 0) + 1;
    return out;
  }, [vendors]);

  const openAssessmentDoc = (r) => setViewing({
    title: r.document_name, subtitle: `${KIND_LABEL[r.kind] || r.kind} · ${detail?.name}`,
    previewUrl: `/documents/${r.document}/preview/`, downloadUrl: `/documents/${r.document}/download/`, filename: r.document_name,
    facts: [
      { label: "Filed as", value: KIND_LABEL[r.kind] || r.kind },
      { label: "Issued", value: fmtDate(r.issued_at) },
      { label: "Expires", value: fmtDate(r.expires_at) },
    ],
  });

  if (vendors === null) return <PanelTransition><Panel><Loading /></Panel></PanelTransition>;

  const needsMatrix = detail && detail.control_count === 0 && detail.status !== "offboarded";
  const detailPosture = POSTURE[detail?.assurance?.posture] || POSTURE.none;

  return (
    <PanelTransition>
      {confirmDialog}
      <div className="grid gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
        <div className="flex flex-col gap-4">
          <Panel className="overflow-hidden">
            <PanelHeader title="Vendor register" meta={vendorsErr ? "- total" : `${vendors.length} total`}
                         className={hasPortfolio ? "flex-wrap gap-y-1" : undefined}>
              {/* Hidden while the form is open: a second click would close it and throw away what was typed. */}
              {canManage && !creating ? (
                <Button ref={registerRef} size="sm" variant="primary" onClick={() => setCreating(true)}>
                  New vendor
                </Button>
              ) : null}
              {hasPortfolio ? (
                <div className="basis-full text-xs">
                  <Link to="/pro/tprm" className="text-xs text-muted underline underline-offset-4 hover:text-ink">Portfolio view</Link>
                </div>
              ) : null}
            </PanelHeader>
            {canManage && creating ? (
              <div className="border-b border-line bg-surface-2 px-4 py-4">
                <VendorForm users={users} busy={busy} submitLabel="Create vendor" autoFocus onCancel={() => setCreating(false)}
                            onSubmit={(body) => act(async () => {
                              const { data } = await api.post("/vendors/", body);
                              setCreating(false);
                              await loadVendors(data.id);
                              setTab("matrix");
                              setIntent("prompt");
                            }, "Vendor created.", "Couldn't create the vendor.")} />
              </div>
            ) : null}
            <div className="space-y-2 border-b border-line bg-surface-2 px-3 py-2.5">
              <label htmlFor="vendor-search" className="sr-only">Search vendors</label>
              <input
                id="vendor-search"
                className="input input-sm"
                placeholder="Search vendors, categories or data they touch"
                value={filter.q}
                onChange={(e) => setFilter((f) => ({ ...f, q: e.target.value }))}
              />
              <div className="flex flex-wrap gap-1">
                <Chip active={!filter.tier} onClick={() => setFilter((f) => ({ ...f, tier: "" }))}>All</Chip>
                {TIERS.map(([k, l]) => (
                  <Chip
                    key={k}
                    active={filter.tier === k}
                    tone={TIER_TONE[k]}
                    onClick={() => setFilter((f) => ({ ...f, tier: f.tier === k ? "" : k }))}
                  >
                    {l}
                  </Chip>
                ))}
              </div>
            </div>
            {vendorsErr ? (
              <LoadError what="The vendor register" onRetry={() => { setMsg(null); loadRegister(); }} />
            ) : filtered.length === 0 ? (
              <Empty
                title={vendors.length ? "No vendors match" : "No vendors yet"}
                action={
                  vendors.length ? (
                    <Button size="sm" onClick={() => setFilter({ q: "", tier: "" })}>Clear filters</Button>
                  ) : canManage && !creating ? (
                    <Button size="sm" variant="primary" onClick={() => setCreating(true)}>New vendor</Button>
                  ) : null
                }
              />
            ) : (
              <ul className="max-h-[60vh] divide-y divide-line overflow-y-auto">
                {filtered.map((v) => {
                  const rating = RATING[v.risk_rating] || RATING.moderate;
                  return (
                    <li key={v.id}>
                      <button
                        type="button"
                        onClick={() => leaveUnsaved(() => { setSelectedId(v.id); setTab("overview"); })}
                        aria-current={v.id === selectedId || undefined}
                        className={cn(
                          "block w-full px-4 py-3 text-left transition-colors duration-150 ease-out",
                          v.id === selectedId ? "bg-accent/10" : "hover:bg-surface-2"
                        )}
                      >
                        <span className="flex items-center gap-2">
                          <Building2Icon className="h-3.5 w-3.5 shrink-0 text-faint" strokeWidth={2} aria-hidden="true" />
                          <span className="block truncate text-[13px] font-medium text-ink">{v.name}</span>
                        </span>
                        <span className="mt-1 flex flex-wrap items-center gap-1.5">
                          <Badge tone={TIER_TONE[v.tier]}>Tier: {TIER_LABEL[v.tier] || v.tier}</Badge>
                          <Badge tone={rating.tone} dot>{rating.label} risk</Badge>
                          {v.control_count === 0 && v.status !== "offboarded" ? <Badge tone="warning">No matrix</Badge> : null}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </Panel>

          <Panel className="p-4">
            <Label className="mb-2 block">Risk mix</Label>
            <ul className="space-y-1.5">
              {Object.entries(RATING).map(([k, r]) => (
                <li key={k} className="flex items-center gap-2 text-xs">
                  <span className="h-2 w-2 rounded-[3px]" style={{ backgroundColor: `rgb(var(--${r.tone}))` }} aria-hidden="true" />
                  <span className="flex-1 text-muted">{r.label}</span>
                  <span className="tabular font-mono text-2xs text-ink">{vendorsErr ? "-" : counts[k] || 0}</span>
                </li>
              ))}
            </ul>
          </Panel>
        </div>

        <div className="flex min-w-0 flex-col gap-4">
          {msg ? <Notice kind={msg.ok ? "ok" : "err"} onDismiss={() => setMsg(null)}>{msg.text}</Notice> : null}
          {choicesErr ? (
            <Notice kind="err">
              The people and documents to choose from could not be loaded.{" "}
              <button type="button" className="link" onClick={loadChoices}>Try again</button>
            </Notice>
          ) : null}
          {!selectedId || !detail ? (
            <Panel>
              {!selectedId ? (
                <Empty title="Select a vendor" />
              ) : detailErr ? (
                <LoadError what="This vendor" onRetry={() => loadDetail(selectedId)} />
              ) : (
                <Loading />
              )}
            </Panel>
          ) : (
            <>
              <Panel className="p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="truncate text-[15px] font-semibold text-ink">{detail.name}</h2>
                    <p className="mt-0.5 text-xs text-muted">
                      {detail.category || "Vendor"}{detail.website ? " · " : ""}
                      {detail.website ? (
                        <a
                          href={detail.website}
                          target="_blank"
                          rel="noreferrer noopener"
                          className="text-accent underline underline-offset-2 hover:opacity-80"
                        >
                          {hostOf(detail.website)}
                        </a>
                      ) : null}
                      {detail.owner_name ? ` · Relationship owner: ${detail.owner_name}` : ""}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge tone={TIER_TONE[detail.tier]}>Tier: {TIER_LABEL[detail.tier] || detail.tier}</Badge>
                    <Badge tone={detail.status === "active" ? "success" : "muted"} dot>{detail.status_display}</Badge>
                    <Badge tone={detailPosture.tone} dot>{detailPosture.label}</Badge>
                  </div>
                </div>
                {needsMatrix ? (
                  <div className="notice notice-warn mt-4 flex flex-wrap items-center justify-between gap-3" role="status">
                    <span className="font-medium">New vendor, no responsibilities stated yet.</span>
                    {canManage ? (
                      <span className="flex gap-2">
                        <Button
                          size="sm"
                          variant="primary"
                          onClick={() => { setTab("matrix"); setIntent("prompt"); }}
                        >
                          Fill in responsibilities
                        </Button>
                        <Button size="sm" onClick={() => { setTab("matrix"); setIntent("import"); }}>Import their matrix</Button>
                      </span>
                    ) : null}
                  </div>
                ) : null}
                <div className="mt-4">
                  <SegmentedControl options={TABS} value={tab} onChange={(t) => leaveUnsaved(() => setTab(t))} layoutId="vendor-tabs" ariaLabel="Vendor sections" />
                </div>
              </Panel>

              {tab === "overview" ? (
                <OverviewTab
                  key={detail.id}
                  vendor={detail}
                  users={users}
                  canManage={canManage}
                  busy={busy}
                  onSave={(body) =>
                    act(async () => {
                      await api.patch(`/vendors/${detail.id}/`, body);
                      await refresh();
                    }, "Vendor updated.", "Couldn't save the vendor.")
                  }
                  onReviewed={() =>
                    act(async () => {
                      await api.post(`/vendors/${detail.id}/mark_reviewed/`);
                      await refresh();
                    }, "Review recorded.", "Couldn't record the review.")
                  }
                />
              ) : tab === "assessments" ? (
                <AssessmentsTab
                  key={detail.id}
                  vendor={detail}
                  docs={docs}
                  canManage={canManage}
                  busy={busy}
                  onOpen={openAssessmentDoc}
                  onOutcome={recordOutcome}
                  onFile={(body) =>
                    act(async () => {
                      await api.post("/vendor-assessments/", body);
                      await refresh();
                    }, "Report added.", "Couldn't add the report.")
                  }
                  onRemove={(r, removed) =>
                    ask({
                      title: `Remove this ${KIND_LABEL[r.kind] || r.kind}?`,
                      description: `It comes off ${detail.name}'s file, and any assurance date it carried stops counting.`,
                      confirmLabel: "Remove",
                      // act() swallows failures, so a refused DELETE is rethrown to keep the dialog open with the error;
                      // a reload that fails after a successful DELETE is act's notice to report. Only a reload that
                      // took the row away moves the focus on.
                      onConfirm: async () => {
                        let refused = null;
                        const what = r.kind === "questionnaire" ? "questionnaire" : "report";
                        const gone = await act(async () => {
                          try { await api.delete(`/vendor-assessments/${r.id}/`); } catch (e) { refused = e; throw e; }
                          await refresh();
                        }, what === "questionnaire" ? "Questionnaire removed." : "Report removed.", `Couldn't remove the ${what}.`);
                        if (refused) throw new Error(errorText(refused, `Couldn't remove the ${what}.`));
                        if (gone) removed?.();
                      },
                    })
                  }
                />
              ) : tab === "questionnaire" ? (
                <QuestionnaireTab
                  key={detail.id}
                  vendor={detail}
                  canManage={canManage}
                  busy={busy}
                  act={act}
                  ask={ask}
                  refresh={refresh}
                  onOutcome={recordOutcome}
                  onSubmit={(body) =>
                    act(async () => {
                      await api.post("/vendor-assessments/", body);
                      await refresh();
                    }, "Questionnaire saved.", "Couldn't save the questionnaire.")
                  }
                />
              ) : (
                <MatrixTab
                  key={detail.id}
                  vendor={detail}
                  canManage={canManage}
                  intent={intent}
                  onIntentDone={() => setIntent(null)}
                  setMsg={setMsg}
                  onChanged={refresh}
                  ask={ask}
                  onDirty={(dirty) => { unsaved.current = dirty; }}
                />
              )}
            </>
          )}
        </div>
      </div>
      <DocumentViewer open={!!viewing} {...(viewing || {})} onClose={() => setViewing(null)} />
    </PanelTransition>
  );
}
