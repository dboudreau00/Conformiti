import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  DownloadIcon,
  FileUpIcon,
  FolderPlusIcon,
  KeyRoundIcon,
  MoreHorizontalIcon,
  SearchIcon,
  Trash2Icon,
  UploadIcon,
  XIcon,
} from "lucide-react";
import api, { downloadFile, fetchAll, isTruncated } from "../api/client.js";
import DocumentViewer, { documentViewerProps } from "../components/documents/DocumentViewer.jsx";
import { ControlPicker } from "../components/controls/ControlPicker.jsx";
import { Badge, Dot } from "../components/ui/Badge.jsx";
import { Button, IconButton } from "../components/ui/Button.jsx";
import { useConfirm } from "../components/ui/Dialog.jsx";
import { Empty, Label, LoadError, Loading, Panel, PanelHeader } from "../components/ui/Panel.jsx";
import { SegmentedControl } from "../components/ui/SegmentedControl.jsx";
import { Collapse, EASE, PanelTransition, Stack, StackItem } from "../components/layout/PanelTransition.jsx";
import { FolderTree } from "../components/documents/FolderTree.jsx";
import { cn } from "../utils/cn.js";
import { errorText, loadFailReason as failReason } from "../utils/a11y.js";
import { useDeepLink } from "../utils/deepLink.js";
import { fmtDate } from "../utils/format.js";
import { DOC_STATUS, dueLabel, dueTone, toneVar } from "../utils/tone.js";

const CADENCE = [
  ["none", "No review"], ["monthly", "Monthly"], ["quarterly", "Quarterly"],
  ["semiannual", "Every 6 months"], ["annual", "Annual"], ["biennial", "Every 2 years"],
];
const LEVELS = [["view", "View"], ["edit", "Edit"], ["manage", "Manage"]];
const ACCESS_TONE = { manage: "accent", edit: "info", view: "muted" };
const GRANT_BY = [{ id: "role", label: "Role" }, { id: "user", label: "User" }];
const EMPTY_UPLOAD = { name: "", cadence: "annual", owner: "", file: null };
const MAX_CHIPS = 3;

// Mirrors Document.CADENCE_MONTHS on the server: a cadence missing here schedules no next review at all.
const CADENCE_MONTHS = { monthly: 1, quarterly: 3, semiannual: 6, annual: 12, biennial: 24 };

const COL_GAP = 12; // gap-3 on the header and every row
const ROW_PAD = 40; // px-5, both sides
const track = (px, fr) => [fr ? `minmax(${px}px, ${fr}fr)` : `${px}px`, px];
function columns(tracks) {
  return {
    template: tracks.map(([t]) => t).join(" "),
    minWidth: tracks.reduce((n, [, px]) => n + px, 0) + COL_GAP * (tracks.length - 1) + ROW_PAD,
  };
}
const DOC_TRACKS = [
  track(176, 1.6),
  track(100), // room for the quarantined badge under the status
  track(92),
  track(80, 1),
  track(56),
  track(112, 1),
];
const DOC_COLS = columns(DOC_TRACKS);
const DOC_COLS_EDIT = columns([...DOC_TRACKS, track(28)]);
const SEARCH_COLS = columns([track(176, 1.6), track(140, 1), track(100), track(92), track(80, 1)]);

function findNode(nodes, id) {
  for (const n of nodes) {
    if (n.id === id) return n;
    const hit = findNode(n.children || [], id);
    if (hit) return hit;
  }
  return null;
}

function MapEditor({ doc, choices, busy, onAdd, onRemove }) {
  const linked = new Set((doc.satisfies || []).map((s) => s.control));
  const options = (choices || []).filter((c) => !linked.has(c.id));
  const selectId = `map-control-${doc.id}`;
  return (
    <div className="border-t border-line bg-surface-2 px-5 py-3">
      <Label className="mb-2 block">Satisfies controls</Label>
      <div className="flex flex-wrap gap-1.5">
        {doc.satisfies?.length ? (
          doc.satisfies.map((s) => (
            <Badge key={s.link_id} tone="accent" className="max-w-full pr-1">
              <span className="font-mono">{s.label}</span>
              <span className="max-w-[240px] truncate text-muted">{s.title}</span>
              <button
                type="button"
                aria-label={`Remove ${s.label} from this document`}
                title="Remove"
                disabled={busy}
                onClick={() => onRemove(s)}
                className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-accent/70 transition-colors duration-150 ease-out hover:bg-accent/15 hover:text-accent disabled:opacity-50"
              >
                <XIcon className="h-3 w-3" strokeWidth={2.5} aria-hidden="true" />
              </button>
            </Badge>
          ))
        ) : (
          <span className="text-xs text-faint">Not linked to any control yet.</span>
        )}
      </div>
      <div className="mt-3 max-w-lg">
        <ControlPicker
          id={selectId}
          label="Link a control"
          placeholder="Link a control by reference or title"
          controls={choices ? options : null}
          disabled={busy}
          onPick={(c) => onAdd(String(c.id))}
        />
      </div>
    </div>
  );
}

function RenameEditor({ doc, value, onChange, onSubmit, onCancel, busy }) {
  const id = `rename-${doc.id}`;
  return (
    <form onSubmit={onSubmit} className="flex flex-wrap items-center gap-2 border-t border-line bg-surface-2 px-5 py-3">
      <label htmlFor={id} className="field-label mb-0 shrink-0">New name</label>
      <input id={id} className="input input-sm max-w-md" value={value} onChange={(e) => onChange(e.target.value)} autoFocus required />
      <Button size="sm" variant="primary" type="submit" disabled={busy || !value.trim()}>Save changes</Button>
      <Button size="sm" variant="ghost" onClick={onCancel} disabled={busy}>Cancel</Button>
    </form>
  );
}

// Per document: a closing menu stays in the page during its exit while the next row's opens, so their ids must differ.
const menuId = (doc) => `doc-actions-${doc.id}`;

/** The menu renders at the page root (DocActionsMenu): inside the overflow-x-auto table or a transformed motion
 * element it would be clipped or mis-placed. Enter, Space and ArrowDown open it on the first item, ArrowUp on the last. */
