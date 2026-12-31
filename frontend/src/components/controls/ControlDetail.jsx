import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { PaperclipIcon } from "lucide-react";
import api, { fetchAll } from "../../api/client.js";
import { errorText } from "../../utils/a11y.js";
import { cn } from "../../utils/cn.js";
import { fmtDate, localDay } from "../../utils/format.js";
import { CONTROL_STATUS, DOC_STATUS, READINESS_BAND } from "../../utils/tone.js";
import DocumentViewer from "../documents/DocumentViewer.jsx";
import { Badge } from "../ui/Badge.jsx";
import { Button } from "../ui/Button.jsx";
import { DateInput } from "../ui/DateInput.jsx";
import { useConfirm } from "../ui/Dialog.jsx";
import { Label, Loading } from "../ui/Panel.jsx";

const STATUS_KEYS = Object.keys(CONTROL_STATUS);

// Mirrors CHOICES_DOCUMENT_CAP in backend/compliance/views.py.
const CHOICES_CAP = 500;

export function ControlDetail({
  control,
  canManage,
  canLink,
  users,
  docChoices,
  docsTruncated,
  choicesError,
  onPatch,
  onEvidenceDelta,
  onScore,
}) {
  const [links, setLinks] = useState([]);
  const [linksLoading, setLinksLoading] = useState(true);
  const [linksError, setLinksError] = useState("");
  // Whole documents, not ids: a later search may not list a ticked one, which must still attach and keep its name.
  const [selDocs, setSelDocs] = useState([]);
  const [docQuery, setDocQuery] = useState("");
  const [found, setFound] = useState(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  // No field is held for another field's save, as on the risk form: the saves go one at a time in the order asked, and
  // a field disabled by the save that leaving another field started lost the click and the focus between the press and
  // its release. The test date and the interval are held only while their own save runs, so a reply never lands on
  // what was typed after it was sent; a choice in a select shows until its own save ends.
  const [dateSaving, setDateSaving] = useState(false);
  const [intervalSaving, setIntervalSaving] = useState(false);
  const [chosen, setChosen] = useState({});
  const saves = useRef(Promise.resolve());
  const [notice, setNotice] = useState(null);
  const [viewing, setViewing] = useState(null);
  const { ask, confirmDialog } = useConfirm();
  // Draft state: a controlled input whose onChange sets no state rejects every keystroke.
  const [interval, setIntervalDraft] = useState(control.test_interval_days ?? "");
  useEffect(() => {
    setIntervalDraft(control.test_interval_days ?? "");
  }, [control.id, control.test_interval_days]);

  const openLink = (l) => setViewing({
    title: l.document_name,
    subtitle: `${l.folder_path} · evidence for ${control.control_id}`,
    previewUrl: `/documents/${l.document}/preview/`,
    downloadUrl: `/documents/${l.document}/download/`,
    filename: l.document_name,
    badge: DOC_STATUS[l.document_status] || { label: l.document_status, tone: "muted" },
    facts: [
      { label: "Folder", value: l.folder_path },
      { label: "Attached by", value: l.linked_by_name || "-" },
      { label: "Note", value: l.note || "-" },
    ],
  });

  const id = control.id;

  async function loadLinks(alive = () => true) {
    try {
      const rows = await fetchAll(`/control-evidence/?control=${id}`);
      if (alive()) setLinks(rows);
    } catch (e) {
      if (alive()) setLinksError(errorText(e, "Couldn't load the evidence."));
    } finally {
      if (alive()) setLinksLoading(false);
    }
  }

  useEffect(() => {
    let alive = true;
    setLinksLoading(true);
    setLinksError("");
    loadLinks(() => alive);
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const [readiness, setReadiness] = useState(null);
  const readinessReq = useRef(0);
  const loadReadiness = useCallback(() => {
    const req = ++readinessReq.current;
    return api.get(`/controls/${id}/readiness/`)
      .then(({ data }) => {
        if (req !== readinessReq.current) return;
        setReadiness(data);
        onScore?.(id, { readiness_score: data.score, readiness_band: data.band, readiness_band_label: data.band_label });
      })
      .catch(() => { if (req === readinessReq.current) setReadiness(null); });
  }, [id, onScore]);
  useEffect(() => {
    loadReadiness();
    return () => { readinessReq.current += 1; };
  }, [loadReadiness]);

  const linkedIds = useMemo(() => new Set(links.map((l) => l.document)), [links]);
  const capped = docsTruncated ?? (docChoices || []).length >= CHOICES_CAP;
  const available = useMemo(
    () => (docChoices || []).filter((d) => !linkedIds.has(d.id)),
    [docChoices, linkedIds]
  );

  useEffect(() => {
    const term = docQuery.trim();
    if (!capped || !term) {
      setFound(null);
      setSearching(false);
      setSearchError("");
      return undefined;
    }
    let alive = true;
    setSearching(true);
    setSearchError("");
    const timer = setTimeout(() => {
      api.get("/control-evidence/choices/", { params: { q: term } })
        .then(({ data }) => { if (alive) setFound(data.documents || []); })
        .catch((e) => { if (alive) setSearchError(errorText(e, "Couldn't search every document. Change the search to try again.")); })
        .finally(() => { if (alive) setSearching(false); });
    }, 250);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [docQuery, capped]);

  const visibleDocs = useMemo(() => {
    const q = docQuery.trim().toLowerCase();
    if (!q) return available;
    // Server matches from an earlier query may linger while the next is in flight, so the merged list is filtered again.
    const listed = new Set(available.map((d) => d.id));
    const more = (found || []).filter((d) => !listed.has(d.id) && !linkedIds.has(d.id));
    return available.concat(more).filter((d) => `${d.name} ${d.path}`.toLowerCase().includes(q));
  }, [available, found, linkedIds, docQuery]);
  const picked = (docId) => selDocs.some((d) => d.id === docId);
  function toggleDoc(doc) {
    setSelDocs((sel) => (sel.some((d) => d.id === doc.id) ? sel.filter((d) => d.id !== doc.id) : [...sel, doc]));
  }

  // Resolves to whether the change was saved: the date field puts the saved date back when it was not. A failure stays
  // on screen when a later save in the same run succeeds.
  function patch(field, value) {
    setNotice(null);
    const turn = saves.current.then(async () => {
      try {
        await onPatch(id, { [field]: value });
        loadReadiness();
        const ok = {
          status: "Status updated.",
          owner: "Owner updated.",
          last_tested_on: "Test date recorded.",
          test_interval_days: "Test interval updated.",
        }[field] || "Changes saved.";
        setNotice((n) => (n?.err ? n : { ok }));
        return true;
      } catch (e) {
        setNotice({ err: errorText(e) });
        return false;
      }
    });
    saves.current = turn;
    return turn;
  }

  const valueOf = (field) => (field in chosen ? chosen[field] : control[field]);
  function choose(field, value) {
    setChosen((c) => ({ ...c, [field]: value }));
    patch(field, value).finally(() => {
      setChosen((c) => {
        if (c[field] !== value) return c;
        const rest = { ...c };
        delete rest[field];
        return rest;
      });
    });
  }

  // Held while a save of its own runs: `hold` is that field's flag.
  async function patchHeld(hold, field, value) {
    hold(true);
    try {
      return await patch(field, value);
    } finally {
      hold(false);
    }
  }

  async function attach(e) {
    e.preventDefault();
    if (!selDocs.length) return;
    const chosen = selDocs;
    const docName = (docId) => chosen.find((d) => d.id === docId)?.name || `Document #${docId}`;
    setBusy(true);
    setNotice(null);
    try {
      const { data } = await api.post("/control-evidence/bulk/", {
        control: id,
        documents: chosen.map((d) => Number(d.id)),
        note,
      });
      const created = data.created || [];
      const skipped = data.skipped || [];
      if (created.length) onEvidenceDelta(id, created.length);
      setSelDocs([]);
      setDocQuery("");
      setNote("");
      // Re-read: the bulk response lacks the server-computed can_unlink flag.
      await loadLinks();
      if (created.length) loadReadiness();
      setNotice({
        // Nothing attached means every document was skipped: the list of reasons says so, and "0 attached" would add noise.
        ok: created.length ? `${created.length} ${created.length === 1 ? "document" : "documents"} attached.` : undefined,
        skipped: skipped.map((s) => `${docName(s.document)}: ${s.reason}`),
      });
    } catch (ex) {
      setNotice({ err: errorText(ex) });
    } finally {
      setBusy(false);
    }
  }

  // The confirm dialog closes when this resolves and shows a thrown message in place, so a failure throws a sentence.
  async function unlink(link) {
    setBusy(true);
    setNotice(null);
    try {
      await api.delete(`/control-evidence/${link.id}/`);
      setLinks((ls) => ls.filter((l) => l.id !== link.id));
      onEvidenceDelta(id, -1);
      loadReadiness();
      setNotice({ ok: `${link.document_name} removed as evidence.` });
    } catch (ex) {
      throw new Error(errorText(ex, "Couldn't remove the evidence. Try again."));
    } finally {
      setBusy(false);
    }
  }

  function askUnlink(link) {
    ask({
      title: `Remove ${link.document_name} as evidence?`,
      description: `The document stays in the library, but ${control.control_id} may lose readiness points.`,
      confirmLabel: "Remove",
      onConfirm: () => unlink(link),
    });
  }

  const statusMeta = CONTROL_STATUS[control.status] || { label: control.status, tone: "muted" };
  const ownerSelectable = canManage && Array.isArray(users);

  return (
    <div className="grid grid-cols-1 gap-6 px-5 py-4 md:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <div className="space-y-4">
        {readiness ? <ReadinessBreakdown readiness={readiness} /> : null}
        <div>
          <Label className="mb-1.5 block">Objective</Label>
          <p className="text-[13px] leading-relaxed text-ink">{control.objective || "-"}</p>
          <p className="mt-1.5 text-xs text-muted">
            {control.framework}
            {control.category_name ? ` · ${control.category_name}` : ""}
          </p>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            {canManage ? (
              <>
                <label htmlFor={`control-status-${id}`} className="field-label">Status</label>
                <select
                  id={`control-status-${id}`}
                  className="input input-sm"
                  value={valueOf("status")}
                  onChange={(e) => choose("status", e.target.value)}
                >
                  {STATUS_KEYS.map((k) => (
                    <option key={k} value={k}>{CONTROL_STATUS[k].label}</option>
                  ))}
                </select>
              </>
            ) : (
              <>
                <Label className="mb-1.5 block">Status</Label>
                <Badge tone={statusMeta.tone} dot>{statusMeta.label}</Badge>
              </>
            )}
          </div>
          <div>
            {ownerSelectable ? (
              <>
                <label htmlFor={`control-owner-${id}`} className="field-label">Owner</label>
                <select
                  id={`control-owner-${id}`}
                  className="input input-sm"
                  value={valueOf("owner") ?? ""}
                  onChange={(e) => choose("owner", e.target.value === "" ? null : Number(e.target.value))}
                >
                  <option value="">Unassigned</option>
                  {/* Only active people are listed, so a deactivated owner keeps their own option and the select stays true. */}
                  {control.owner && !users.some((u) => u.id === control.owner) ? (
                    <option value={control.owner}>{control.owner_name || "Current owner"}</option>
                  ) : null}
                  {users.map((u) => (
                    <option key={u.id} value={u.id}>{u.full_name || u.username}</option>
                  ))}
                </select>
              </>
            ) : (
              <>
                <Label className="mb-1.5 block">Owner</Label>
                <p className={cn("text-[13px]", control.owner_name ? "text-ink" : "text-danger")}>
                  {control.owner_name || "Unassigned"}
                </p>
              </>
            )}
          </div>
        </div>

        <div className="rounded-xl border border-line bg-surface p-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              {canManage ? (
                <>
                  <label htmlFor={`control-tested-${id}`} className="field-label">Last tested</label>
                  <DateInput
                    id={`control-tested-${id}`}
                    className="input input-sm"
                    value={control.last_tested_on}
                    max={localDay()}
                    disabled={dateSaving}
                    onCommit={(day) => patchHeld(setDateSaving, "last_tested_on", day)}
                  />
                </>
              ) : (
                <>
                  <Label className="mb-1.5 block">Last tested</Label>
                  <p className={cn("text-[13px]", control.last_tested_on ? "text-ink" : "text-danger")}>
                    {control.last_tested_on ? fmtDate(control.last_tested_on) : "Never"}
                  </p>
                </>
              )}
            </div>
            <div>
              {canManage ? (
                <>
                  <label htmlFor={`control-interval-${id}`} className="field-label">Test every (days)</label>
                  <input
                    id={`control-interval-${id}`}
                    type="number"
                    min={1}
                    max={3650}
                    className="input input-sm"
                    value={interval}
                    placeholder="365"
                    disabled={intervalSaving}
                    onBlur={() => {
                      const raw = String(interval).trim();
                      const next = raw === "" ? null : Number(raw);
                      if (next !== null && (!Number.isFinite(next) || next < 1 || next > 3650)) {
                        setIntervalDraft(control.test_interval_days ?? "");
                        setNotice({ err: "A test interval is between 1 and 3650 days." });
                        return;
                      }
                      if (next !== (control.test_interval_days ?? null)) patchHeld(setIntervalSaving, "test_interval_days", next);
                    }}
                    onChange={(e) => setIntervalDraft(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
                  />
                </>
              ) : (
                <>
                  <Label className="mb-1.5 block">Test every</Label>
                  <p className="text-[13px] text-ink">{control.test_interval_days ? `${control.test_interval_days} days` : "Default"}</p>
                </>
              )}
            </div>
          </div>
          {control.last_tested_by_name ? (
            <p className="mt-2 text-2xs text-faint">
              {`Recorded by ${control.last_tested_by_name}${control.last_tested_recorded_at ? ` on ${fmtDate(control.last_tested_recorded_at)}` : ""}.`}
            </p>
          ) : null}
        </div>
      </div>

      <div className="space-y-4">
        {notice?.ok ? <div className="notice notice-ok" role="status">{notice.ok}</div> : null}
        {notice?.skipped?.length ? (
          <div className="notice notice-warn" role="status">
            <p className="font-medium">{notice.skipped.length} skipped</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs">
              {notice.skipped.map((s, i) => <li key={i}>{s}</li>)}
            </ul>
          </div>
        ) : null}
        {notice?.err ? <div className="notice notice-err" role="alert">{notice.err}</div> : null}

        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <Label>Evidence</Label>
            <Label className="tabular">{links.length}</Label>
          </div>
          {linksLoading ? (
            <Loading className="py-4">Loading evidence…</Loading>
          ) : linksError ? (
            <div className="notice notice-err" role="alert">{linksError}</div>
          ) : links.length === 0 ? (
            <p className="text-xs text-danger">No evidence attached.</p>
          ) : (
            <ul className="divide-y divide-line overflow-hidden rounded-lg border border-line bg-surface">
              {links.map((l) => {
                const ds = DOC_STATUS[l.document_status] || { label: l.document_status, tone: "muted" };
                return (
                  <li key={l.id} className="flex items-start gap-3 px-3 py-2.5">
                    <PaperclipIcon className="mt-1 h-3.5 w-3.5 shrink-0 text-faint" strokeWidth={2} aria-hidden="true" />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <button type="button" onClick={() => openLink(l)} title="Open in browser"
                                className="truncate text-left text-[13px] font-medium text-ink transition-colors duration-150 ease-out hover:text-accent">
                          {l.document_name}
                        </button>
                        <Badge tone={ds.tone} dot>{ds.label}</Badge>
                      </div>
                      <p className="truncate font-mono text-2xs text-faint">{l.folder_path}</p>
                      {l.note ? <p className="mt-1 text-xs text-muted">{l.note}</p> : null}
                      {l.linked_by_name ? <p className="mt-0.5 text-2xs text-faint">Attached by {l.linked_by_name}</p> : null}
                    </div>
                    {l.can_unlink ? (
                      <Button size="sm" variant="ghost" onClick={() => askUnlink(l)} disabled={busy} aria-label={`Remove ${l.document_name} as evidence`}>
                        Remove
                      </Button>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {canLink ? (
          <form onSubmit={attach} className="rounded-lg border border-line bg-surface p-3">
            <Label className="mb-2 block">Attach evidence</Label>
            {!docChoices ? (
              choicesError ? (
                <div className="notice notice-err" role="alert">{choicesError}</div>
              ) : (
                <Loading className="py-3">Loading documents…</Loading>
              )
            ) : (
              <>
                <label htmlFor={`attach-docs-${id}`} className="field-label">Documents</label>
                {available.length === 0 && !capped ? (
                  <p className="text-xs text-muted">No documents left to attach.</p>
                ) : (
                  <>
                    {/* Enter in the search box must not submit the attach form. */}
                    <input
                      id={`attach-docs-${id}`}
                      className="input input-sm"
                      placeholder="Find a document"
                      value={docQuery}
                      onChange={(e) => setDocQuery(e.target.value)}
                      onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); }}
                    />
                    <div className="mt-2 max-h-[200px] overflow-y-auto rounded-lg border border-line">
                      {visibleDocs.length === 0 ? (
                        <p className="px-3 py-3 text-xs text-muted">
                          {searching ? "Searching every document…" : "No documents match."}
                        </p>
                      ) : (
                        <ul className="divide-y divide-line">
                          {visibleDocs.map((d) => (
                            <li key={d.id}>
                              <label className="flex cursor-pointer items-start gap-2 px-3 py-1.5 hover:bg-surface-2">
                                <input
                                  type="checkbox"
                                  className="mt-1"
                                  checked={picked(d.id)}
                                  onChange={() => toggleDoc(d)}
                                  aria-label={`Attach ${d.name}`}
                                />
                                <span className="min-w-0">
                                  <span className="block truncate text-[13px] text-ink">{d.name}</span>
                                  <Label className="block truncate">{d.path}</Label>
                                </span>
                              </label>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                    {searchError ? (
                      <p className="mt-1.5 text-2xs text-danger" role="alert">{searchError}</p>
                    ) : null}
                  </>
                )}
                <div className="mt-3 flex flex-wrap items-end gap-2">
                  <div className="min-w-[200px] flex-1">
                    <label htmlFor={`attach-note-${id}`} className="field-label">Note (optional)</label>
                    <input
                      id={`attach-note-${id}`}
                      className="input input-sm"
                      value={note}
                      maxLength={255}
                      onChange={(e) => setNote(e.target.value)}
                      placeholder="Why this document applies"
                    />
                  </div>
                  <Button type="submit" variant="primary" size="sm" disabled={busy || !selDocs.length}>
                    {busy
                      ? "Attaching…"
                      : selDocs.length
                        ? `Attach ${selDocs.length} ${selDocs.length === 1 ? "document" : "documents"}`
                        : "Attach"}
                  </Button>
                </div>
              </>
            )}
          </form>
        ) : null}
      </div>
      <DocumentViewer open={!!viewing} {...(viewing || {})} onClose={() => setViewing(null)} />
      {confirmDialog}
    </div>
  );
}

function ReadinessBreakdown({ readiness }) {
  const band = READINESS_BAND[readiness.band] || READINESS_BAND.not_started;
  if (readiness.score === null) {
    return (
      <div className="rounded-xl border border-line bg-surface p-3">
        <Label as="p">Readiness</Label>
        <p className="mt-1 text-xs text-muted">Marked not applicable.</p>
      </div>
    );
  }
  return (
    <div className="rounded-xl border border-line bg-surface p-3">
      <div className="flex items-baseline justify-between gap-2">
        <Label as="p">Readiness</Label>
        <span className="flex items-baseline gap-2">
          <span className="tabular font-mono text-[17px] font-semibold text-ink">
            {readiness.score}
          </span>
          <Badge tone={band.tone}>{band.label}</Badge>
        </span>
      </div>
      <ul className="mt-2 space-y-1">
        {readiness.components.map((c) => (
          <li key={c.key} className="flex items-baseline justify-between gap-3">
            <span className={cn("text-xs", c.earned ? "text-muted" : "text-faint")}>{c.label}</span>
            <span className={cn(
              "tabular shrink-0 font-mono text-xs",
              c.earned ? "text-success" : c.points ? "text-warning" : "text-faint"
            )}>
              {c.points}/{c.weight}
            </span>
          </li>
        ))}
        {readiness.penalty ? (
          <li className="flex items-baseline justify-between gap-3 border-t border-line pt-1">
            <span className="text-xs text-danger">
              {readiness.open_risks} open {readiness.open_risks === 1 ? "risk" : "risks"}
            </span>
            <span className="tabular shrink-0 font-mono text-xs text-danger">
              −{readiness.penalty}
            </span>
          </li>
        ) : null}
      </ul>
      {readiness.next_best_action ? (
        <p className="mt-2 border-t border-line pt-2 text-xs text-muted">
          <span className="text-faint">Next: </span>{readiness.next_best_action}
        </p>
      ) : null}
    </div>
  );
}
