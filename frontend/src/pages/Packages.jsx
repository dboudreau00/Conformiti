import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  DownloadIcon,
  Loader2Icon,
  LockIcon,
  RefreshCwIcon,
  ShieldCheckIcon,
  ShieldOffIcon,
  UserPlusIcon,
  XIcon,
} from "lucide-react";
import api, { downloadFile, fetchAll } from "../api/client.js";
import DocumentViewer from "../components/documents/DocumentViewer.jsx";
import { AddControls } from "../components/packages/AddControls.jsx";
import { EvidenceChip, PbcList } from "../components/packages/PbcList.jsx";
import { PanelTransition } from "../components/layout/PanelTransition.jsx";
import { Badge } from "../components/ui/Badge.jsx";
import { Button } from "../components/ui/Button.jsx";
import { InfoTip } from "../components/ui/InfoTip.jsx";
import { ConfirmDialog, TextDialog, useConfirm } from "../components/ui/Dialog.jsx";
import { Notice } from "../components/ui/Notice.jsx";
import { Empty, Label, LoadError, Loading, Panel, PanelHeader } from "../components/ui/Panel.jsx";
import { StatCard } from "../components/ui/StatCard.jsx";
import { errorText, loadFailReason } from "../utils/a11y.js";
import { cn } from "../utils/cn.js";
import { fmtDate } from "../utils/format.js";
import { CONTROL_STATUS } from "../utils/tone.js";

const EASE = [0.23, 1, 0.32, 1];

const PACKAGE_STATUS = {
  draft: { label: "Draft", tone: "warning" },
  sealed: { label: "Sealed", tone: "success" },
  withdrawn: { label: "Withdrawn", tone: "muted" },
};

/** The package's state as a seal: a lock while it is a draft, turning while it seals, a shield once sealed (lit from
 * behind in the Conformiti packs), struck through once withdrawn. The badge beside it says the same in words. */
function SealMark({ state }) {
  const sealed = state === "sealed";
  const icon = "h-6 w-6 lg:h-10 lg:w-10";
  return (
    <div className="relative grid h-16 w-16 shrink-0 place-items-center lg:h-36 lg:w-36 lg:self-center" aria-hidden="true">
      <div
        className={cn("absolute inset-0 rounded-full transition-opacity duration-300 ease-out", sealed ? "opacity-100" : "opacity-0")}
        style={{ background: "radial-gradient(closest-side, var(--glow-a), transparent)" }}
      />
      <div
        className={cn(
          "relative grid h-14 w-14 place-items-center rounded-full ring-1 transition-colors duration-200 ease-out lg:h-28 lg:w-28",
          sealed ? "bg-success/[0.12] ring-success/50" : "bg-surface-2/60 ring-line"
        )}
      >
        <AnimatePresence mode="wait" initial={false}>
          <motion.span
            key={state}
            className="grid place-items-center"
            initial={{ opacity: 0, scale: 0.96 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.96 }}
            transition={{ duration: 0.18, ease: EASE }}
          >
            {sealed ? (
              <ShieldCheckIcon className="h-7 w-7 text-success lg:h-12 lg:w-12" strokeWidth={1.75} />
            ) : state === "sealing" ? (
              <Loader2Icon className={cn(icon, "animate-spin text-accent")} strokeWidth={1.75} />
            ) : state === "withdrawn" ? (
              <ShieldOffIcon className={cn(icon, "text-faint")} strokeWidth={1.75} />
            ) : (
              <LockIcon className={cn(icon, "text-muted")} strokeWidth={1.75} />
            )}
          </motion.span>
        </AnimatePresence>
      </div>
    </div>
  );
}

const CONCLUSION = {
  pending: { label: "Not concluded", tone: "faint" },
  no_exceptions: { label: "No exceptions", tone: "success" },
  exceptions: { label: "Exceptions noted", tone: "danger" },
  not_tested: { label: "Not tested", tone: "muted" },
};
const conclusionOf = (value) => CONCLUSION[value] || CONCLUSION.pending;

const ASSURANCE = [
  ["readiness", "Readiness assessment"],
  ["type_i", "SOC 2 Type I"],
  ["type_ii", "SOC 2 Type II"],
  ["iso_stage_1", "ISO 27001 Stage 1"],
  ["iso_stage_2", "ISO 27001 Stage 2"],
  ["iso_surveillance", "ISO 27001 surveillance"],
  ["pci_roc", "PCI DSS Report on Compliance"],
  ["internal", "Internal audit"],
];

const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;

