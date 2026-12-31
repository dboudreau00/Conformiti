import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import { BellIcon, XIcon } from "lucide-react";
import api from "../api/client.js";
import { cn } from "../utils/cn.js";
import { TONE_FILL } from "../utils/tone.js";
import { Button } from "./ui/Button.jsx";
import { Label, Loading } from "./ui/Panel.jsx";
import { Popover } from "./ui/Popover.jsx";

const SEV_TONE = { critical: "danger", high: "danger", medium: "warning", low: "info", info: "muted" };
const SEV_WORD = { critical: "Critical", high: "High", medium: "Medium", low: "Low", info: "Info" };

export default function NotificationBell() {
  const nav = useNavigate();
  const [items, setItems] = useState([]);
  // The server counts the unread notices on the page it sends, the same page opening the tray marks read.
  const [unread, setUnread] = useState(0);
  const shown = unread > 99 ? "99+" : String(unread);
  const [open, setOpen] = useState(false);
  // The bell itself stays quiet when a poll fails; the open tray says so, instead of passing for an empty list.
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  // Bumped by every load, dismissal and mark-read: an answer to an older request would put back a dismissed row or
  // an unread mark. Dismissals still on their way hold every answer back until the last one has landed.
  const seq = useRef(0);
  const dismissing = useRef(0);

  async function load() {
    const mine = ++seq.current;
    try {
      const { data } = await api.get("/notifications/");
      if (mine !== seq.current || dismissing.current > 0) return;
      setItems(data.results);
      setUnread(data.unread);
      setFailed(false);
    } catch {
      if (mine === seq.current) setFailed(true);
    } finally {
      setLoaded(true);
    }
  }

  function retry() {
    setFailed(false);
    setLoaded(false);
    load();
  }

  useEffect(() => {
    load();
    const t = setInterval(load, 60000);
    return () => clearInterval(t);
  }, []);

  async function onOpenChange(next) {
    setOpen(next);
    if (next && unread > 0) {
      // Names the occurrences on screen: a notice that arrived since the last poll stays unread, and is fetched now.
      const ids = items.map((i) => i.id);
      seq.current += 1;
      setUnread(0);
      setItems((cur) => cur.map((i) => ({ ...i, read: true })));
      try {
        const { data } = await api.post("/notifications/mark-read/", { ids });
        if (data.unread > 0) load();
      } catch { /* ignore */ }
    }
  }

  async function dismiss(e, id) {
    e.stopPropagation();
    seq.current += 1;
    dismissing.current += 1;
    setItems((cur) => cur.filter((i) => i.id !== id));
    // Names the occurrence on screen, so a newer one (a moved due date, another outage) is never dismissed unseen;
    // the server refuses a row that has moved on. Either way the tray reloads once the last dismissal lands: a refused
    // row comes back as it now stands, and the notice that takes a freed place shows at once.
    try { await api.post("/notifications/dismiss/", { id }); } catch { /* reloaded below */ }
    dismissing.current -= 1;
    if (dismissing.current === 0) load();
  }

  function go(item) {
    setOpen(false);
    nav(item.to);
  }

  return (
    <Popover
      open={open}
      onOpenChange={onOpenChange}
      label="Notifications"
      role="group"
      panelClassName="sm:w-[340px]"
      trigger={(p) => (
        <button
          type="button"
          {...p}
          aria-label={`Notifications, ${shown} unread`}
          className={cn(
            "relative flex h-10 w-10 items-center justify-center rounded-full border border-line text-muted",
            "transition-colors duration-150 ease-out hover:border-line-strong hover:bg-surface-2 hover:text-ink",
            open && "border-line-strong bg-surface-2 text-ink"
          )}
        >
          <BellIcon className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
          {unread > 0 ? (
            <span className="tabular absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-danger px-1 font-mono text-[9px] font-medium text-danger-ink shadow-[0_0_12px_-2px_rgb(var(--danger)/var(--fx))]">
              {shown}
            </span>
          ) : null}
        </button>
      )}
    >
      <ul className="max-h-[420px] divide-y divide-line overflow-y-auto">
        {failed ? (
          <li className="flex items-center justify-between gap-3 px-3 py-3">
            <span className="text-xs text-muted" role="alert">Notifications could not be loaded.</span>
            <Button size="sm" variant="secondary" onClick={retry}>Try again</Button>
          </li>
        ) : null}
        {!loaded && !failed ? <li><Loading className="py-8" /></li> : null}
        {loaded && !failed && items.length === 0 ? (
          <li className="px-3 py-8 text-center text-xs text-muted">You're all caught up.</li>
        ) : (
          items.map((i, idx) => (
            <motion.li
              key={i.id}
              initial={{ opacity: 0, x: 6 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ duration: 0.18, ease: [0.23, 1, 0.32, 1], delay: 0.03 * idx }}
              className={cn("flex items-start gap-2.5 px-3 py-2.5", !i.read && "bg-accent/[0.05]")}
            >
              <span className={cn("mt-1.5 h-2 w-2 shrink-0 rounded-full", TONE_FILL[SEV_TONE[i.severity] || "muted"])} aria-hidden="true" />
              <button type="button" onClick={() => go(i)} className="min-w-0 flex-1 text-left">
                <span
                  className={cn("block text-[13px] leading-snug", SEV_TONE[i.severity] === "danger" ? "text-danger" : "text-ink")}
                >
                  {SEV_WORD[i.severity] ? <span className="sr-only">{SEV_WORD[i.severity]}: </span> : null}
                  {i.title}
                </span>
                {/* Whole, not cut to one line: a vendor alert's second sentence says answers are waiting for review. */}
                <Label className="mt-1 block whitespace-normal break-words">{i.detail}</Label>
              </button>
              <button
                type="button"
                onClick={(e) => dismiss(e, i.id)}
                aria-label={`Dismiss: ${i.title}`}
                className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-muted transition-colors duration-150 ease-out hover:bg-surface-2 hover:text-ink"
              >
                <XIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />
              </button>
            </motion.li>
          ))
        )}
      </ul>
    </Popover>
  );
}