function RowActionsTrigger({ doc, open, busy, onToggle }) {
  return (
    <IconButton
      label={`Actions for ${doc.name}`}
      aria-haspopup="menu"
      aria-expanded={open}
      aria-controls={open ? menuId(doc) : undefined}
      disabled={busy}
      data-actions-trigger="true"
      onClick={(e) => onToggle(doc, e.currentTarget)}
      onKeyDown={(e) => {
        if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
        e.preventDefault();
        onToggle(doc, e.currentTarget, e.key === "ArrowUp" ? "last" : "first", true);
      }}
    >
      <MoreHorizontalIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />
    </IconButton>
  );
}

const MENU_GAP = 6;
const MENU_EDGE = 8;

/** A WAI-ARIA menu: focus moves to an item on open, arrows wrap, Home and End jump, Escape or Tab closes it and refocuses
 * the trigger (choosing an item does the same before its action runs, so a dialog it opens hands focus back to the trigger).
 * Positioned from the trigger's rect and re-positioned on scroll and resize; it opens upwards when there is no room below. */
function DocActionsMenu({
  doc, trigger, focusAt, openRequest, mapOpen, renameOpen, onMap, onRename, onMarkReviewed, onNewVersion, onClose,
}) {
  const ref = useRef(null);

  // Placed by writing to the node, not state, so it is in place before the first paint and before focus moves in.
  useLayoutEffect(() => {
    function place() {
      const el = ref.current;
      if (!el) return;
      if (!trigger.isConnected) { onClose(); return; }
      const r = trigger.getBoundingClientRect();
      const vw = document.documentElement.clientWidth;
      const vh = document.documentElement.clientHeight;
      const h = el.offsetHeight;
      const below = vh - r.bottom - MENU_GAP - MENU_EDGE;
      const above = r.top - MENU_GAP - MENU_EDGE;
      const up = h > below && above > below;
      el.style.top = `${up ? r.top - MENU_GAP - h : r.bottom + MENU_GAP}px`;
      el.style.left = `${Math.max(MENU_EDGE, Math.min(r.right - el.offsetWidth, vw - MENU_EDGE - el.offsetWidth))}px`;
      el.style.transformOrigin = up ? "bottom right" : "top right";
    }
    place();
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    // A notice arriving above the table moves the row without any scroll.
    const grown = new ResizeObserver(place);
    grown.observe(document.body);
    return () => {
      window.removeEventListener("scroll", place, true);
      window.removeEventListener("resize", place);
      grown.disconnect();
    };
  }, [trigger, onClose]);

  useLayoutEffect(() => {
    const items = ref.current?.querySelectorAll('[role="menuitem"]') || [];
    items[focusAt === "last" ? items.length - 1 : 0]?.focus({ preventScroll: true });
    // Focus moves in on every open request, not once per mount: AnimatePresence can bring the same instance back mid-exit.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openRequest]);

  useEffect(() => {
    const onDown = (e) => {
      if (ref.current && ref.current.contains(e.target)) return;
      if (e.target.closest?.("[data-actions-trigger]")) return;
      onClose();
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [onClose]);

  function backToTrigger() {
    onClose();
    trigger.focus();
  }
  function pick(fn) {
    backToTrigger();
    fn();
  }
  function onKeyDown(e) {
    const items = Array.from(ref.current?.querySelectorAll('[role="menuitem"]') || []);
    const at = items.indexOf(document.activeElement);
    const go = (i) => { e.preventDefault(); items[(i + items.length) % items.length]?.focus(); };
    switch (e.key) {
      case "ArrowDown": go(at + 1); break;
      case "ArrowUp": go(at < 0 ? items.length - 1 : at - 1); break;
      case "Home": go(0); break;
      case "End": go(items.length - 1); break;
      case "Escape":
      case "Tab":
        e.preventDefault();
        e.stopPropagation();
        backToTrigger();
        break;
      default:
    }
  }

  const item = (label, fn, on = false) => (
    <li role="none">
      <button
        type="button"
        role="menuitem"
        tabIndex={-1}
        onClick={() => pick(fn)}
        className={cn(
          "block w-full rounded-lg px-2.5 py-2 text-left text-[13px] transition-colors duration-150 ease-out",
          on ? "bg-accent/10 text-accent" : "text-ink hover:bg-surface-2"
        )}
      >
        {label}
      </button>
    </li>
  );

  return (
    <motion.div
      ref={ref}
      id={menuId(doc)}
      role="menu"
      aria-label={`Actions for ${doc.name}`}
      onKeyDown={onKeyDown}
      initial={{ opacity: 0, y: -6, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, y: -4, scale: 0.98 }}
      transition={{ duration: 0.16, ease: EASE }}
      style={{ position: "fixed", zIndex: 50 }}
      className="w-[200px] overflow-hidden rounded-xl border border-line bg-surface shadow-pop"
    >
      <ul role="none" className="p-1.5">
        {/* Choosing Map or Rename again closes its editor; the label says so, as a menu item cannot carry a pressed state. */}
        {item(mapOpen ? "Close control mapping" : "Map to controls", onMap, mapOpen)}
        {item(renameOpen ? "Cancel rename" : "Rename", onRename, renameOpen)}
        {item("Mark reviewed", onMarkReviewed)}
        {item("Upload new version", onNewVersion)}
      </ul>
    </motion.div>
  );
}

function AccessEditor({ perms, permsErr, onRetry, roles, users, busy, grantBy, onGrantBy, grant, onGrantChange, onGrant, onRevoke }) {
  const list = grantBy === "role" ? roles : users;
  return (
    // A region named by its heading: when the last grant is revoked, the focus goes to that heading.
    <div id="folder-access" role="region" aria-labelledby="folder-access-title" className="border-b border-line bg-surface-2 px-5 py-4">
      <div className="mb-3 flex items-center justify-between gap-4">
        <Label as="h3" id="folder-access-title" className="whitespace-normal">Folder access</Label>
        {permsErr ? <Label>- grants</Label> : perms ? <Label>{perms.length} {perms.length === 1 ? "grant" : "grants"}</Label> : null}
      </div>
      {permsErr ? (
        <LoadError what="Folder access" reason={permsErr.reason} onRetry={onRetry} className="py-4" />
      ) : perms === null ? (
        <Loading className="py-4" />
      ) : perms.length === 0 ? (
        <p className="text-xs text-faint">No explicit grants.</p>
      ) : (
        <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
          {perms.map((p) => {
            const who = p.role_name || p.user_name || p.username || "-";
            return (
              <li key={p.id} className="flex items-center gap-3 px-3 py-2">
                <span className="min-w-0 flex-1 truncate text-[13px] text-ink">{who}</span>
                <Badge tone="faint" mono>{p.role ? "role" : "user"}</Badge>
                <Badge tone={ACCESS_TONE[p.access_level] || "muted"} mono>{p.access_level}</Badge>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => onRevoke(p, who)}
                  disabled={busy}
                  aria-label={`Revoke ${p.access_level} access for ${who}`}
                >
                  Revoke
                </Button>
              </li>
            );
          })}
        </ul>
      )}
      <form onSubmit={onGrant} className="mt-3 flex flex-wrap items-end gap-2">
        <div>
          <Label className="mb-1.5 block">Grant by</Label>
          <SegmentedControl options={GRANT_BY} value={grantBy} onChange={onGrantBy} layoutId="doc-grant-by" ariaLabel="Grant by" />
        </div>
        <div className="min-w-[200px] flex-1">
          <label htmlFor="grant-target" className="field-label">{grantBy === "role" ? "Role" : "User"}</label>
          <select
            id="grant-target"
            className="input input-sm"
            value={grant.target}
            onChange={(e) => onGrantChange({ ...grant, target: e.target.value })}
            disabled={busy}
          >
            <option value="">{!list ? "Loading…" : grantBy === "role" ? "Choose a role…" : "Choose a user…"}</option>
            {(list || []).map((x) => (
              <option key={x.id} value={x.id}>
                {grantBy === "role" ? x.name : x.full_name || x.username}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="grant-level" className="field-label">Level</label>
          <select
            id="grant-level"
            className="input input-sm"
            value={grant.level}
            onChange={(e) => onGrantChange({ ...grant, level: e.target.value })}
            disabled={busy}
          >
            {LEVELS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
        <Button size="sm" variant="primary" type="submit" disabled={busy || !grant.target}>Grant</Button>
      </form>
    </div>
  );
}

export default function Documents({ me }) {
  const [tree, setTree] = useState([]);
  const [treeLoading, setTreeLoading] = useState(true);
  // A failed read is { reason }, never an empty list: an empty tree would read as "No folders yet" and offer to make the first.
  const [treeErr, setTreeErr] = useState(null);
  const [expanded, setExpanded] = useState(() => new Set());
  const [folderId, setFolderId] = useState(null);
  const [docs, setDocs] = useState([]);
  const [docsLoading, setDocsLoading] = useState(false);
  const [docsErr, setDocsErr] = useState(null);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);

  const [users, setUsers] = useState(null);
  const [roles, setRoles] = useState(null);
  const [controlChoices, setControlChoices] = useState(null);

  const [showUpload, setShowUpload] = useState(false);
  const [upload, setUpload] = useState(EMPTY_UPLOAD);
  const [showPerms, setShowPerms] = useState(false);
  const [perms, setPerms] = useState(null);
  const [permsErr, setPermsErr] = useState(null);
  const [grantBy, setGrantBy] = useState("role");
  const [grant, setGrant] = useState({ target: "", level: "view" });
  const [editor, setEditor] = useState(null);
  const [renameValue, setRenameValue] = useState("");
  const [newFolder, setNewFolder] = useState("");
  const [viewing, setViewing] = useState(null);
  const [actionsFor, setActionsFor] = useState(null);

  const fileRef = useRef(null);
  const versionRef = useRef(null);
  const versionDoc = useRef(null);
  const docsReq = useRef(0);
  const menuRequests = useRef(0);
  const expandedOnce = useRef(false);

  const folder = useMemo(() => findNode(tree, folderId), [tree, folderId]);
  const canEdit = !!folder && ["edit", "manage"].includes(folder.my_access);
  // A root folder has no parent to grant creation: it takes the workspace-wide manage_folders capability.
  const canManageFolders = !!me?.capabilities?.manage_folders || !!me?.is_superuser;
  const { ask, confirmDialog } = useConfirm();
  const canManage = !!folder && folder.my_access === "manage";
  const canDelete = canManage && !folder.is_seeded;

  async function run(fn, okText) {
    setMsg(null);
    setBusy(true);
    try {
      await fn();
      if (okText) setMsg({ ok: true, text: okText });
      return true;
    } catch (e) {
      setMsg({ ok: false, text: errorText(e) });
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function loadTree() {
    try {
      const r = await api.get("/folders/tree/");
      setTree(r.data);
      setTreeErr(null);
      if (!expandedOnce.current) {
        expandedOnce.current = true;
        setExpanded(new Set(r.data.map((n) => n.id)));
      }
    } catch (e) {
      // expandedOnce marks a loaded tree: a failed refresh keeps it on screen with a notice, only a failed first load shows the error.
      if (expandedOnce.current) setMsg({ ok: false, text: errorText(e, "Couldn't load the folder tree.") });
      else setTreeErr({ reason: failReason(e) });
    } finally {
      setTreeLoading(false);
    }
  }
  useEffect(() => { loadTree(); }, []);
  function retryTree() {
    setTreeErr(null);
    setTreeLoading(true);
    loadTree();
  }

  // fetchAll follows the paginated list's next links, so a folder with more than a page is never silently truncated.
  async function loadDocs(id, { silent = false } = {}) {
    const req = ++docsReq.current;
    if (!silent) setDocsLoading(true);
    setDocsErr(null);
    try {
      const rows = await fetchAll(`/documents/?folder=${id}`);
      if (req === docsReq.current) setDocs(rows);
    } catch (e) {
      if (req === docsReq.current) {
        setDocs([]);
        setDocsErr({ reason: failReason(e) });
      }
    } finally {
      if (req === docsReq.current) setDocsLoading(false);
    }
  }

  function selectFolder(node) {
    if (node.id === folderId) return;
    setFolderId(node.id);
    setShowPerms(false);
    permsReq.current += 1; // drop a reply still on its way for the old folder
    setPerms(null);
    setEditor(null);
    setShowUpload(false);
    setMsg(null);
    setActionsFor(null);
    loadDocs(node.id);
  }
  /** openOnly is for the trigger's arrow keys: they open the menu and never close it. Every open carries a fresh
   * openRequest, which moves focus into the menu even when no new menu mounts. */
  function toggleActions(doc, trigger, focusAt = "first", openOnly = false) {
    const openRequest = ++menuRequests.current;
    setActionsFor((cur) => (cur?.doc.id === doc.id && !openOnly ? null : { doc, trigger, focusAt, openRequest }));
  }
  // Stable, because the menu re-binds its listeners whenever it changes.
  const closeActions = useCallback(() => setActionsFor(null), []);
  // The folder on screen when the refresh runs, not the one a write started in: an upload that finishes after the
  // person has opened another folder must not put the first folder's rows under the second one's name.
  const folderNow = useRef(folderId);
  folderNow.current = folderId;
  const refreshDocs = () => { if (folderNow.current != null) loadDocs(folderNow.current, { silent: true }); };

  const [query, setQuery] = useState("");
  const [hits, setHits] = useState(null);
  const [searching, setSearching] = useState(false);
  // A failed search is not an empty one: "0 matches, try a shorter word" would send the reader off to retype a real name.
  const [searchErr, setSearchErr] = useState(null);
  const [searchTry, setSearchTry] = useState(0);
  const searchReq = useRef(0);
  // A link from the search box or a dashboard card arrives as ?search=<name>.
  useDeepLink((params) => {
    const text = params.get("search");
    if (text !== null) setQuery(text);
  });
  useEffect(() => {
    const q = query.trim();
    setSearchErr(null);
    if (q.length < 2) {
      searchReq.current += 1;
      setHits(null);
      setSearching(false);
      return undefined;
    }
    const req = ++searchReq.current;
    setSearching(true);
    const t = setTimeout(async () => {
      try {
        const rows = await fetchAll(`/documents/?search=${encodeURIComponent(q)}&ordering=name`);
        if (req === searchReq.current) setHits(rows);
      } catch (e) {
        if (req === searchReq.current) {
          setHits([]);
          setSearchErr({ reason: failReason(e) });
        }
      } finally {
        if (req === searchReq.current) setSearching(false);
      }
    }, 250);
    return () => clearTimeout(t);
  }, [query, searchTry]);

  function jumpTo(doc) {
    const node = findNode(tree, doc.folder);
    if (!node) return;
    setExpanded((prev) => {
      const next = new Set(prev);
      const walk = (nodes, trail) => {
        for (const n of nodes) {
          if (n.id === doc.folder) { trail.forEach((id) => next.add(id)); return true; }
          if (n.children?.length && walk(n.children, [...trail, n.id])) return true;
        }
        return false;
      };
      walk(tree, []);
      return next;
    });
    setQuery("");
    selectFolder(node);
  }

  function toggleNode(id, open) {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (open) next.add(id); else next.delete(id);
      return next;
    });
  }

  async function ensureUsers() {
    if (users) return;
    try { setUsers(await fetchAll("/users/")); }
    catch (e) { setMsg({ ok: false, text: errorText(e, "Couldn't load the user list.") }); }
  }
  async function ensureRoles() {
    if (roles) return;
    try { setRoles(await fetchAll("/roles/")); }
    catch (e) { setMsg({ ok: false, text: errorText(e, "Couldn't load the role list.") }); }
  }
  async function ensureControls() {
    if (controlChoices) return;
    try {
      const r = await api.get("/control-evidence/choices/");
      setControlChoices(r.data.controls || []);
    } catch (e) {
      setMsg({ ok: false, text: errorText(e, "Couldn't load the control catalogue.") });
    }
  }

  function toggleUpload() {
    if (!canEdit) return;
    const next = !showUpload;
    setShowUpload(next);
    if (next) ensureUsers();
  }
  async function submitUpload(e) {
    e.preventDefault();
    if (!upload.file) { setMsg({ ok: false, text: "Choose a file first." }); return; }
    const fd = new FormData();
    fd.append("folder", folder.id);
    fd.append("name", upload.name.trim());
    fd.append("review_cadence", upload.cadence);
    if (upload.owner) fd.append("owner", upload.owner);
    fd.append("file", upload.file);
    const ok = await run(() => api.post("/documents/", fd), "Document uploaded.");
    if (ok) {
      setUpload(EMPTY_UPLOAD);
      if (fileRef.current) fileRef.current.value = "";
      setShowUpload(false);
      refreshDocs();
      loadTree();
    }
  }

  async function downloadDoc(d) {
    setMsg(null);
    try {
      await downloadFile(`/documents/${d.id}/download/`, d.download_name || d.name);
    } catch (e) {
      setMsg({ ok: false, text: errorText(e, "Couldn't download this file.") });
    }
  }
  function toggleMap(d) {
    if (editor?.id === d.id && editor.mode === "map") { setEditor(null); return; }
    setEditor({ id: d.id, mode: "map" });
    ensureControls();
  }
  async function addLink(d, controlId) {
    if (!controlId) return;
    await run(() => api.post("/control-evidence/", { control: Number(controlId), document: d.id }), "Control linked.");
    refreshDocs(); // always refresh: a duplicate or race is best resolved with server truth
  }
  // Asks first, as the Controls screen does for the same link: the control may lose readiness points.
  function removeLink(d, s) {
    ask({
      title: `Remove ${s.label} from ${d.name}?`,
      description: `The document stays in the library, but ${s.label} may lose readiness points.`,
      confirmLabel: "Remove",
      onConfirm: async () => {
        await api.delete(`/control-evidence/${s.link_id}/`);
        setMsg({ ok: true, text: "Control removed from this document." });
        refreshDocs();
      },
    });
  }

  function toggleRename(d) {
    if (editor?.id === d.id && editor.mode === "rename") { setEditor(null); return; }
    setEditor({ id: d.id, mode: "rename" });
    setRenameValue(d.name);
  }
  async function submitRename(e, d) {
    e.preventDefault();
    const name = renameValue.trim();
    if (!name) return;
    const ok = await run(() => api.post(`/documents/${d.id}/rename/`, { name }), "Document renamed.");
    if (ok) { setEditor(null); refreshDocs(); }
  }

  // Runs inside the confirmation dialog, so a failure must throw: the dialog stays open and says why.
  // Through run() it would be swallowed and the dialog would close as if the action had succeeded.
  async function markReviewed(d) {
    setMsg(null);
    setBusy(true);
    try {
      await api.post(`/documents/${d.id}/mark_reviewed/`);
    } catch (e) {
      throw new Error(errorText(e, "The review could not be recorded."));
    } finally {
      setBusy(false);
    }
    setMsg({ ok: true, text: "Marked as reviewed." });
    refreshDocs();
  }
  // The confirmation must say everything the server does: marking reviewed also approves the document, whatever its status was.
  function confirmMarkReviewed(d) {
    const months = CADENCE_MONTHS[d.review_cadence];
    const from = DOC_STATUS[d.status]?.label || d.status;
    ask({
      title: `Mark ${d.name} reviewed?`,
      description: [
        "Today becomes the review date.",
        months
          ? `The next review falls due in ${months} ${months === 1 ? "month" : "months"}.`
          : "It has no review cadence, so no next review is scheduled.",
        d.status === "approved" ? null : `Its status changes from ${from} to Approved.`,
        "This is written to the audit trail.",
      ].filter(Boolean).join(" "),
      confirmLabel: "Mark reviewed",
      tone: "primary",
      onConfirm: () => markReviewed(d),
    });
  }

  function pickVersion(d) {
    versionDoc.current = d;
    versionRef.current?.click();
  }
  async function onVersionFile(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    const d = versionDoc.current;
    if (!file || !d) return;
    const fd = new FormData();
    fd.append("file", file);
    const ok = await run(() => api.post(`/documents/${d.id}/new_version/`, fd), "New version uploaded.");
    if (ok) refreshDocs();
  }

  // A slow reply for a folder the user has left must not replace the access list of the one now on screen.
  const permsReq = useRef(0);
  async function loadPerms(id) {
    const req = ++permsReq.current;
    setPermsErr(null);
    try {
      const r = await api.get(`/folders/${id}/permissions/`);
      if (req === permsReq.current) setPerms(r.data);
    } catch (e) {
      if (req === permsReq.current) setPermsErr({ reason: failReason(e) });
    }
  }
  function togglePerms() {
    const next = !showPerms;
    setShowPerms(next);
    if (next) {
      setPerms(null);
      setPermsErr(null);
      loadPerms(folder.id);
      ensureRoles();
      ensureUsers();
    }
  }
  function changeGrantBy(id) {
    setGrantBy(id);
    setGrant((g) => ({ ...g, target: "" }));
  }
  async function submitGrant(e) {
    e.preventDefault();
    if (!grant.target) return;
    const payload = { folder: folder.id, access_level: grant.level };
    payload[grantBy === "role" ? "role" : "user"] = Number(grant.target);
    const ok = await run(() => api.post("/folder-permissions/", payload), "Access granted.");
    if (ok) { setGrant((g) => ({ ...g, target: "" })); loadPerms(folder.id); }
  }
  // Runs inside the confirmation dialog, so a failure must throw: the dialog stays open and says why.
  async function revokeGrant(id) {
    setMsg(null);
    setBusy(true);
    try {
      await api.delete(`/folder-permissions/${id}/`);
    } catch (e) {
      throw new Error(errorText(e));
    } finally {
      setBusy(false);
    }
    setMsg({ ok: true, text: "Access revoked." });
    loadPerms(folder.id);
  }
  function confirmRevokeGrant(p, who) {
    ask({
      title: `Revoke ${who}'s ${p.access_level} access?`,
      description: "They lose this access to the folder and its subfolders unless another grant gives it back.",
      confirmLabel: "Revoke",
      onConfirm: () => revokeGrant(p.id),
    });
  }

  /** parentId: undefined creates inside the open folder, null at the root. */
  async function createFolder(e, parentId) {
    e.preventDefault();
    const name = newFolder.trim();
    if (!name) return;
    const parent = parentId === undefined ? folder.id : parentId;
    const ok = await run(() => api.post("/folders/", { name, parent }), "Folder created.");
    if (ok) {
      setNewFolder("");
      if (parent !== null) toggleNode(parent, true);
      loadTree();
    }
  }
  function deleteFolder() {
    ask({
      title: `Delete "${folder.name}"?`,
      description: "Everything inside it goes too: subfolders, documents and every version of them. This cannot be undone.",
      confirmLabel: "Delete folder",
      onConfirm: () => reallyDeleteFolder(),
    });
  }
  // Runs inside the confirmation dialog, so a failure must throw: through run() it closed the dialog as if the folder
  // had gone.
  async function reallyDeleteFolder() {
    const id = folder.id;
    setMsg(null);
    setBusy(true);
    try {
      await api.delete(`/folders/${id}/`);
    } catch (e) {
      throw new Error(errorText(e, "Couldn't delete the folder."));
    } finally {
      setBusy(false);
    }
    setMsg({ ok: true, text: "Folder deleted." });
    setFolderId(null);
    setDocs([]);
    setEditor(null);
    setShowPerms(false);
    setShowUpload(false);
    loadTree();
  }

  const mix = useMemo(
    () => Object.entries(DOC_STATUS).map(([key, m]) => ({ key, ...m, count: docs.filter((d) => d.status === key).length })),
    [docs]
  );
  // Counts show a dash until this folder's list has arrived: never zeros, or the previous folder's numbers.
  const countsKnown = !!folder && !docsLoading && !docsErr;
  const listed = countsKnown && docs.length > 0;
  const cols = canEdit ? DOC_COLS_EDIT : DOC_COLS;
  const meName = me?.full_name || me?.username || "Me";

  return (
    <PanelTransition>
      {confirmDialog}
      <AnimatePresence initial={false}>
        {msg ? (
          <motion.div
            key={`${msg.ok}-${msg.text}`}
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.18, ease: EASE }}
            className="mb-4"
          >
            <div
              className={cn("notice flex items-start justify-between gap-3", msg.ok ? "notice-ok" : "notice-err")}
              role={msg.ok ? "status" : "alert"}
            >
              <span>{msg.text}</span>
              <button
                type="button"
                aria-label="Dismiss"
                onClick={() => setMsg(null)}
                className="shrink-0 opacity-70 transition-opacity hover:opacity-100"
              >
                <XIcon className="h-3.5 w-3.5" />
              </button>
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>

      <Stack className="grid grid-cols-12 gap-4">
        <StackItem className="col-span-12 lg:col-span-3">
          <Panel className="overflow-hidden">
            <PanelHeader title="Folders" />
            {treeLoading ? (
              <Loading />
            ) : treeErr ? (
              <LoadError what="The folder list" reason={treeErr.reason} onRetry={retryTree} />
            ) : tree.length === 0 ? (
              <Empty
                title={canManageFolders ? "No folders yet" : "No folders visible to you"}
                action={canManageFolders ? (
                  <form onSubmit={(e) => createFolder(e, null)} className="flex items-center gap-2">
                    <input
                      className="input input-sm max-w-[200px]"
                      placeholder="First folder name"
                      aria-label="First folder name"
                      value={newFolder}
                      onChange={(e) => setNewFolder(e.target.value)}
                      disabled={busy}
                    />
                    <Button size="sm" variant="primary" type="submit" disabled={busy || !newFolder.trim()}>
                      Create folder
                    </Button>
                  </form>
                ) : null}
              />
            ) : (
              <FolderTree
                nodes={tree}
                selectedId={folderId}
                expanded={expanded}
                onToggle={toggleNode}
                onSelect={selectFolder}
                className="max-h-[60vh] overflow-y-auto"
              />
            )}
          </Panel>

          <Panel className="mt-4 p-4">
            <div className="mb-2 flex items-center justify-between gap-3">
              <Label>Status mix</Label>
              <Label className="truncate">{folder ? folder.name : "no folder"}</Label>
            </div>
            <ul className="space-y-2">
              {mix.map((m) => (
                <li key={m.key} className="flex items-center gap-2">
                  <Dot tone={m.tone} />
                  <span className="flex-1 text-xs text-muted">{m.label}</span>
                  <span className="tabular font-mono text-2xs text-ink">{countsKnown ? m.count : "-"}</span>
                </li>
              ))}
            </ul>
          </Panel>
        </StackItem>

        <StackItem className="col-span-12 lg:col-span-9">
          <Panel className="overflow-hidden">
            <div className="flex flex-wrap items-center gap-2 border-b border-line bg-surface-2 px-5 py-2.5">
              <div className="relative min-w-[240px] flex-1">
                <SearchIcon
                  className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-faint"
                  strokeWidth={2}
                  aria-hidden="true"
                />
                <input
                  type="search"
                  className="input input-sm pl-8"
                  value={query}
                  placeholder="Search documents by name or description"
                  aria-label="Search documents"
                  onChange={(e) => setQuery(e.target.value)}
                />
              </div>
              {hits !== null ? (
                <Label>
                  {searching ? "Searching…" : searchErr ? "- matches" : `${isTruncated(hits) ? "First " : ""}${hits.length} ${hits.length === 1 ? "match" : "matches"}`}
                </Label>
              ) : null}
              {query ? (
                <Button size="sm" variant="ghost" onClick={() => setQuery("")}>Clear</Button>
              ) : null}
            </div>
            {hits !== null ? (
              <section aria-label="Search results">
                {isTruncated(hits) && !searching && !searchErr ? (
                  <p className="notice notice-warn mx-5 my-3" role="status">
                    Showing the first {hits.length} matches. Narrow the search to see the rest.
                  </p>
                ) : null}
                {searching && hits.length === 0 ? (
                  <Loading>Searching…</Loading>
                ) : searchErr ? (
                  <LoadError what="The search results" reason={searchErr.reason} onRetry={() => setSearchTry((n) => n + 1)} />
                ) : hits.length === 0 ? (
                  <Empty title="No documents match" />
                ) : (
                  <div className="overflow-x-auto">
                    <div style={{ minWidth: SEARCH_COLS.minWidth }} role="table" aria-label="Matching documents">
                      <div
                        role="row"
                        className="grid gap-3 border-b border-line bg-surface-2 px-5 py-2"
                        style={{ gridTemplateColumns: SEARCH_COLS.template }}
                      >
                        <Label role="columnheader">Document</Label>
                        <Label role="columnheader">Folder</Label>
                        <Label role="columnheader">Status</Label>
                        <Label role="columnheader">Review due</Label>
                        <Label role="columnheader">Owner</Label>
                      </div>
                      <ul role="rowgroup" className="divide-y divide-line">
                        {hits.map((d) => {
                          const status = DOC_STATUS[d.status] || { label: d.status, tone: "muted" };
                          const days = d.days_until_review;
                          return (
                            <li
                              key={d.id}
                              role="row"
                              className="grid items-center gap-3 px-5 py-3 transition-colors duration-150 ease-out hover:bg-surface-2"
                              style={{ gridTemplateColumns: SEARCH_COLS.template }}
                            >
                              <span role="cell" className="flex min-w-0 items-center gap-1">
                                <button
                                  type="button"
                                  onClick={() => setViewing(documentViewerProps(d))}
                                  title="Open in browser"
                                  className="block min-w-0 max-w-full truncate text-left text-[13px] font-medium text-ink transition-colors duration-150 ease-out hover:text-accent"
                                >
                                  {d.name}
                                </button>
                                <IconButton label={`Download ${d.name}`} className="shrink-0" onClick={() => downloadDoc(d)}>
                                  <DownloadIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />
                                </IconButton>
                              </span>
                              <span role="cell" className="min-w-0">
                                <button
                                  type="button"
                                  onClick={() => jumpTo(d)}
                                  title="Open this folder"
                                  className="block max-w-full truncate text-left font-mono text-2xs uppercase tracking-label text-faint transition-colors duration-150 ease-out hover:text-accent"
                                >
                                  {d.folder_path}
                                </button>
                              </span>
                              <span role="cell"><Badge tone={status.tone} dot>{status.label}</Badge></span>
                              <span role="cell" className="flex flex-col items-start gap-1">
                                <span className="tabular font-mono text-xs" style={{ color: toneVar(dueTone(days)) }}>
                                  {fmtDate(d.next_review_date)}
                                </span>
                                <Badge tone={dueTone(days)} mono>{dueLabel(days)}</Badge>
                              </span>
                              <span role="cell" className={cn("truncate text-xs", d.owner_name ? "text-muted" : "text-faint")}>
                                {d.owner_name || "-"}
                              </span>
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  </div>
                )}
              </section>
            ) : !folder ? (
              <Empty title="Select a folder" className="py-20" />
            ) : (
              <>
                <PanelHeader title={folder.name}>
                  <div className="flex flex-wrap items-center justify-end gap-2">
                    {canEdit ? (
                      <Button
                        size="sm"
                        variant="primary"
                        icon={<UploadIcon className="h-3.5 w-3.5" strokeWidth={2} />}
                        aria-expanded={showUpload}
                        aria-controls={showUpload ? "doc-upload-form" : undefined}
                        onClick={toggleUpload}
                        disabled={busy}
                      >
                        Upload document
                      </Button>
                    ) : null}
                    <Label>{countsKnown ? `${isTruncated(docs) ? "First " : ""}${docs.length} ${docs.length === 1 ? "document" : "documents"}` : "- documents"}</Label>
                    <Badge tone={ACCESS_TONE[folder.my_access] || "faint"} mono>{folder.my_access || "no access"}</Badge>
                    {folder.is_seeded ? <Badge tone="faint" mono>framework</Badge> : null}
                    {canManage ? (
                      <Button
                        size="sm"
                        icon={<KeyRoundIcon className="h-3.5 w-3.5" strokeWidth={2} />}
                        aria-expanded={showPerms}
                        aria-controls={showPerms ? "folder-access" : undefined}
                        onClick={togglePerms}
                        disabled={busy}
                      >
                        {showPerms ? "Hide access" : "Manage access"}
                      </Button>
                    ) : null}
                    {canDelete ? (
                      <Button
                        size="sm"
                        variant="danger"
                        icon={<Trash2Icon className="h-3.5 w-3.5" strokeWidth={2} />}
                        onClick={deleteFolder}
                        disabled={busy}
                      >
                        Delete folder
                      </Button>
                    ) : null}
                  </div>
                </PanelHeader>

                <AnimatePresence initial={false}>
                  {showUpload && canEdit ? (
                    <Collapse key="upload" open>
                      <form id="doc-upload-form" onSubmit={submitUpload} className="space-y-3 border-b border-line bg-surface-2 px-5 py-4">
                        <div className="grid gap-3 sm:grid-cols-2">
                          <div className="sm:col-span-2">
                            <label htmlFor="upload-name" className="field-label">Document name</label>
                            <input
                              id="upload-name"
                              className="input input-sm"
                              placeholder="e.g. Access Control Policy"
                              value={upload.name}
                              onChange={(e) => setUpload((u) => ({ ...u, name: e.target.value }))}
                              required
                            />
                          </div>
                          <div>
                            <label htmlFor="upload-cadence" className="field-label">Review cadence</label>
                            <select
                              id="upload-cadence"
                              className="input input-sm"
                              value={upload.cadence}
                              onChange={(e) => setUpload((u) => ({ ...u, cadence: e.target.value }))}
                            >
                              {CADENCE.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                            </select>
                          </div>
                          <div>
                            <label htmlFor="upload-owner" className="field-label">Owner</label>
                            <select
                              id="upload-owner"
                              className="input input-sm"
                              value={upload.owner}
                              onChange={(e) => setUpload((u) => ({ ...u, owner: e.target.value }))}
                            >
                              <option value="">{meName} (me)</option>
                              {(users || []).filter((u) => u.id !== me?.id).map((u) => (
                                <option key={u.id} value={u.id}>{u.full_name || u.username}</option>
                              ))}
                            </select>
                          </div>
                        </div>
                        <div>
                          <input
                            ref={fileRef}
                            id="upload-file"
                            type="file"
                            className="sr-only"
                            aria-label="Document file"
                            onChange={(e) => {
                              const file = e.target.files?.[0] || null;
                              setUpload((u) => ({
                                ...u,
                                file,
                                name: u.name.trim() || !file ? u.name : file.name.replace(/\.[^.]*$/, ""),
                              }));
                            }}
                          />
                          <Button
                            size="sm"
                            className="w-full max-w-md justify-start"
                            icon={<FileUpIcon className="h-3.5 w-3.5 shrink-0" strokeWidth={2} />}
                            onClick={() => fileRef.current?.click()}
                            disabled={busy}
                          >
                            <span className={cn("truncate", !upload.file && "text-muted")}>
                              {upload.file ? upload.file.name : "Choose file…"}
                            </span>
                          </Button>
                        </div>
                        <div className="flex gap-2">
                          <Button size="sm" variant="primary" type="submit" disabled={busy || !upload.name.trim() || !upload.file}>
                            {busy ? "Uploading…" : "Upload"}
                          </Button>
                          <Button size="sm" variant="ghost" onClick={() => setShowUpload(false)} disabled={busy}>Cancel</Button>
                        </div>
                      </form>
                    </Collapse>
                  ) : null}
                </AnimatePresence>

                <AnimatePresence initial={false}>
                  {showPerms && canManage ? (
                    <Collapse key="perms" open>
                      <AccessEditor
                        perms={perms}
                        permsErr={permsErr}
                        onRetry={() => loadPerms(folder.id)}
                        roles={roles}
                        users={users}
                        busy={busy}
                        grantBy={grantBy}
                        onGrantBy={changeGrantBy}
                        grant={grant}
                        onGrantChange={setGrant}
                        onGrant={submitGrant}
                        onRevoke={confirmRevokeGrant}
                      />
                    </Collapse>
                  ) : null}
                </AnimatePresence>

                {isTruncated(docs) && !docsLoading && !docsErr ? (
                  <p className="notice notice-warn mx-5 my-3" role="status">
                    Showing the first {docs.length} documents in this folder. Search to find the others.
                  </p>
                ) : null}
                <div className="overflow-x-auto">
                  {/* A table only while there are rows: a loading line or an empty state is not a row of it. */}
                  <div
                    style={{ minWidth: cols.minWidth }}
                    role={listed ? "table" : undefined}
                    aria-label={listed ? `Documents in ${folder.name}` : undefined}
                  >
                    <div
                      role={listed ? "row" : undefined}
                      className="relative grid gap-3 border-b border-line bg-surface-2 px-5 py-2"
                      style={{ gridTemplateColumns: cols.template }}
                    >
                      <Label role={listed ? "columnheader" : undefined}>Document</Label>
                      <Label role={listed ? "columnheader" : undefined}>Status</Label>
                      <Label role={listed ? "columnheader" : undefined}>Review due</Label>
                      <Label role={listed ? "columnheader" : undefined}>Owner</Label>
                      <Label role={listed ? "columnheader" : undefined}>Version</Label>
                      <Label role={listed ? "columnheader" : undefined}>Controls</Label>
                      {/* sr-only: the column is one button wide, narrower than the word. */}
                      {canEdit ? <span className="sr-only" role={listed ? "columnheader" : undefined}>Actions</span> : null}
                    </div>
                    {docsLoading ? (
                      <Loading />
                    ) : docsErr ? (
                      <LoadError what="This folder's documents" reason={docsErr.reason} onRetry={() => loadDocs(folderId)} />
                    ) : docs.length === 0 ? (
                      <Empty
                        title="No documents in this folder"
                        action={canEdit && !showUpload ? (
                          <Button size="sm" variant="primary" onClick={toggleUpload} disabled={busy}>Upload document</Button>
                        ) : null}
                      />
                    ) : (
                      <ul role="rowgroup" className="divide-y divide-line">
                        <AnimatePresence>
                          {docs.map((d, i) => {
                            const days = d.days_until_review;
                            const status = DOC_STATUS[d.status] || { label: d.status, tone: "muted" };
                            const mode = editor?.id === d.id ? editor.mode : null;
                            const chips = d.satisfies || [];
                            return (
                              <motion.li
                                key={d.id}
                                role="presentation"
                                initial={{ opacity: 0, y: 6 }}
                                animate={{ opacity: 1, y: 0 }}
                                exit={{ opacity: 0 }}
                                transition={{ duration: 0.2, ease: EASE, delay: Math.min(i, 12) * 0.02 }}
                              >
                                <div
                                  role="row"
                                  className="grid items-center gap-3 px-5 py-3 transition-colors duration-150 ease-out hover:bg-surface-2"
                                  style={{ gridTemplateColumns: cols.template }}
                                >
                                  <span role="cell" className="min-w-0">
                                    <span className="flex min-w-0 items-center gap-1">
                                      <button
                                        type="button"
                                        onClick={() => setViewing(documentViewerProps(d))}
                                        title="Open in browser"
                                        className="block min-w-0 max-w-full truncate text-left text-[13px] font-medium text-ink transition-colors duration-150 ease-out hover:text-accent"
                                      >
                                        {d.name}
                                      </button>
                                      <IconButton label={`Download ${d.name}`} className="shrink-0" onClick={() => downloadDoc(d)}>
                                        <DownloadIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />
                                      </IconButton>
                                    </span>
                                    <span className="block truncate font-mono text-2xs uppercase tracking-label text-faint">
                                      {d.folder_path}{d.control_id ? ` · ${d.control_id}` : ""}
                                    </span>
                                  </span>
                                  <span role="cell" className="flex flex-col items-start gap-1">
                                    <Badge tone={status.tone} dot>{status.label}</Badge>
                                    {d.quarantined ? <Badge tone="danger" mono title={d.scan_signature}>quarantined</Badge> : null}
                                  </span>
                                  <span role="cell" className="flex flex-col items-start gap-1">
                                    <span className="tabular font-mono text-xs" style={{ color: toneVar(dueTone(days)) }}>
                                      {fmtDate(d.next_review_date)}
                                    </span>
                                    <Badge tone={dueTone(days)} mono>{dueLabel(days)}</Badge>
                                  </span>
                                  <span role="cell" className={cn("truncate text-xs", d.owner_name ? "text-muted" : "text-faint")}>
                                    {d.owner_name || "-"}
                                  </span>
                                  <span role="cell" className="tabular font-mono text-xs text-muted">v{d.version}</span>
                                  <span role="cell" className="flex flex-wrap gap-1">
                                    {chips.length === 0 ? <span className="text-2xs text-faint">-</span> : null}
                                    {chips.slice(0, MAX_CHIPS).map((s) => (
                                      <Badge key={s.link_id} tone="accent" mono title={s.title}>{s.label}</Badge>
                                    ))}
                                    {chips.length > MAX_CHIPS ? <Badge tone="muted" mono>+{chips.length - MAX_CHIPS}</Badge> : null}
                                  </span>
                                  {canEdit ? (
                                    <span role="cell" className="flex items-center justify-end">
                                      <RowActionsTrigger
                                        doc={d}
                                        busy={busy}
                                        open={actionsFor?.doc.id === d.id}
                                        onToggle={toggleActions}
                                      />
                                    </span>
                                  ) : null}
                                </div>
                                <AnimatePresence initial={false}>
                                  {mode === "map" ? (
                                    <Collapse key="map" open>
                                      <div role="row"><div role="cell">
                                        <MapEditor
                                          doc={d}
                                          choices={controlChoices}
                                          busy={busy}
                                          onAdd={(id) => addLink(d, id)}
                                          onRemove={(s) => removeLink(d, s)}
                                        />
                                      </div></div>
                                    </Collapse>
                                  ) : mode === "rename" ? (
                                    <Collapse key="rename" open>
                                      <div role="row"><div role="cell">
                                        <RenameEditor
                                          doc={d}
                                          value={renameValue}
                                          onChange={setRenameValue}
                                          onSubmit={(e) => submitRename(e, d)}
                                          onCancel={() => setEditor(null)}
                                          busy={busy}
                                        />
                                      </div></div>
                                    </Collapse>
                                  ) : null}
                                </AnimatePresence>
                              </motion.li>
                            );
                          })}
                        </AnimatePresence>
                      </ul>
                    )}
                  </div>
                </div>

                {canEdit ? (
                  <form onSubmit={createFolder} className="flex flex-wrap items-center gap-2 border-t border-line bg-surface-2 px-5 py-3">
                    <FolderPlusIcon className="h-4 w-4 shrink-0 text-faint" strokeWidth={1.75} aria-hidden="true" />
                    <label htmlFor="new-subfolder" className="sr-only">New subfolder name</label>
                    <input
                      id="new-subfolder"
                      className="input input-sm max-w-xs"
                      placeholder={`New subfolder in ${folder.name}`}
                      value={newFolder}
                      onChange={(e) => setNewFolder(e.target.value)}
                      disabled={busy}
                    />
                    <Button size="sm" type="submit" disabled={busy || !newFolder.trim()}>Create subfolder</Button>
                  </form>
                ) : null}
              </>
            )}
          </Panel>
        </StackItem>
      </Stack>

      <DocumentViewer open={!!viewing} {...(viewing || {})} onClose={() => setViewing(null)} />

      <AnimatePresence>
        {actionsFor ? (
          <DocActionsMenu
            key={actionsFor.doc.id}
            doc={actionsFor.doc}
            trigger={actionsFor.trigger}
            focusAt={actionsFor.focusAt}
            openRequest={actionsFor.openRequest}
            mapOpen={editor?.id === actionsFor.doc.id && editor.mode === "map"}
            renameOpen={editor?.id === actionsFor.doc.id && editor.mode === "rename"}
            onMap={() => toggleMap(actionsFor.doc)}
            onRename={() => toggleRename(actionsFor.doc)}
            onMarkReviewed={() => confirmMarkReviewed(actionsFor.doc)}
            onNewVersion={() => pickVersion(actionsFor.doc)}
            onClose={closeActions}
          />
        ) : null}
      </AnimatePresence>

      <input
        ref={versionRef}
        type="file"
        className="hidden"
        tabIndex={-1}
        aria-hidden="true"
        aria-label="New version file"
        onChange={onVersionFile}
      />
    </PanelTransition>
  );
}
