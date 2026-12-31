import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { DownloadIcon, FileSpreadsheetIcon, PlusIcon, UploadIcon } from "lucide-react";
import api, { downloadFile, fetchAll } from "../api/client.js";
import { Collapse, EASE, PanelTransition, Stack, StackItem } from "../components/layout/PanelTransition.jsx";
import { Field } from "../components/risks/Field.jsx";
import { RiskDetail } from "../components/risks/RiskDetail.jsx";
import { RiskHeatmap } from "../components/risks/RiskHeatmap.jsx";
import { RiskTable } from "../components/risks/RiskTable.jsx";
import {
  FILTERS, IMPACT_WORDS, LIKELIHOOD_WORDS, SCALE, TEMPLATE_CSV, TYPES, deriveSummary, filterRisks,
} from "../components/risks/vocab.js";
import { Button } from "../components/ui/Button.jsx";
import { DateField } from "../components/ui/DateField.jsx";
import { useConfirm } from "../components/ui/Dialog.jsx";
import { Notice } from "../components/ui/Notice.jsx";
import { Empty, LoadError, Loading, Panel, PanelHeader } from "../components/ui/Panel.jsx";
import { ControlPicker } from "../components/controls/ControlPicker.jsx";
import { Chip } from "../components/ui/SegmentedControl.jsx";
import { usePage } from "../components/ui/ShowMore.jsx";
import { useShell } from "../shell.js";
import { cn } from "../utils/cn.js";
import { errorText, loadFailReason } from "../utils/a11y.js";
import { useDeepLink } from "../utils/deepLink.js";
import { displayName } from "../utils/format.js";

// Named so onAnimationComplete can tell the entrance ("shown") from the exit.
const DETAIL_MOTION = {
  enter: { opacity: 0, y: 10 },
  shown: { opacity: 1, y: 0 },
  leave: { opacity: 0, y: -6 },
};

