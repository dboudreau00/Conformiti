import { Link } from "react-router-dom";
import { ArrowUpRightIcon, CalendarClockIcon, FolderOpenIcon, PaperclipIcon, ShieldAlertIcon } from "lucide-react";
import { cn } from "../../utils/cn.js";
import { TONE_TEXT } from "../../utils/tone.js";
import { Badge } from "../ui/Badge.jsx";
import { Meter } from "../ui/Meter.jsx";
import { Label, Panel, PanelHeader } from "../ui/Panel.jsx";

const BIG = "tabular text-[32px] font-extrabold leading-none tracking-[-0.03em]";
const UNKNOWN = "Unavailable";

function Cell({ label, icon: Icon, children }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5 bg-surface px-5 py-4">
      <Label className="mb-1 flex items-center gap-2 text-[13px] text-muted">
        <Icon className="h-4 w-4 text-faint" aria-hidden="true" />
        {label}
      </Label>
      {children}
    </div>
  );
}

function ArrowLink({ to, href, children }) {
  const inner = (
    <>
      {children}
      <ArrowUpRightIcon className="h-3 w-3" strokeWidth={2} aria-hidden="true" />
    </>
  );
  return to ? (
    <Link to={to} className="link mt-auto self-start pt-2">{inner}</Link>
  ) : (
    <a href={href} className="link mt-auto self-start pt-2">{inner}</a>
  );
}

/** A figure whose source did not load shows a dash, not a zero: unknown is not empty. */
export function NeedsAttention({ overdue, due30, risks, controls, docs, docTotal }) {
  const total = controls?.total || 0;
  const withEvidence = controls?.with_evidence || 0;
  const evidencePct = total ? Math.round((withEvidence / total) * 100) : 0;
  const by = docs?.by_status || {};

  return (
    <Panel className="min-w-0 overflow-hidden">
      <PanelHeader title="Needs attention" />
      <div className="dash-cells bg-line">
        <Cell icon={CalendarClockIcon} label="Reviews overdue">
          <div className="flex items-baseline gap-2">
            <span className={cn(BIG, overdue > 0 ? cn(TONE_TEXT.danger, "drop-shadow-[0_0_14px_rgb(var(--danger)/calc(var(--fx)*0.55))]") : "text-ink")}>
              {overdue ?? "-"}
            </span>
            <span className="text-xs text-muted">overdue</span>
          </div>
          <p className="text-xs leading-snug text-muted">
            {due30 != null ? `${due30} due in the next 30 days` : UNKNOWN}
          </p>
          <ArrowLink href="#review-queue">Open the review queue</ArrowLink>
        </Cell>

        <Cell icon={ShieldAlertIcon} label="Risk posture">
          {risks ? (
            <>
              <div className="flex items-baseline gap-2">
                <span className={cn(BIG, "text-ink")}>{risks.open || 0}</span>
                <span className="text-xs text-muted">open</span>
                {risks.overdue > 0 ? (
                  <Badge tone="danger" className="ml-auto">
                    {risks.overdue} overdue
                  </Badge>
                ) : null}
              </div>
              <p className="text-xs leading-snug text-muted">
                {risks.mitigating || 0} mitigating · {risks.accepted || 0} accepted
              </p>
              <ArrowLink to="/risks">Risk register</ArrowLink>
            </>
          ) : (
            <p className="text-xs text-muted">{UNKNOWN}</p>
          )}
        </Cell>

        <Cell icon={PaperclipIcon} label="Evidence coverage">
          {controls ? (
            <>
              <div className="flex items-baseline gap-2">
                <span className={cn(BIG, "text-ink")}>{evidencePct}%</span>
                <span className="tabular text-xs text-muted">
                  {withEvidence}/{total} controls
                </span>
              </div>
              <Meter value={withEvidence} total={total} className="mt-1" delay={0.1} ariaLabel="Evidence coverage" />
              <ArrowLink to="/controls">View controls</ArrowLink>
            </>
          ) : (
            <p className="text-xs text-muted">{UNKNOWN}</p>
          )}
        </Cell>

        <Cell icon={FolderOpenIcon} label="Documents">
          <div className="flex items-baseline gap-2">
            <span className={cn(BIG, "text-ink")}>{docTotal ?? "-"}</span>
            <span className="text-xs text-muted">on file</span>
          </div>
          <p className="text-xs leading-snug text-muted">
            {docs ? `${by.approved || 0} approved · ${by.in_review || 0} in review · ${by.expired || 0} expired` : UNKNOWN}
          </p>
          <ArrowLink to="/documents">Open folders</ArrowLink>
        </Cell>
      </div>
    </Panel>
  );
}