export default function Packages({ me }) {
  const [packages, setPackages] = useState(null);
  const [listErr, setListErr] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [rows, setRows] = useState([]);
  const [grants, setGrants] = useState([]);
  const [integrity, setIntegrity] = useState(null);
  const [detailErr, setDetailErr] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [busy, setBusy] = useState(null);
  const [msg, setMsg] = useState(null);
  const [creating, setCreating] = useState(false);
  const [draft, setDraft] = useState({ name: "", engagement: "", audit_firm: "", assurance_type: "type_ii" });
  const [viewing, setViewing] = useState(null);
  // Counts up each time the empty controls list asks for the picker; AddControls opens on every increase.
  const [addRequest, setAddRequest] = useState(0);
  const [issueRequest, setIssueRequest] = useState(0);

  // Pinned evidence opens through the package's preview route: the auditor's grant, not folder permissions, admits them.
  const openEvidence = (e) => setViewing({
    title: e.document_name,
    subtitle: `Pinned v${e.pinned_version} in ${selected?.name || "this package"}`,
    previewUrl: `/package-evidence/${e.id}/preview/`,
    downloadUrl: e.download_url,
    filename: e.document_name,
    facts: [
      { label: "Pinned version", value: `v${e.pinned_version}` },
      { label: "Digest recorded at sealing (SHA-256)", value: e.content_sha256, mono: true },
    ],
  });

  const canAssemble = !!(me?.is_superuser || me?.capabilities?.manage_frameworks
    || me?.role_detail?.can_manage_frameworks);

  const selected = useMemo(
    () => (packages || []).find((p) => p.id === selectedId) || null,
    [packages, selectedId]
  );
  // The auditor this package was issued to: the only writer of results.
  const isGrantee = !!(me?.role_detail?.is_auditor
    && (selected?.live_grants || []).some((g) => g.username === me?.username));
  // What is selected when a reload runs, not when the write behind it began: a slow save must neither pull the
  // selection back nor put the previous selection's rows under the one now on screen.
  const selectedNow = useRef(selectedId);
  selectedNow.current = selectedId;
  const reloadRows = async () => {
    const id = selectedNow.current;
    if (id == null) return;
    const fresh = await fetchAll(`/package-controls/?package=${id}`);
    if (selectedNow.current === id) setRows(fresh);
  };
  const reloadGrants = async () => {
    const id = selectedNow.current;
    if (id == null) return;
    const fresh = await fetchAll(`/package-grants/?package=${id}`);
    if (selectedNow.current === id) setGrants(fresh);
  };

  // `asked` names a package to show (one just made); otherwise the one selected once the list is back, which a click made
  // while the list was on its way has changed.
  async function loadPackages(asked) {
    const data = await fetchAll("/evidence-packages/");
    const keep = asked ?? selectedNow.current;
    setPackages(data);
    setListErr(null);
    const next = data.find((p) => p.id === keep) || data[0] || null;
    setSelectedId(next ? next.id : null);
  }

  // A failed list load must not read as an empty list: listErr holds the count and empty state back until a load succeeds.
  // It is shown once, as the list's own error; a page notice on top would say it twice.
  function loadList() {
    return loadPackages().catch((e) => {
      setPackages([]);
      setListErr({ reason: loadFailReason(e) });
    });
  }

  // Choosing a package drops the last one's notice: it belongs to the package it was about.
  const pick = (id) => {
    if (id === selectedId) return;
    setMsg(null);
    setSelectedId(id);
  };

  useEffect(() => {
    loadList();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Only the latest call may write: a slow answer for a package the user left would put its rows, grants (with live Revoke
  // buttons) and verdict under the new header. A failed load is detailErr, never an empty package; only a success clears it.
  const detailSeq = useRef(0);
  async function loadDetail(id) {
    const seq = ++detailSeq.current;
    const current = () => seq === detailSeq.current;
    let controls;
    let issued;
    try {
      [controls, issued] = await Promise.all([
        fetchAll(`/package-controls/?package=${id}`),
        fetchAll(`/package-grants/?package=${id}`),
      ]);
    } catch (e) {
      if (!current()) return;
      setRows([]);
      setGrants([]);
      setDetailErr(errorText(e, "Couldn't load this package's controls and grants."));
      setDetailLoading(false);
      return;
    }
    if (!current()) return;
    setRows(controls);
    setGrants(issued);
    setDetailErr(null);
    setDetailLoading(false);
    try {
      const { data } = await api.get(`/evidence-packages/${id}/verify/`);
      if (current()) setIntegrity(data);
    } catch {
      if (current()) setIntegrity(null);
    }
  }

  // Keyed on the status too: sealing or withdrawing changes the grants and the verdict, and a withdrawn package must not
  // offer Revoke on closed grants. The verdict is cleared first so the card never shows the previous package's result.
  // A different package also starts with no rows and a loading line, so the last one's controls (with live buttons) never sit
  // under the new header and "No controls yet" never shows before the answer; a status change keeps what is on screen.
  const selectedStatus = selected?.status;
  const shownId = useRef(null);
  useEffect(() => {
    setIntegrity(null);
    if (!selectedId) {
      detailSeq.current += 1;
      shownId.current = null;
      setRows([]);
      setGrants([]);
      setDetailErr(null);
      setDetailLoading(false);
      return;
    }
    if (shownId.current !== selectedId) {
      shownId.current = selectedId;
      setRows([]);
      setGrants([]);
      setDetailErr(null);
      setDetailLoading(true);
    }
    loadDetail(selectedId);
  }, [selectedId, selectedStatus]);

  const retryDetail = () => {
    setDetailErr(null);
    setDetailLoading(true);
    loadDetail(selectedId);
  };

  async function act(kind, fn, okText) {
    setBusy(kind);
    setMsg(null);
    try {
      await fn();
      if (okText) setMsg({ ok: true, text: okText });
    } catch (e) {
      setMsg({ ok: false, text: errorText(e) });
    } finally {
      setBusy(null);
    }
  }

  const createPackage = (e) => {
    e.preventDefault();
    return act("create", async () => {
      const { data } = await api.post("/evidence-packages/", draft);
      setCreating(false);
      setDraft({ name: "", engagement: "", audit_firm: "", assurance_type: "type_ii" });
      await loadPackages(data.id);
    }, "Package created.");
  };

  const [ask, setAsk] = useState(null);

  const DEFAULT_ASSERTION =
    "Management asserts that the controls described in this package were designed and "
    + "implemented as described, and that the evidence attached is complete and accurate.";

  // Rethrows so the dialog stays open with the error in it and its text intact; act() also shows the page notice.
  const rethrowing = (kind, fn, okText) => async () => {
    let failed = null;
    await act(kind, async () => {
      try { await fn(); } catch (e) { failed = e; throw e; }
    }, okText);
    if (failed) throw new Error(errorText(failed));
  };

  const seal = () => setAsk({ kind: "seal" });
  const submitSeal = (assertion) => rethrowing("seal", async () => {
    await api.post(`/evidence-packages/${selectedId}/seal/`, { assertion });
    await loadPackages();
  }, "Sealed.")();

  const withdraw = () => setAsk({ kind: "withdraw" });
  const submitWithdraw = (reason) => rethrowing("withdraw", async () => {
    await api.post(`/evidence-packages/${selectedId}/withdraw/`, { reason });
    await loadPackages();
  }, "Withdrawn.")();

  const exportBundle = () =>
    act("export", () =>
      downloadFile(`/evidence-packages/${selectedId}/export/`,
        `${(selected?.name || "evidence-package").replace(/[^\w-]+/g, "-")}.zip`));

  const rollForward = () => setAsk({ kind: "roll" });
  const submitRollForward = (name) => rethrowing("roll", async () => {
    const { data } = await api.post(`/evidence-packages/${selectedId}/roll_forward/`, { name });
    await loadPackages(data.id);
    const skipped = (data.skipped || []).length;
    setMsg({
      ok: true,
      text: `Rolled forward into "${data.name}"${skipped ? ` (${skipped} ${skipped === 1 ? "document" : "documents"} skipped: not visible to you)` : ""}.`,
    });
  })();

  const conclude = (row, field, value) => {
    if (value === "not_tested") {
      setAsk({ kind: "not_tested", row, field });
      return undefined;
    }
    return act(`row-${row.id}`, async () => {
      await api.patch(`/package-controls/${row.id}/`, { [field]: value });
      await reloadRows();
    });
  };
  const submitNotTested = (reason) => rethrowing(`row-${ask.row.id}`, async () => {
    await api.patch(`/package-controls/${ask.row.id}/`, { [ask.field]: "not_tested", not_tested_reason: reason });
    await reloadRows();
  })();

  // Both confirmations rethrow: a refused request (a draft sealed in another tab) must show in the dialog, not close it as if it worked.
  const removeControl = (row) => rethrowing(`row-${row.id}`, async () => {
    await api.delete(`/package-controls/${row.id}/`);
    await reloadRows();
    await loadPackages();
  }, `${row.control_ref} removed from the package.`)();

  const submitRevoke = () => rethrowing(`revoke-${ask.grant.id}`, async () => {
    await api.delete(`/package-grants/${ask.grant.id}/`);
    await reloadGrants();
  }, "Access revoked.")();

  const onControlsAdded = async (data) => {
    await reloadRows();
    await loadPackages();
    const skipped = data.skipped || [];
    // The server names the control only: a document in a folder you cannot read stays unnamed.
    const controls = [...new Set(skipped.map((s) => s.control))];
    const listed = controls.slice(0, 3).join(", ");
    setMsg({
      ok: true,
      text: `${data.added} ${data.added === 1 ? "control" : "controls"} added to the package.`
        + (skipped.length
          ? ` ${skipped.length} ${skipped.length === 1 ? "document was" : "documents were"} not pinned as evidence because you cannot see ${skipped.length === 1 ? "it" : "them"} (${controls.length === 1 ? "control" : "controls"} ${listed}${controls.length > 3 ? "…" : ""}).`
          : ""),
    });
  };

  if (packages === null) {
    return (
      <PanelTransition>
        <Panel><Loading /></Panel>
      </PanelTransition>
    );
  }

  return (
    <PanelTransition>
    {/* Above both columns: on a phone the detail column stacks under the list, and a message there is off screen. */}
    {msg ? <Notice kind={msg.ok ? "ok" : "err"} className="mb-4" onDismiss={() => setMsg(null)}>{msg.text}</Notice> : null}
    <div className="grid gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
      <div className="flex flex-col gap-4">
        <Panel className="overflow-hidden">
          <PanelHeader title="All packages" meta={listErr ? "- total" : `${packages.length} total`}>
            {canAssemble && !creating ? (
              <Button size="sm" variant="primary" onClick={() => setCreating(true)}>New package</Button>
            ) : null}
          </PanelHeader>
          {/* The form opens under the header that holds its button and takes focus: below the list it mounted out of view. */}
          {canAssemble && creating ? (
            <form onSubmit={createPackage}
                  className={cn("grid gap-2.5 p-4", packages.length || listErr ? "border-b border-line" : "")}>
              <div>
                <label className="field-label" htmlFor="pkg-name">Name</label>
                <input id="pkg-name" className="input" required value={draft.name} autoFocus
                       placeholder="SOC 2 Type II fieldwork"
                       onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
              </div>
              <div>
                <label className="field-label" htmlFor="pkg-engagement">Engagement</label>
                <input id="pkg-engagement" className="input" value={draft.engagement}
                       onChange={(e) => setDraft({ ...draft, engagement: e.target.value })} />
              </div>
              <div>
                <label className="field-label" htmlFor="pkg-firm">Audit firm</label>
                <input id="pkg-firm" className="input" value={draft.audit_firm}
                       onChange={(e) => setDraft({ ...draft, audit_firm: e.target.value })} />
              </div>
              <div>
                <label className="field-label" htmlFor="pkg-assurance">Assurance type</label>
                <select id="pkg-assurance" className="input" value={draft.assurance_type}
                        onChange={(e) => setDraft({ ...draft, assurance_type: e.target.value })}>
                  {ASSURANCE.map(([value, label]) => (
                    <option key={value} value={value}>{label}</option>
                  ))}
                </select>
              </div>
              <div className="mt-1 flex gap-2">
                <Button type="submit" variant="primary" size="sm" disabled={busy === "create"}>
                  {busy === "create" ? "Creating…" : "Create package"}
                </Button>
                <Button type="button" variant="ghost" size="sm" onClick={() => setCreating(false)}>
                  Cancel
                </Button>
              </div>
            </form>
          ) : null}
          {listErr ? (
            <LoadError what="The package list" reason={listErr.reason} onRetry={() => { setMsg(null); loadList(); }} />
          ) : packages.length === 0 ? (
            creating ? null : (
              <Empty title={canAssemble ? "No packages yet" : "No packages visible to you"} />
            )
          ) : (
            <ul className="divide-y divide-line">
              {packages.map((p) => {
                const tone = PACKAGE_STATUS[p.status] || PACKAGE_STATUS.draft;
                return (
                  <li key={p.id}>
                    <button
                      type="button"
                      onClick={() => pick(p.id)}
                      aria-current={p.id === selectedId || undefined}
                      className={cn(
                        "block w-full px-4 py-3 text-left transition-colors duration-150 ease-out",
                        p.id === selectedId ? "bg-accent/10" : "hover:bg-surface-2"
                      )}
                    >
                      <span className="block truncate text-[13px] font-medium text-ink">{p.name}</span>
                      <span className="mt-1 flex items-center gap-2">
                        <Badge tone={tone.tone} dot>{tone.label}</Badge>
                        <Label>{count(p.control_count, "control", "controls")} · {p.evidence_count} evidence</Label>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>

        {/* A control owner with no package access still answers their assigned lines from here. */}
        {!canAssemble && !me?.role_detail?.is_auditor ? (
          <PbcList mine onOpen={setViewing} onMessage={setMsg} />
        ) : null}
      </div>

      <div className="flex min-w-0 flex-col gap-4">
        {!selected ? (
          <Panel>
            <Empty title="Select a package" />
          </Panel>
        ) : (
          <>
            <Panel lit className="min-w-0" bodyClassName="p-5 sm:p-6">
              <div className="flex flex-col gap-6 lg:flex-row lg:items-start">
                <div className="min-w-0 flex-1">
                  <Badge tone={(PACKAGE_STATUS[selected.status] || PACKAGE_STATUS.withdrawn).tone}>
                    {busy === "seal" ? "Sealing…" : (PACKAGE_STATUS[selected.status] || { label: selected.status }).label}
                  </Badge>
                  <h2 className="mt-3 break-words text-2xl font-extrabold leading-tight tracking-tight text-ink sm:text-3xl">{selected.name}</h2>
                  <p className="mt-1.5 text-[13px] text-muted">
                    {selected.assurance_type_display}
                    {selected.engagement ? ` · ${selected.engagement}` : ""}
                    {selected.audit_firm ? ` · ${selected.audit_firm}` : ""}
                  </p>
                  {selected.prior_package ? (
                    <p className="mt-2 text-xs text-muted">
                      Rolled forward from{" "}
                      {selected.prior_package_readable ? (
                        <button type="button" className="link" onClick={() => pick(selected.prior_package)}>
                          {selected.prior_package_name}
                        </button>
                      ) : selected.prior_package_name}
                    </p>
                  ) : null}
                  {(selected.successors || []).length ? (
                    <p className="mt-1 text-xs text-muted">
                      Rolled forward into{" "}
                      {selected.successors.map((s, i) => (
                        <span key={s.id}>
                          {i ? ", " : ""}
                          <button type="button" className="link" onClick={() => pick(s.id)}>{s.name}</button>
                        </span>
                      ))}
                    </p>
                  ) : null}

                  <div className="mt-5 grid gap-3 sm:grid-cols-3">
                    <StatCard label="Controls" value={selected.control_count} />
                    <StatCard label="Evidence" value={selected.evidence_count} />
                    <StatCard
                      label="Integrity"
                      value={integrity ? (integrity.ok ? "OK" : `${integrity.discrepancies.length} changed`) : "-"}
                      detail={integrity ? undefined : "Not checked"}
                      tone={integrity ? (integrity.ok ? "success" : "danger") : "muted"}
                    />
                  </div>
                </div>
                <div className="flex shrink-0 flex-wrap items-center gap-2 lg:w-60 lg:flex-col lg:items-stretch lg:gap-3">
                  <SealMark state={busy === "seal" ? "sealing" : selected.status} />
                  {canAssemble && selected.status === "draft" ? (
                    <Button variant="primary" onClick={seal} disabled={busy === "seal"}
                            icon={<LockIcon className="h-4 w-4" strokeWidth={2} aria-hidden="true" />}>
                      {busy === "seal" ? "Sealing…" : "Seal"}
                    </Button>
                  ) : null}
                  {selected.status !== "draft" ? (
                    <Button onClick={exportBundle} disabled={busy === "export"}
                            icon={<DownloadIcon className="h-4 w-4" strokeWidth={2} aria-hidden="true" />}>
                      {busy === "export" ? "Building…" : "Export bundle"}
                    </Button>
                  ) : null}
                  {canAssemble && selected.status === "sealed" ? (
                    <Button variant="danger" onClick={withdraw} disabled={busy === "withdraw"}>
                      Withdraw
                    </Button>
                  ) : null}
                  {canAssemble && selected.status !== "draft" ? (
                    <Button onClick={rollForward} disabled={busy === "roll"}
                            icon={<RefreshCwIcon className="h-4 w-4" strokeWidth={2} aria-hidden="true" />}>
                      {busy === "roll" ? "Rolling…" : "Roll forward"}
                    </Button>
                  ) : null}
                </div>
              </div>
              {selected.manifest_sha256 ? (
                <div className="mt-4 rounded-xl border border-line bg-surface-2 p-3">
                  <div className="flex items-center gap-1">
                    <Label as="p">Manifest digest (SHA-256)</Label>
                    <InfoTip label="Proving the bundle to the auditor">
                      {selected.signing_key_id
                        ? "Give the auditor your key fingerprint (Settings, About) through another channel, so they can tell your key from a forger's."
                        : "Send the auditor this digest through another channel. It proves the bundle they hold is the one you sealed."}
                    </InfoTip>
                  </div>
                  <p className="mt-1 break-all font-mono text-2xs text-ink">{selected.manifest_sha256}</p>
                  {selected.signing_key_id ? (
                    <p className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted">
                      <Badge tone={integrity?.signature === "invalid" ? "danger" : "success"} dot>
                        {integrity?.signature === "invalid" ? "Signature does not verify" : "Signed"}
                      </Badge>
                      <span>Ed25519, signing key <span className="font-mono text-ink">{selected.signing_key_id}</span></span>
                    </p>
                  ) : (
                    <p className="mt-2">
                      <Badge tone="warning" dot>Not signed</Badge>
                    </p>
                  )}
                </div>
              ) : null}

              {selected.assertion ? (
                <div className="mt-3">
                  <Label as="p">Management assertion</Label>
                  <p className="mt-1 whitespace-pre-line text-[13px] leading-snug text-muted">
                    {selected.assertion}
                  </p>
                  <Label as="p" className="mt-1.5">
                    {selected.asserted_by_name} · {fmtDate(selected.sealed_at)}
                  </Label>
                </div>
              ) : null}
            </Panel>

            {/* After a failed detail load neither list is known: headers show "-" (not 0) and the Issue form and picker stay closed. */}
            <Panel className="overflow-hidden">
              <PanelHeader title="Issued to" meta={detailErr || detailLoading ? "- live" : `${grants.filter((g) => g.is_live).length} live`}>
                {canAssemble && selected.status === "sealed" && !detailErr && !detailLoading ? (
                  <IssueForm key={`issue-${selected.id}`} packageId={selected.id} openRequest={issueRequest}
                             canAddAuditor={!!me?.capabilities?.manage_users} onDone={async () => {
                    await reloadGrants();
                    await loadPackages();
                  }} onError={(text) => setMsg({ ok: false, text })} />
                ) : null}
              </PanelHeader>
              {detailErr ? (
                <LoadError what="This package's access list" onRetry={retryDetail} />
              ) : detailLoading ? (
                <Loading />
              ) : grants.length === 0 ? (
                <Empty
                  title="Not issued yet"
                  action={canAssemble && selected.status === "sealed"
                    ? <Button size="sm" variant="primary" onClick={() => setIssueRequest((n) => n + 1)}>Issue</Button>
                    : null}
                />
              ) : (
                <ul className="divide-y divide-line">
                  {grants.map((g) => (
                    <li key={g.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
                      <span className="min-w-0">
                        <span className="block truncate text-[13px] font-medium text-ink">
                          {g.full_name || g.username}
                        </span>
                        <Label className="block">
                          {g.is_live ? `until ${fmtDate(g.expires_at)}` : `since ${fmtDate(g.revoked_at || g.expires_at)}`}
                          {g.access_count ? ` · ${g.access_count} ${g.access_count === 1 ? "read" : "reads"}` : ""}
                        </Label>
                      </span>
                      <span className="flex items-center gap-2">
                        <Badge tone={g.is_live ? "success" : "muted"} dot>
                          {g.is_live ? "Live" : g.revoked_at ? "Revoked" : "Expired"}
                        </Badge>
                        {canAssemble && g.is_live ? (
                          <Button size="sm" variant="ghost" onClick={() => setAsk({ kind: "revoke", grant: g })}>
                            Revoke
                          </Button>
                        ) : null}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </Panel>

            {selected.prior_package && selected.prior_package_readable
              ? <YearOverYear key={`yoy-${selected.id}`} pkg={selected} /> : null}

            <PbcList key={selected.id} pkg={selected} controls={rows}
                     canRaise={(canAssemble || isGrantee) && selected.status !== "withdrawn"}
                     canAssemble={canAssemble} onOpen={setViewing} onMessage={setMsg} />

            {canAssemble && selected.status === "draft" && !detailErr && !detailLoading ? (
              <AddControls key={`add-${selected.id}`} packageId={selected.id} inScope={rows} openRequest={addRequest}
                           onAdded={onControlsAdded} onError={(text) => setMsg({ ok: false, text })} />
            ) : null}

            <Panel className="overflow-hidden">
              <PanelHeader title="Controls in scope" meta={detailErr || detailLoading ? "- rows" : count(rows.length, "row", "rows")} />
              {detailErr ? (
                <LoadError what="This package's controls" onRetry={retryDetail} />
              ) : detailLoading ? (
                <Loading />
              ) : rows.length === 0 ? (
                <Empty
                  title="No controls yet"
                  action={canAssemble && selected.status === "draft"
                    ? <Button size="sm" variant="primary" onClick={() => setAddRequest((n) => n + 1)}>Add controls</Button>
                    : null}
                />
              ) : (
                <ul className="divide-y divide-line">
                  <AnimatePresence initial={false}>
                    {rows.map((row, i) => (
                      <motion.li
                        key={row.id}
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1 }}
                        exit={{ opacity: 0 }}
                        transition={{ duration: 0.2, ease: EASE, delay: Math.min(i, 10) * 0.02 }}
                        className="px-5 py-3.5"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <span className="min-w-0">
                            <span className="block text-[13px] font-medium text-ink">
                              <span className="font-mono text-xs text-muted">{row.control_ref}</span>{" "}
                              {row.title}
                            </span>
                            <Label className="block whitespace-normal">
                              {row.framework_name} · {row.category_name} · {row.mgmt_status_display}
                            </Label>
                          </span>
                          <span className="flex flex-wrap items-center gap-1.5">
                            <Badge tone={conclusionOf(row.design_conclusion).tone}>
                              Design: {conclusionOf(row.design_conclusion).label}
                            </Badge>
                            <Badge tone={conclusionOf(row.operating_conclusion).tone}>
                              Operating: {conclusionOf(row.operating_conclusion).label}
                            </Badge>
                          </span>
                        </div>

                        {row.evidence.length ? (
                          <ul className="mt-2 flex flex-wrap gap-1.5">
                            {row.evidence.map((e) => (
                              <li key={e.id}>
                                <EvidenceChip onClick={() => openEvidence(e)}
                                              title={`Open · v${e.pinned_version} · ${e.content_sha256.slice(0, 16)}…`}>
                                  {e.document_name}
                                </EvidenceChip>
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <Label className="mt-2 block">No evidence attached</Label>
                        )}

                        <SampleSection row={row} pkg={selected} canAssemble={canAssemble} isGrantee={isGrantee}
                                       busy={busy} act={act} reload={reloadRows} onOpen={openEvidence} />

                        {row.auditor_note ? (
                          <p className="mt-2 text-xs leading-snug text-muted">
                            <span className="text-faint">Auditor: </span>{row.auditor_note}
                          </p>
                        ) : null}
                        {row.management_response ? (
                          <p className="mt-1 text-xs leading-snug text-muted">
                            <span className="text-faint">Management: </span>{row.management_response}
                          </p>
                        ) : null}

                        <div className="mt-2.5 flex flex-wrap gap-1.5">
                          {isGrantee ? ["no_exceptions", "exceptions", "not_tested"].map((value) => (
                            <Button
                              key={value}
                              size="sm"
                              variant={row.operating_conclusion === value ? "primary" : "ghost"}
                              disabled={busy === `row-${row.id}`}
                              onClick={() => conclude(row, "operating_conclusion", value)}
                            >
                              {CONCLUSION[value].label}
                            </Button>
                          )) : null}
                          {canAssemble && row.operating_conclusion === "exceptions" && !row.risk ? (
                            <Button size="sm" variant="danger" disabled={busy === `row-${row.id}`}
                                    onClick={() => act(`row-${row.id}`, async () => {
                                      await api.post(`/package-controls/${row.id}/promote/`);
                                      await reloadRows();
                                    }, "Raised in the risk register.")}>
                              Raise as a risk
                            </Button>
                          ) : null}
                          {row.risk ? <Badge tone="info">Tracked as a risk</Badge> : null}
                          {canAssemble && selected.status === "draft" ? (
                            <Button
                              size="sm"
                              variant="ghost"
                              disabled={busy === `row-${row.id}`}
                              onClick={() => setAsk({ kind: "remove", row })}
                              aria-label={`Remove ${row.control_ref} from the package`}
                            >
                              Remove
                            </Button>
                          ) : null}
                        </div>
                      </motion.li>
                    ))}
                  </AnimatePresence>
                </ul>
              )}
            </Panel>
          </>
        )}
      </div>
    </div>
    <DocumentViewer open={!!viewing} {...(viewing || {})} onClose={() => setViewing(null)} />

    <TextDialog
      open={ask?.kind === "seal"}
      onClose={() => setAsk(null)}
      title="Seal this package"
      description="Sealing is final: the assertion is fixed in the manifest and cannot be edited."
      label="Management assertion"
      multiline
      minLength={40}
      maxLength={4000}
      initial={DEFAULT_ASSERTION}
      submitLabel="Seal"
      onSubmit={submitSeal}
    />
    <TextDialog
      open={ask?.kind === "withdraw"}
      onClose={() => setAsk(null)}
      title="Withdraw this package"
      description="Every grant is revoked and the auditor loses access at once."
      label="Reason"
      initial="Fieldwork complete"
      required={false}
      submitLabel="Withdraw"
      tone="danger-solid"
      onSubmit={submitWithdraw}
    />
    <TextDialog
      open={ask?.kind === "roll"}
      onClose={() => setAsk(null)}
      title="Roll forward"
      label="Name for the new package"
      initial={`${selected?.name || "Package"} (roll-forward)`}
      submitLabel="Create draft"
      onSubmit={submitRollForward}
    />
    <TextDialog
      open={ask?.kind === "not_tested"}
      onClose={() => setAsk(null)}
      title={`${ask?.row?.control_ref || "Control"} not tested`}
      label="Reason"
      multiline
      submitLabel="Record"
      onSubmit={submitNotTested}
    />
    <ConfirmDialog
      open={ask?.kind === "revoke"}
      onClose={() => setAsk(null)}
      title={`Revoke ${ask?.grant?.full_name || ask?.grant?.username || "this auditor"}'s access?`}
      description="They lose this package at once. Issuing it to them again restores it."
      confirmLabel="Revoke"
      onConfirm={submitRevoke}
    />
    <ConfirmDialog
      open={ask?.kind === "remove"}
      onClose={() => setAsk(null)}
      title={`Remove ${ask?.row?.control_ref} from the package?`}
      description="Its pinned evidence and any sample items listed for it are removed from this draft."
      confirmLabel="Remove"
      onConfirm={() => removeControl(ask.row)}
    />
    </PanelTransition>
  );
}

function YearOverYear({ pkg }) {
  const [diff, setDiff] = useState(null);
  const [err, setErr] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    let live = true;
    api.get(`/evidence-packages/${pkg.id}/diff/`)
      .then((r) => live && setDiff(r.data))
      .catch((e) => live && setErr({ reason: loadFailReason(e) }));
    return () => { live = false; };
  }, [pkg.id, attempt]);
  const retry = () => {
    setErr(null);
    setAttempt((n) => n + 1);
  };
  const statusLabel = (value) => (CONTROL_STATUS[value]?.label || String(value)).toLowerCase();
  const t = diff?.totals;
  const cap = (xs) => (xs.length > 8 ? `${xs.slice(0, 8).join(", ")} and ${xs.length - 8} more` : xs.join(", "));
  return (
    <Panel className="overflow-hidden" aria-label="Year over year" role="region">
      <PanelHeader title="Year over year" meta={diff ? `vs ${diff.prior.name}` : ""}>
        {diff ? (
          <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen((x) => !x)}>
            {open ? "Hide detail" : "Show detail"}
          </Button>
        ) : null}
      </PanelHeader>
      {err ? <LoadError what="The comparison with last year" reason={err.reason} onRetry={retry} /> : !diff ? <Loading /> : (
        <>
          <div className="grid gap-3 px-5 py-4 sm:grid-cols-4">
            <StatCard label="Controls added" value={t.controls_added} tone={t.controls_added ? "info" : undefined} />
            <StatCard label="Controls dropped" value={t.controls_removed} tone={t.controls_removed ? "warning" : undefined} />
            <StatCard label="Evidence replaced" value={t.evidence_changed + t.evidence_added}
                      detail={`${t.evidence_changed} changed · ${t.evidence_added} new · ${t.evidence_removed} gone · ${t.evidence_same} unchanged`} />
            <StatCard label="Prior exceptions" value={t.prior_exceptions}
                      detail={t.prior_exceptions
                        ? `${t.prior_exceptions_open} not yet concluded this year`
                          + (t.prior_exceptions_dropped ? ` · ${t.prior_exceptions_dropped} on dropped controls` : "")
                        : "None last year"}
                      tone={t.prior_exceptions_open ? "danger" : t.prior_exceptions_dropped ? "warning"
                        : t.prior_exceptions ? "success" : undefined} />
          </div>
          {(diff.scope.added.length || diff.scope.removed.length) ? (
            <p className="border-t border-line px-5 py-2 text-xs text-muted">
              Scope: {diff.scope.added.length ? `added ${cap(diff.scope.added)}` : ""}
              {diff.scope.added.length && diff.scope.removed.length ? " · " : ""}
              {diff.scope.removed.length ? `dropped ${cap(diff.scope.removed)}` : ""}
            </p>
          ) : null}
          {open ? (
            <ul className="divide-y divide-line border-t border-line">
              {diff.controls.added.map((c) => (
                <li key={`a-${c.id}`} className="px-5 py-2 text-xs">
                  <Badge tone="info" mono>new</Badge> <span className="font-mono text-muted">{c.control_ref}</span> {c.title}
                </li>
              ))}
              {diff.controls.removed.map((c) => (
                <li key={`r-${c.id}`} className="px-5 py-2 text-xs">
                  <Badge tone="warning" mono>dropped</Badge> <span className="font-mono text-muted">{c.control_ref}</span> {c.title}
                  {c.prior_exception ? <Badge tone="danger" mono className="ml-2">exception last year</Badge> : null}
                </li>
              ))}
              {diff.controls.kept.map((c) => (
                <li key={`k-${c.id}`} className="px-5 py-2 text-xs">
                  <span className="font-mono text-muted">{c.control_ref}</span> {c.title}
                  {c.prior_exception ? <Badge tone="danger" mono className="ml-2">exception last year</Badge> : null}
                  {c.status_then !== c.status_now ? <span className="ml-2 text-faint">status {statusLabel(c.status_then)} → {statusLabel(c.status_now)}</span> : null}
                  {c.evidence.changed.length || c.evidence.added.length || c.evidence.removed.length ? (
                    <span className="mt-1 block text-faint">
                      {c.evidence.changed.map((e) => `${e.now.document} v${e.then.version}→v${e.now.version}`)
                        .concat(c.evidence.added.map((e) => `+ ${e.document}`), c.evidence.removed.map((e) => `− ${e.document}`))
                        .join(" · ")}
                    </span>
                  ) : null}
                  {c.prior_auditor_note ? <span className="mt-1 block text-muted">Last year: {c.prior_auditor_note}</span> : null}
                </li>
              ))}
            </ul>
          ) : null}
        </>
      )}
    </Panel>
  );
}

const SAMPLE_RESULT = {
  pending: { label: "Not yet tested", tone: "faint" },
  pass: { label: "Pass", tone: "success" },
  fail: { label: "Exception", tone: "danger" },
  not_tested: { label: "Not tested", tone: "muted" },
};
const SAMPLING = [["", "Method not stated"], ["random", "Random"], ["haphazard", "Haphazard"],
                  ["judgmental", "Judgmental"], ["complete", "Complete population"]];
const EMPTY_SAMPLE = { identifier: "", description: "", population_ref: "", evidence: "" };

/** Items listed before sealing are part of the manifest; results are the auditor's alone. */
function SampleSection({ row, pkg, canAssemble, isGrantee, busy, act, reload, onOpen }) {
  const draft = pkg?.status === "draft";
  const sealed = pkg?.status === "sealed";
  const canList = (canAssemble && draft) || (isGrantee && sealed);
  const canJudge = isGrantee && sealed;
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState(EMPTY_SAMPLE);
  const [pop, setPop] = useState(null);
  const { ask: askDelete, confirmDialog } = useConfirm();
  const s = row.sample_summary || { total: 0, pass: 0, fail: 0, not_tested: 0, pending: 0 };
  const samples = row.samples || [];
  const id = (k) => `sample-${row.id}-${k}`;

  const submit = (e) => {
    e.preventDefault();
    return act(`sample-add-${row.id}`, async () => {
      await api.post("/package-samples/", {
        package_control: row.id, identifier: form.identifier.trim(), description: form.description,
        population_ref: form.population_ref, evidence: form.evidence ? Number(form.evidence) : null,
      });
      setForm(EMPTY_SAMPLE);
      setAdding(false);
      await reload();
    }, "Sample item added.");
  };
  const [failing, setFailing] = useState(null);
  const judge = (sample, result) => {
    if (result === "fail") {
      setFailing(sample);
      return undefined;
    }
    return act(`sample-${sample.id}`, async () => {
      await api.patch(`/package-samples/${sample.id}/`, { result });
      await reload();
    });
  };
  const submitException = async (note) => {
    const sample = failing;
    let failed = null;
    await act(`sample-${sample.id}`, async () => {
      try {
        await api.patch(`/package-samples/${sample.id}/`, { result: "fail", exception_note: note });
        await reload();
      } catch (e) { failed = e; throw e; }
    });
    if (failed) throw new Error(errorText(failed));
  };
  const remove = (sample) => askDelete({
    title: `Delete sample item ${sample.identifier}?`,
    description: "Its recorded result is deleted with it.",
    confirmLabel: "Delete",
    // Rethrown like the exception note: act resolves on failure, which would close the dialog as if the delete went through.
    onConfirm: async () => {
      let failed = null;
      await act(`sample-${sample.id}`, async () => {
        try { await api.delete(`/package-samples/${sample.id}/`); } catch (e) { failed = e; throw e; }
        await reload();
      }, "Sample item deleted.");
      if (failed) throw new Error(errorText(failed));
    },
  });
  const savePopulation = (e) => {
    e.preventDefault();
    return act(`pop-${row.id}`, async () => {
      await api.patch(`/package-controls/${row.id}/`, {
        population_size: pop.population_size === "" ? null : Number(pop.population_size),
        population_source: pop.population_source, sampling_method: pop.sampling_method,
      });
      setPop(null);
      await reload();
    }, "Population recorded.");
  };

  // Two libraries can both have a 12.1, so the framework is part of the name.
  return (
    <section className="mt-3 rounded-lg border border-line bg-surface-2 p-3"
             aria-label={`Samples for ${row.framework_name ? `${row.framework_name} ` : ""}${row.control_ref}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="flex flex-wrap items-center gap-1.5">
          <Label>Samples</Label>
          <Badge tone="muted" mono>{s.total} sampled</Badge>
          {s.pass ? <Badge tone="success" mono>{s.pass} pass</Badge> : null}
          {s.fail ? <Badge tone="danger" mono>{s.fail} exception{s.fail === 1 ? "" : "s"}</Badge> : null}
          {s.not_tested ? <Badge tone="muted" mono>{s.not_tested} not tested</Badge> : null}
          {s.pending ? <Badge tone="warning" mono>{s.pending} open</Badge> : null}
        </span>
        <span className="flex gap-1.5">
          {canAssemble && draft && !pop ? (
            <Button
              size="sm"
              variant="ghost"
              disabled={busy != null && busy !== false}
              onClick={() =>
                setPop({
                  population_size: row.population_size ?? "",
                  population_source: row.population_source || "",
                  sampling_method: row.sampling_method || "",
                })
              }
            >
              Population
            </Button>
          ) : null}
          {canList ? (
            <Button size="sm" variant={adding ? "secondary" : "ghost"} aria-expanded={adding} onClick={() => setAdding((x) => !x)}>
              Add item
            </Button>
          ) : null}
        </span>
      </div>

      {pop ? (
        <form onSubmit={savePopulation} className="mt-2 grid gap-2 sm:grid-cols-[120px_minmax(0,1fr)_180px_auto]">
          <div>
            <label htmlFor={id("size")} className="field-label">Population size</label>
            <input id={id("size")} type="number" min="0" className="input input-sm" value={pop.population_size}
                   onChange={(e) => setPop({ ...pop, population_size: e.target.value })} />
          </div>
          <div>
            <label htmlFor={id("source")} className="field-label">Population source</label>
            <input id={id("source")} className="input input-sm" value={pop.population_source} placeholder="HR termination report, FY26"
                   onChange={(e) => setPop({ ...pop, population_source: e.target.value })} />
          </div>
          <div>
            <label htmlFor={id("method")} className="field-label">Sampling method</label>
            <select id={id("method")} className="input input-sm" value={pop.sampling_method}
                    onChange={(e) => setPop({ ...pop, sampling_method: e.target.value })}>
              {SAMPLING.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </div>
          <div className="flex items-end gap-1.5">
            <Button size="sm" variant="primary" type="submit" disabled={busy === `pop-${row.id}`}>Save changes</Button>
            <Button size="sm" variant="ghost" type="button" onClick={() => setPop(null)}>Cancel</Button>
          </div>
        </form>
      ) : (
        <p className="mt-1 text-xs text-muted">
          Population: {row.population_size ?? "-"}
          {row.population_source ? ` · ${row.population_source}` : " · source not stated"}
          {row.sampling_method_display ? ` · ${row.sampling_method_display}` : ""}
          {row.sampling_note ? <span className="block text-faint">Auditor: {row.sampling_note}</span> : null}
        </p>
      )}

      {samples.length ? (
        <div className="mt-2 overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-faint">
                <th className="py-1 pr-3 font-normal" scope="col">Item</th>
                <th className="py-1 pr-3 font-normal" scope="col">What</th>
                <th className="py-1 pr-3 font-normal" scope="col">In population</th>
                <th className="py-1 pr-3 font-normal" scope="col">Evidence</th>
                <th className="py-1 pr-3 font-normal" scope="col">Result</th>
                <th className="py-1 font-normal" scope="col">Tested</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {samples.map((sm) => {
                const r = SAMPLE_RESULT[sm.result] || SAMPLE_RESULT.pending;
                const artefact = (row.evidence || []).find((e) => e.id === sm.evidence);
                return (
                  <tr key={sm.id} className="align-top">
                    <td className="py-1.5 pr-3 font-mono text-ink">
                      {sm.identifier}
                      {sm.sealed_in ? null : <Badge tone="faint" className="ml-1.5 align-middle">Added after sealing</Badge>}
                    </td>
                    <td className="py-1.5 pr-3 text-muted">{sm.description || "-"}</td>
                    <td className="py-1.5 pr-3 text-muted">{sm.population_ref || "-"}</td>
                    <td className="py-1.5 pr-3">
                      {artefact ? (
                        <button type="button" onClick={() => onOpen(artefact)} className="text-accent hover:underline">
                          {sm.evidence_name}
                        </button>
                      ) : <span className="text-faint">{sm.evidence_name || "-"}</span>}
                    </td>
                    <td className="py-1.5 pr-3">
                      <Badge tone={r.tone} dot>{r.label}</Badge>
                      {sm.exception_note ? <span className="mt-1 block max-w-[320px] text-danger">{sm.exception_note}</span> : null}
                    </td>
                    <td className="py-1.5">
                      <span className="block text-muted">{sm.tested_by_name ? `${sm.tested_by_name} · ${fmtDate(sm.tested_at)}` : "-"}</span>
                      <span className="mt-1 flex flex-wrap gap-1">
                        {canJudge ? ["pass", "fail", "not_tested"].map((v) => (
                          <Button key={v} size="sm" variant={sm.result === v ? "primary" : "ghost"} disabled={busy === `sample-${sm.id}`}
                                  onClick={() => judge(sm, v)}>{SAMPLE_RESULT[v].label}</Button>
                        )) : null}
                        {(canAssemble && draft) || (canJudge && !sm.sealed_in) ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            aria-label={`Delete ${sm.identifier}`}
                            disabled={busy === `sample-${sm.id}`}
                            onClick={() => remove(sm)}
                          >
                            Delete
                          </Button>
                        ) : null}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <Label className="mt-2 block">No sampled items yet.</Label>
      )}

      {canJudge && s.fail > 0 && row.operating_conclusion === "pending" ? (
        <p className="mt-2 text-xs text-warning">Exceptions recorded. Conclude operating effectiveness below.</p>
      ) : null}

      {adding && canList ? (
        <form onSubmit={submit} className="mt-3 grid gap-2 sm:grid-cols-[140px_minmax(0,1fr)_minmax(0,1fr)_200px_auto]">
          <div>
            <label htmlFor={id("identifier")} className="field-label">Sample item</label>
            <input id={id("identifier")} className="input input-sm" required value={form.identifier} placeholder="u-1042 / CHG-311"
                   onChange={(e) => setForm({ ...form, identifier: e.target.value })} />
          </div>
          <div>
            <label htmlFor={id("description")} className="field-label">What it is</label>
            <input id={id("description")} className="input input-sm" value={form.description}
                   onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </div>
          <div>
            <label htmlFor={id("ref")} className="field-label">Where in the population</label>
            <input id={id("ref")} className="input input-sm" value={form.population_ref} placeholder="row 17 of the export"
                   onChange={(e) => setForm({ ...form, population_ref: e.target.value })} />
          </div>
          <div>
            <label htmlFor={id("evidence")} className="field-label">Evidence</label>
            <select id={id("evidence")} className="input input-sm" value={form.evidence}
                    onChange={(e) => setForm({ ...form, evidence: e.target.value })}>
              <option value="">None</option>
              {(row.evidence || []).map((e) => <option key={e.id} value={e.id}>{e.document_name}</option>)}
            </select>
          </div>
          <div className="flex items-end gap-1.5">
            <Button
              size="sm"
              variant="primary"
              type="submit"
              disabled={busy === `sample-add-${row.id}` || !form.identifier.trim()}
            >
              Add
            </Button>
            <Button size="sm" variant="ghost" type="button" onClick={() => setAdding(false)}>Cancel</Button>
          </div>
        </form>
      ) : null}
      {confirmDialog}
      <TextDialog
        open={!!failing}
        onClose={() => setFailing(null)}
        title={`Exception on ${failing?.identifier || "sample"}`}
        label="Exception"
        multiline
        initial={failing?.exception_note || ""}
        submitLabel="Record exception"
        tone="danger-solid"
        onSubmit={submitException}
      />
    </section>
  );
}

/** `openRequest` is a counter: each increase after mount opens the form, for the empty list's Issue button. */
function IssueForm({ packageId, canAddAuditor, onDone, onError, openRequest = 0 }) {
  const [open, setOpen] = useState(false);
  const seenRequest = useRef(openRequest);
  useEffect(() => {
    if (openRequest === seenRequest.current) return;
    seenRequest.current = openRequest;
    setOpen(true);
  }, [openRequest]);
  const [auditors, setAuditors] = useState([]);
  const [user, setUser] = useState("");
  const [busy, setBusy] = useState(false);
  // An empty list has two causes, nobody holding the Auditor role or a failed load; state tells them apart.
  const [state, setState] = useState("loading");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!open) return;
    setState("loading");
    fetchAll("/users/")
      .then((all) => {
        setAuditors(all.filter((u) => u.is_active && u.role_detail?.is_auditor));
        setState("ready");
      })
      .catch(() => {
        setAuditors([]);
        setState("error");
      });
  }, [open, attempt]);

  if (!open) {
    return (
      <Button size="sm" onClick={() => setOpen(true)}
              icon={<UserPlusIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />}>
        Issue
      </Button>
    );
  }
  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        try {
          await api.post("/package-grants/", { package: packageId, user: Number(user) });
          setOpen(false);
          setUser("");
          await onDone();
        } catch (err) {
          onError(errorText(err, "Couldn't issue the package."));
        } finally {
          setBusy(false);
        }
      }}
    >
      {state === "ready" && auditors.length === 0 ? (
        <p className="text-xs text-muted">
          No active account holds the Auditor role.
          {canAddAuditor ? <> <Link to="/users" className="link">Go to Users</Link></> : null}
        </p>
      ) : state === "error" ? (
        <p className="text-xs text-danger" role="alert">
          The list of auditors could not be loaded.{" "}
          <button type="button" className="link" onClick={() => setAttempt((n) => n + 1)}>Try again</button>
        </p>
      ) : (
        <select className="input input-sm" required value={user}
                aria-label="Auditor to issue to"
                disabled={state === "loading"}
                onChange={(e) => setUser(e.target.value)}>
          <option value="">{state === "loading" ? "Loading auditors…" : "Choose an auditor…"}</option>
          {auditors.map((u) => (
            <option key={u.id} value={u.id}>{u.full_name || u.username}</option>
          ))}
        </select>
      )}
      {state === "ready" && auditors.length ? (
        <Button size="sm" variant="primary" type="submit" disabled={busy || !user}>
          {busy ? "Issuing…" : "Issue"}
        </Button>
      ) : null}
      <Button size="sm" variant="ghost" type="button" onClick={() => setOpen(false)} aria-label="Cancel" title="Cancel">
        <XIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />
      </Button>
    </form>
  );
}