export default function Risks({ me }) {
  const { refreshCounts } = useShell();
  const [risks, setRisks] = useState([]);
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  // null, or { reason } once the register failed to load: the matrix and the counts must not read it as an empty one.
  const [error, setError] = useState(null);
  const [users, setUsers] = useState([]);
  const [usersErr, setUsersErr] = useState("");
  // null until the choices arrive: [] is a workspace with no controls, which the picker must not show as loading.
  const [controls, setControls] = useState(null);
  const [riskControl, setRiskControl] = useState(null);
  const [filter, setFilter] = useState("live");
  const [selectedId, setSelectedId] = useState(null);
  const [notes, setNotes] = useState([]);
  const [notesLoading, setNotesLoading] = useState(false);
  const [notesErr, setNotesErr] = useState("");
  const [addingNote, setAddingNote] = useState(false);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState(null);
  const [banner, setBanner] = useState(null);
  const [showNew, setShowNew] = useState(false);
  const [creating, setCreating] = useState(false);
  const [importing, setImporting] = useState(false);
  const [importResult, setImportResult] = useState(null);
  const [exporting, setExporting] = useState(false);
  const fileRef = useRef(null);
  const detailRef = useRef(null);
  const newFormRef = useRef(null);
  // Whether the open risk holds an unsaved plan or note; RiskDetail reports it.
  const detailDirty = useRef(false);
  const { ask, confirmDialog } = useConfirm();

  const canManage = !!me?.capabilities?.manage_frameworks;
  const canEditRisk = (r) => canManage || (r?.owner != null && r.owner === me?.id);
  const selected = risks.find((r) => r.id === selectedId) || null;
  // The risk open when a save or a note comes back, not when it was sent: its answer must not land on another risk.
  const selectedNow = useRef(selectedId);
  selectedNow.current = selectedId;

  // Without a summary the counts are worked out from the loaded register (see `stats`).
  const loadSummary = useCallback(async () => {
    try {
      const { data } = await api.get("/risks/summary/");
      setSummary(data);
    } catch {
      setSummary(null);
    }
  }, []);

  const loadRisks = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const all = await fetchAll("/risks/");
      setRisks(all);
      await loadSummary();
    } catch (e) {
      setError({ reason: loadFailReason(e) });
    } finally {
      setLoading(false);
    }
  }, [loadSummary]);

  useEffect(() => {
    loadRisks();
    // Only active people can be picked; the open risk's own owner is added back by its select.
    fetchAll("/users/")
      .then((list) => setUsers(list.filter((u) => u.is_active)))
      .catch((e) => setUsersErr(errorText(e, "Couldn't load the owners.")));
    api.get("/control-evidence/choices/").then((r) => setControls(r.data.controls || [])).catch(() => setControls([]));
  }, [loadRisks]);

  // A link from a note arrives as ?risk=<id>: select that risk once the register is loaded, and widen the filter when
  // the one in force would hide it.
  const [wantedRisk, setWantedRisk] = useState(null);
  useDeepLink((params) => {
    const id = Number(params.get("risk"));
    setWantedRisk(Number.isInteger(id) && id > 0 ? id : null);
  });
  useEffect(() => {
    if (wantedRisk === null || loading) return;
    const risk = risks.find((r) => r.id === wantedRisk);
    if (risk) {
      if (filterRisks([risk], filter).length === 0) setFilter("all");
      setSelectedId(risk.id);
    }
    setWantedRisk(null);
  }, [wantedRisk, risks, loading, filter]);

  // Waits for the panel to finish entering: a target measured at selection still counts the height of the New risk form
  // collapsing above it. The panel's scroll-mt keeps its heading clear of the sticky top bar.
  function revealDetail(definition) {
    if (definition !== "shown") return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    detailRef.current?.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "start" });
  }

  useEffect(() => {
    if (!selectedId) return;
    let alive = true;
    setNotes([]);
    setNotesErr("");
    setNotesLoading(true);
    setNotice(null);
    fetchAll(`/risk-notes/?risk=${selectedId}`)
      .then((rows) => alive && setNotes(rows))
      .catch((e) => alive && setNotesErr(errorText(e, "Couldn't load the notes.")))
      .finally(() => alive && setNotesLoading(false));
    return () => { alive = false; };
  }, [selectedId]);

  function applyUpdate(updated) {
    setRisks((rs) => rs.map((r) => (r.id === updated.id ? updated : r)));
  }

  // One save at a time, in the order asked: a plan saved by the click that took the focus out of the due date waits for
  // the date's save, and their answers land in the order the server applied them. A failure stays on screen when a
  // later save in the same run succeeds.
  const saves = useRef(Promise.resolve());
  const inFlight = useRef(0);
  // Resolves to whether the change was saved: the due-date field puts the saved date back when it was not.
  function patch(payload) {
    if (!selected) return Promise.resolve(false);
    const id = selected.id;
    inFlight.current += 1;
    setSaving(true);
    setNotice(null);
    const turn = saves.current.then(async () => {
      try {
        const { data } = await api.patch(`/risks/${id}/`, payload);
        applyUpdate(data);
        await loadSummary();
        refreshCounts();
        if (selectedNow.current === id) setNotice((n) => (n && !n.ok ? n : { ok: true, text: "Changes saved." }));
        return true;
      } catch (e) {
        if (selectedNow.current === id) setNotice({ ok: false, text: errorText(e, "Couldn't save that change.") });
        return false;
      } finally {
        inFlight.current -= 1;
        if (inFlight.current === 0) setSaving(false);
      }
    });
    saves.current = turn;
    return turn;
  }

  async function addNote(text) {
    if (!selected) return false;
    const id = selected.id;
    setAddingNote(true);
    setNotesErr("");
    try {
      const { data } = await api.post("/risk-notes/", { risk: id, text });
      // Listed only under the risk it was written on: another may be open by now.
      if (selectedNow.current === id) setNotes((ns) => [...ns, data]);
      setRisks((rs) => rs.map((r) => (r.id === id ? { ...r, note_count: (r.note_count || 0) + 1 } : r)));
      return true;
    } catch (e) {
      if (selectedNow.current === id) setNotesErr(errorText(e, "Couldn't add the note."));
      return false;
    } finally {
      setAddingNote(false);
    }
  }

  async function createRisk(e) {
    e.preventDefault();
    const f = e.target;
    const payload = {
      title: f.title.value.trim(),
      risk_type: f.rtype.value,
      likelihood: Number(f.likelihood.value),
      impact: Number(f.impact.value),
      owner: f.owner.value ? Number(f.owner.value) : null,
      control: f.control.value ? Number(f.control.value) : null,
      due_date: f.due.value || null,
      description: f.description.value,
      mitigation_plan: f.plan.value,
    };
    if (!payload.title) return;
    setCreating(true);
    setBanner(null);
    try {
      const { data } = await api.post("/risks/", payload);
      setRisks((rs) => [data, ...rs]);
      await loadSummary();
      refreshCounts();
      setShowNew(false);
      f.reset();
      setRiskControl(null);
      // An open risk with an unsaved plan or note stays open; the new one is in the register.
      if (!detailDirty.current) setSelectedId(data.id);
      setBanner({ ok: true, text: `Risk #${data.id} created.` });
    } catch (err) {
      setBanner({ ok: false, text: errorText(err, "Couldn't create the risk.") });
    } finally {
      setCreating(false);
    }
  }

  async function doImport(e) {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    setImporting(true);
    setImportResult(null);
    setBanner(null);
    try {
      const { data } = await api.post("/risks/import/", fd);
      setImportResult(data);
      await loadRisks();
      refreshCounts();
    } catch (err) {
      setImportResult({ error: errorText(err, "Couldn't import the risks.") });
    } finally {
      setImporting(false);
    }
  }

  function downloadTemplate() {
    const url = URL.createObjectURL(new Blob([TEMPLATE_CSV], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "risk-import-template.csv";
    document.body.appendChild(a);
    a.click();
    a.remove();
    // Revoking in the same tick can cancel the download in Firefox.
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  }

  async function exportCsv() {
    setBanner(null);
    setExporting(true);
    try {
      await downloadFile("/risks/export/", "risk-register.csv");
    } catch (err) {
      setBanner({ ok: false, text: errorText(err, "Couldn't export the register.") });
    } finally {
      setExporting(false);
    }
  }

  // Typed input is not dropped without a word: `go` runs at once when nothing is unsaved, after a yes otherwise.
  function discardFirst(dirty, description, go) {
    if (!dirty) {
      go();
      return;
    }
    ask({ title: "Discard changes?", description, confirmLabel: "Discard changes", cancelLabel: "Keep editing", onConfirm: go });
  }

  function closeNew() {
    const f = newFormRef.current;
    const typed = !!f && [f.title, f.description, f.plan].some((el) => el.value.trim());
    discardFirst(typed, "What you typed for the new risk will be lost.", () => {
      setShowNew(false);
      setRiskControl(null);
    });
  }

  function select(id) {
    if (id === selectedId) return;
    discardFirst(detailDirty.current, "The unsaved mitigation plan or note on this risk will be lost.", () => {
      detailDirty.current = false;
      setSelectedId(id);
    });
  }

  const stats = summary || deriveSummary(risks);
  const shown = filterRisks(risks, filter);
  const page = usePage(shown, 100, [filter]);
  // A register that did not load has no counts: zeros would read as "nothing is live".
  const counted = (n) => (error ? undefined : n);
  const chipMeta = {
    live: { label: "Live", count: counted(stats.open + stats.mitigating) },
    overdue: { label: "Overdue", count: counted(stats.overdue), tone: stats.overdue ? "danger" : undefined },
    severe: { label: "High or critical", count: counted((stats.by_rating?.high || 0) + (stats.by_rating?.critical || 0)), tone: "warning" },
    closed: { label: "Closed", count: counted(stats.closed), tone: "success" },
    all: { label: "All risks", count: counted(risks.length) },
  };

  return (
    <PanelTransition>
      <Stack className="flex flex-col gap-4">
        <StackItem className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-2" role="group" aria-label="Filter the register">
            {FILTERS.map((key) => (
              <Chip
                key={key}
                active={filter === key}
                onClick={() => setFilter(key)}
                tone={chipMeta[key].tone}
                count={chipMeta[key].count}
              >
                {chipMeta[key].label}
              </Chip>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {canManage ? (
              <>
                <Button
                  size="sm"
                  onClick={downloadTemplate}
                  icon={<FileSpreadsheetIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />}
                >
                  Download template
                </Button>
                <input
                  ref={fileRef}
                  type="file"
                  accept=".csv,.xlsx"
                  className="hidden"
                  onChange={doImport}
                  aria-label="Import risks from CSV or XLSX"
                />
                <Button
                  size="sm"
                  onClick={() => fileRef.current?.click()}
                  disabled={importing}
                  icon={<UploadIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />}
                >
                  {importing ? "Importing…" : "Import CSV/XLSX"}
                </Button>
              </>
            ) : null}
            <Button
              size="sm"
              onClick={exportCsv}
              disabled={exporting}
              icon={<DownloadIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />}
            >
              {exporting ? "Exporting…" : "Export CSV"}
            </Button>
            {canManage ? (
              <Button
                size="sm"
                variant="primary"
                onClick={() => (showNew ? closeNew() : setShowNew(true))}
                aria-expanded={showNew}
                icon={<PlusIcon className="h-3.5 w-3.5" strokeWidth={2.5} aria-hidden="true" />}
              >
                New risk
              </Button>
            ) : null}
          </div>
        </StackItem>

        {banner ? (
          <StackItem>
            <Notice kind={banner.ok ? "ok" : "err"} onDismiss={() => setBanner(null)}>{banner.text}</Notice>
          </StackItem>
        ) : null}

        <AnimatePresence initial={false}>
          {importResult ? (
            <motion.div
              key="import"
              initial={{ opacity: 0, y: -6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={{ duration: 0.2, ease: EASE }}
            >
              <Panel>
                <PanelHeader title="Import result">
                  <Button size="sm" variant="ghost" onClick={() => setImportResult(null)}>Dismiss</Button>
                </PanelHeader>
                <div className="p-5 text-[13px]">
                  {importResult.error ? (
                    <div className="notice notice-err" role="alert">{importResult.error}</div>
                  ) : (
                    <>
                      <p className="text-ink">
                        <span className="tabular font-semibold">{importResult.created}</span> risk{importResult.created === 1 ? "" : "s"} created
                        {importResult.skipped?.length ? <> · {importResult.skipped.length} skipped</> : null}
                        {importResult.warnings?.length ? (
                          <> · {importResult.warnings.length} warning{importResult.warnings.length === 1 ? "" : "s"}</>
                        ) : null}
                      </p>
                      {importResult.skipped?.slice(0, 8).map((s, i) => (
                        <p key={`s${i}`} className="mt-1.5 text-xs text-muted">Row {s.row}: {s.title}, {s.reason}</p>
                      ))}
                      {importResult.skipped?.length > 8 ? (
                        <p className="mt-1.5 text-2xs text-muted">+{importResult.skipped.length - 8} more</p>
                      ) : null}
                      {importResult.warnings?.length ? (
                        <div className="notice notice-warn mt-3">
                          {importResult.warnings.slice(0, 10).map((w, i) => (
                            <p key={`w${i}`} className="text-xs">{w.row > 0 ? `Row ${w.row}: ` : ""}{w.message}</p>
                          ))}
                          {importResult.warnings.length > 10 ? (
                            <p className="mt-1 text-2xs">+{importResult.warnings.length - 10} more</p>
                          ) : null}
                        </div>
                      ) : null}
                    </>
                  )}
                </div>
              </Panel>
            </motion.div>
          ) : null}
        </AnimatePresence>

        <AnimatePresence initial={false}>
          {showNew && canManage ? (
            <Collapse key="new" open>
              <Panel>
                <PanelHeader title="New risk" />
                <form ref={newFormRef} onSubmit={createRisk} className="grid grid-cols-1 gap-3 p-5 md:grid-cols-4" aria-busy={creating}>
                  <Field id="new-title" label="Title" className="md:col-span-2">
                    <input
                      id="new-title"
                      name="title"
                      className="input"
                      required
                      maxLength={255}
                      placeholder="e.g. Laptops without disk encryption"
                    />
                  </Field>
                  <Field id="new-type" label="Type">
                    <select id="new-type" name="rtype" className="input" defaultValue="control_gap">
                      {TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                    </select>
                  </Field>
                  <Field id="new-due" label="Due date">
                    <DateField id="new-due" name="due" className="input" />
                  </Field>
                  <Field id="new-likelihood" label="Likelihood">
                    <select id="new-likelihood" name="likelihood" className="input" defaultValue="3">
                      {SCALE.map((n) => <option key={n} value={n}>{n} · {LIKELIHOOD_WORDS[n - 1]}</option>)}
                    </select>
                  </Field>
                  <Field id="new-impact" label="Impact">
                    <select id="new-impact" name="impact" className="input" defaultValue="3">
                      {SCALE.map((n) => <option key={n} value={n}>{n} · {IMPACT_WORDS[n - 1]}</option>)}
                    </select>
                  </Field>
                  <Field id="new-owner" label="Owner">
                    <select id="new-owner" name="owner" className="input" defaultValue="">
                      <option value="">Unassigned</option>
                      {users.map((u) => <option key={u.id} value={u.id}>{displayName(u)}</option>)}
                    </select>
                  </Field>
                  <div className="min-w-0">
                    {/* Not a <label>: once a control is chosen there is no box left for it to point at. */}
                    <span id="new-control-label" className="field-label">Related control (optional)</span>
                    <input type="hidden" name="control" value={riskControl?.id ?? ""} />
                    {riskControl ? (
                      <div role="group" aria-labelledby="new-control-label" className="flex items-baseline gap-2 rounded-lg border border-line bg-surface-2 px-3 py-1.5">
                        <span className="shrink-0 font-mono text-xs text-accent">{riskControl.label}</span>
                        <span className="truncate text-xs text-ink">{riskControl.title}</span>
                        <button
                          type="button"
                          className="ml-auto shrink-0 text-2xs text-muted underline underline-offset-4 hover:text-ink"
                          onClick={() => setRiskControl(null)}
                          aria-label="Clear the related control"
                        >
                          Clear
                        </button>
                      </div>
                    ) : (
                      <ControlPicker
                        id="new-control"
                        labelledBy="new-control-label"
                        placeholder="Find a control, or leave this empty"
                        controls={controls}
                        onPick={setRiskControl}
                      />
                    )}
                  </div>
                  <Field id="new-description" label="Description" className="md:col-span-4">
                    <textarea
                      id="new-description"
                      name="description"
                      className="input"
                      rows={2}
                      placeholder="What is exposed, and how"
                    />
                  </Field>
                  <Field id="new-plan" label="Mitigation plan" className="md:col-span-4">
                    <textarea
                      id="new-plan"
                      name="plan"
                      className="input"
                      rows={2}
                      placeholder="How it will be reduced, transferred or avoided"
                    />
                  </Field>
                  <div className="flex gap-2 md:col-span-4">
                    <Button type="submit" variant="primary" disabled={creating}>{creating ? "Creating…" : "Create risk"}</Button>
                    <Button type="button" variant="ghost" onClick={closeNew}>Cancel</Button>
                  </div>
                </form>
              </Panel>
            </Collapse>
          ) : null}
        </AnimatePresence>

        <StackItem className="grid grid-cols-12 gap-4">
          <div className={cn("col-span-12", !error && "xl:col-span-7")}>
            <Panel className="overflow-hidden">
              <PanelHeader
                title="Risks"
                meta={loading ? "Loading" : error ? undefined : `${page.shown} shown · ${risks.length} total`}
              />
              {loading ? (
                <Loading>Loading risks…</Loading>
              ) : error ? (
                <LoadError what="The risk register" reason={error.reason} onRetry={loadRisks} />
              ) : shown.length === 0 ? (
                risks.length === 0 ? (
                  <Empty
                    title="No risks yet"
                    action={
                      canManage ? (
                        <Button size="sm" variant="primary" onClick={() => setShowNew(true)}>New risk</Button>
                      ) : null
                    }
                  />
                ) : (
                  <Empty
                    title="No risks in this view"
                    action={<Button size="sm" onClick={() => setFilter("all")}>Show all risks</Button>}
                  />
                )
              ) : (
                <>
                  <RiskTable risks={page.visible} selectedId={selectedId} onSelect={(r) => select(selectedId === r.id ? null : r.id)} />
                  {page.remaining ? (
                    <div className="border-t border-line px-5 py-3 text-center">
                      <Button size="sm" variant="secondary" onClick={page.more}>
                        Show {Math.min(page.size, page.remaining)} more of {page.remaining.toLocaleString()}
                      </Button>
                    </div>
                  ) : null}
                </>
              )}
            </Panel>
          </div>
          {/* Without a register the matrix would plot an empty one and say "0 live". */}
          {error ? null : (
            <div className="col-span-12 xl:col-span-5">
              <RiskHeatmap
                risks={risks}
                stats={stats}
                loading={loading}
                selectedId={selectedId}
                onSelect={(r) => select(r.id)}
              />
            </div>
          )}
        </StackItem>

        <AnimatePresence initial={false} mode="wait">
          {selected ? (
            <motion.div
              ref={detailRef}
              key={`detail-${selected.id}`}
              className="scroll-mt-20"
              variants={DETAIL_MOTION}
              initial="enter"
              animate="shown"
              exit="leave"
              transition={{ duration: 0.22, ease: EASE }}
              onAnimationComplete={revealDetail}
            >
              <RiskDetail
                risk={selected}
                canEdit={canEditRisk(selected)}
                canManage={canManage}
                users={users}
                usersErr={usersErr}
                saving={saving}
                notice={notice}
                onPatch={patch}
                onClose={() => select(null)}
                onDirty={(dirty) => { detailDirty.current = dirty; }}
                notes={notes}
                notesLoading={notesLoading}
                notesErr={notesErr}
                addingNote={addingNote}
                onAddNote={addNote}
              />
            </motion.div>
          ) : null}
        </AnimatePresence>
      </Stack>
      {confirmDialog}
    </PanelTransition>
  );
}
