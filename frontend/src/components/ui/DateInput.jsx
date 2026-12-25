import { useEffect, useState } from "react";

/** A date field that reports its value when the person leaves it or presses Enter, never on each change. A date typed
 * by hand fires a change for every keystroke that completes a date, so the year 2026 passes through the year 2: saved
 * on change, that year is what reaches the server and the audit trail. */
export function DateInput({ value, onCommit, ...rest }) {
  const [draft, setDraft] = useState(value || "");
  useEffect(() => { setDraft(value || ""); }, [value]);
  return (
    <input
      type="date"
      {...rest}
      value={draft}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={() => { if (draft !== (value || "")) onCommit(draft || null); }}
      onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
    />
  );
}
