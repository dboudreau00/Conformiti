import { useEffect, useRef } from "react";

// What a date input reports: yyyy-mm-dd, with more year digits past 9999. A browser with no date picker shows a plain
// text box, whose type reads "text" and whose value is whatever was typed.
const ISO_DAY = /^\d{4,}-\d{2}-\d{2}$/;

const PARTIAL = "Enter the whole date, or clear it.";

/** Whether a date input holds part of a date. Its value is then "", exactly as for a field cleared on purpose, so only
 * the browser's validity tells the two apart. */
export function isPartialDate(el) {
  return Boolean(el) && (el.validity.badInput || (el.value !== "" && !ISO_DAY.test(el.value)));
}

function report(el) {
  el.setCustomValidity(PARTIAL);
  el.focus();
  el.reportValidity();
}

/** For a save that does not go through a form (a DateField guards its own form): when a date field under `root` holds
 * part of a date, says so at that field and returns true, and the caller sends nothing. */
export function blockPartialDate(root) {
  const el = root ? [...root.querySelectorAll('input[type="date"]')].find(isPartialDate) : null;
  if (!el) return false;
  report(el);
  return true;
}

/** A date input for forms, with the props of `<input type="date">`. React does not drive what the field shows: a
 * controlled date input has its value rewritten to "" when one part is removed, and Firefox then empties every part as
 * soon as the focus moves, so a half-edited date was sent as a deliberate clear. A value the page sets from outside is
 * still shown.
 *
 * A part-typed date reaches `onChange` as "", as it always has, and never as a saved value: the form it sits in, even
 * a noValidate one, will not submit while it holds part of a date, and says why at the field. */
export function DateField({ value, onChange, onBlur, onKeyDown, ...rest }) {
  const input = useRef(null);
  const first = useRef(value ?? "");
  // What the field last reported: the page echoing it back must not be written over what the person is typing.
  const reported = useRef(value ?? "");

  useEffect(() => {
    const next = value ?? "";
    const el = input.current;
    if (!el || next === reported.current) return;
    reported.current = next;
    el.value = next;
    el.setCustomValidity("");
  }, [value]);

  useEffect(() => {
    const el = input.current;
    const form = el?.form;
    // The browser's own check names the field in the plain words above.
    const named = () => { if (isPartialDate(el)) el.setCustomValidity(PARTIAL); };
    // A noValidate form skips the browser's check. React hears a submit only once it reaches the root, so a listener
    // on the form itself can stop it first.
    const guard = (e) => {
      if (!isPartialDate(el)) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      report(el);
    };
    el?.addEventListener("invalid", named);
    form?.addEventListener("submit", guard);
    return () => {
      el?.removeEventListener("invalid", named);
      form?.removeEventListener("submit", guard);
    };
  }, []);

  return (
    <input
      type="date"
      {...rest}
      ref={input}
      defaultValue={first.current}
      onChange={(e) => {
        e.currentTarget.setCustomValidity("");
        reported.current = e.currentTarget.value;
        onChange?.(e);
      }}
      onBlur={(e) => {
        e.currentTarget.setCustomValidity("");
        onBlur?.(e);
      }}
      // Emptying a refused field fires no change (its value stays ""), so the message would still refuse the next Enter.
      onKeyDown={(e) => {
        if (!isPartialDate(e.currentTarget)) e.currentTarget.setCustomValidity("");
        onKeyDown?.(e);
      }}
    />
  );
}
