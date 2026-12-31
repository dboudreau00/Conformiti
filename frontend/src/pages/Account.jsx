import { useEffect, useId, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  BellIcon,
  CheckIcon,
  ContrastIcon,
  DownloadIcon,
  ExternalLinkIcon,
  FingerprintIcon,
  InfoIcon,
  KeyRoundIcon,
  MinusIcon,
  RefreshCwIcon,
  ShieldIcon,
  UserIcon,
} from "lucide-react";
import api, { chooseWorkspace, fetchAll, passwordMinLength } from "../api/client.js";
import { createPasskey, passkeyErrorText, passkeysSupported } from "../api/webauthn.js";
import { ACCENT_PACKS, THEME_PACKS, accentHex, useTheme } from "../theme.js";
import { useShell } from "../shell.js";
import { cn } from "../utils/cn.js";
import { errorText } from "../utils/a11y.js";
import { fmtDate } from "../utils/format.js";
import { editionTitle } from "../components/layout/NavParts.jsx";
import { EASE, PanelTransition, Stack, StackItem } from "../components/layout/PanelTransition.jsx";
import { Badge } from "../components/ui/Badge.jsx";
import { Button } from "../components/ui/Button.jsx";
import { ConfirmDialog, TextDialog, useConfirm } from "../components/ui/Dialog.jsx";
import { Notice } from "../components/ui/Notice.jsx";
import { Divider, Empty, Label, Loading, Panel, PanelHeader } from "../components/ui/Panel.jsx";
import { ShowMore } from "../components/ui/ShowMore.jsx";

const SECTIONS = [
  { id: "profile", label: "Profile", icon: UserIcon },
  { id: "appearance", label: "Appearance", icon: ContrastIcon },
  { id: "security", label: "Security", icon: KeyRoundIcon },
  { id: "notifications", label: "Notifications", icon: BellIcon },
  { id: "access", label: "Role & access", icon: ShieldIcon },
  { id: "about", label: "About", icon: InfoIcon },
];

const CAP_LABELS = {
  manage_users: "Manage users & roles",
  manage_frameworks: "Manage frameworks & controls",
  manage_documents: "Manage document library",
  manage_folders: "Manage folders & permissions",
  view_all: "View all folders (bypass restrictions)",
  auditor: "Auditor (read-only)",
};

const roleLabel = (me) => me?.role_detail?.name || (me?.is_superuser ? "Superuser" : "No role");

const DOCS_URL = "https://github.com/dboudreau00/Conformiti";
const CREDIT_URL = "https://dboudreau00.github.io";
const SITE_URL = "https://conformiti.app";
const PRICING_URL = "https://conformiti.app/pricing";
const isHex = (v) => /^#[0-9a-f]{6}$/i.test(v || "");

function SectionTitle({ title, badge }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <h2 className="text-[17px] font-semibold tracking-[-0.015em] text-ink">{title}</h2>
      {badge}
    </div>
  );
}

function SubTitle({ title }) {
  return <h3 className="text-[14px] font-semibold tracking-[-0.01em] text-ink">{title}</h3>;
}

function Field({ id, label, hint, error = false, className, children }) {
  return (
    <div className={className}>
      <label htmlFor={id} className="field-label">
        {label}
      </label>
      {children}
      {hint ? <p className={cn("mt-1.5 text-xs", error ? "text-danger" : "text-muted")}>{hint}</p> : null}
    </div>
  );
}

/** Asks for the account password, or a code from a factor still held, then runs `request.run(proof)`. A refusal
 * keeps the dialog open with its message so the person can type again. */
function ProofDialog({ request, onClose }) {
  const fieldId = useId();
  const [proof, setProof] = useState("");
  useEffect(() => {
    if (request) setProof("");
  }, [request]);
  return (
    <ConfirmDialog
      open={!!request}
      title={request?.title || ""}
      description={request?.description}
      confirmLabel={request?.confirmLabel}
      tone={request?.tone}
      onClose={onClose}
      onConfirm={async () => {
        if (!proof.trim()) throw new Error("Enter your password, or a code from a factor you still have.");
        await request.run(proof);
      }}
    >
      <Field id={fieldId} label="Your password">
        <input
          id={fieldId}
          type="password"
          autoComplete="current-password"
          className="input"
          value={proof}
          onChange={(e) => setProof(e.target.value)}
        />
      </Field>
    </ConfirmDialog>
  );
}

// Email is left out on purpose: an identity provider matches on it, so only an administrator changes it.
const pickProfile = (u) => ({
  first_name: u?.first_name || "",
  last_name: u?.last_name || "",
  job_title: u?.job_title || "",
});

function ProfileSection({ me, onUpdate }) {
  const [form, setForm] = useState(() => pickProfile(me));
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState(null);

  // `me` can arrive after mount (a direct landing on /settings): resync the fields when it does.
  useEffect(() => {
    setForm(pickProfile(me));
  }, [me?.id]);

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function save(e) {
    e.preventDefault();
    setSaving(true);
    setMsg(null);
    try {
      const { data } = await api.patch("/users/me/", form);
      onUpdate?.(data);
      setMsg({ ok: true, text: "Profile saved." });
    } catch (err) {
      setMsg({ ok: false, text: errorText(err, "Couldn't save. Check the fields and try again.") });
    } finally {
      setSaving(false);
    }
  }

  if (!me) {
    return (
      <Panel>
        <Loading />
      </Panel>
    );
  }

  return (
    <Panel className="p-5">
      <SectionTitle title="Profile" />
      <form onSubmit={save} noValidate className="mt-5 grid max-w-[640px] grid-cols-1 gap-4 sm:grid-cols-2">
        <Field id="acct-first" label="First name">
          <input id="acct-first" className="input" autoComplete="given-name" value={form.first_name} onChange={set("first_name")} />
        </Field>
        <Field id="acct-last" label="Last name">
          <input id="acct-last" className="input" autoComplete="family-name" value={form.last_name} onChange={set("last_name")} />
        </Field>
        <Field id="acct-email" label="Email" className="sm:col-span-2" hint="Ask an administrator to change it.">
          <input id="acct-email" type="email" className="input" value={me.email || ""} disabled />
        </Field>
        <Field id="acct-title" label="Job title" className="sm:col-span-2">
          <input
            id="acct-title"
            className="input"
            autoComplete="organization-title"
            placeholder="e.g. Security Analyst"
            value={form.job_title}
            onChange={set("job_title")}
          />
        </Field>
        <Field id="acct-username" label="Username" className="sm:col-span-2" hint="Ask an administrator to change it.">
          <input id="acct-username" className="input font-mono" value={me.username || ""} disabled />
        </Field>
        <div className="flex flex-col items-start gap-3 sm:col-span-2">
          {msg ? <Notice kind={msg.ok ? "ok" : "err"} onDismiss={() => setMsg(null)} className="w-full">{msg.text}</Notice> : null}
          <Button type="submit" variant="primary" disabled={saving}>
            {saving ? "Saving…" : "Save changes"}
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function AppearanceSection() {
  const { theme, accent, setTheme, setAccent } = useTheme();
  const custom = isHex(accent);
  const [hex, setHex] = useState(() => accentHex(accent));

  useEffect(() => {
    setHex(accentHex(accent));
  }, [accent]);

  const canApply = isHex(hex) && hex.toLowerCase() !== (custom ? accent : "");

  return (
    <Panel className="p-5">
      <SectionTitle title="Appearance" />

      <Label as="p" className="mb-2.5 mt-5">Theme pack</Label>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2" role="group" aria-label="Theme pack">
        {THEME_PACKS.map((pack) => {
          const on = pack.id === theme;
          return (
            <button
              key={pack.id}
              type="button"
              onClick={() => setTheme(pack.id)}
              aria-pressed={on}
              className={cn(
                "relative flex items-center gap-3 rounded-xl border p-3 text-left",
                "transition-[border-color,background-color] duration-150 ease-out",
                on ? "border-accent bg-accent/[0.06]" : "border-line hover:border-line-strong"
              )}
            >
              <span className="flex h-11 w-11 shrink-0 overflow-hidden rounded-lg ring-1 ring-line-strong" aria-hidden="true">
                <span className="h-full w-1/2" style={{ background: pack.swatch[0] }} />
                <span className="h-full w-1/2" style={{ background: pack.swatch[1] }} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-2">
                  <span className="text-[13px] font-semibold text-ink">{pack.name}</span>
                  <Badge tone="muted" mono>
                    {pack.mode}
                  </Badge>
                </span>
              </span>
              {on ? (
                <motion.span
                  layoutId="theme-check"
                  className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-accent"
                  transition={{ type: "spring", stiffness: 520, damping: 36 }}
                  aria-hidden="true"
                >
                  <CheckIcon className="h-3 w-3 text-accent-ink" strokeWidth={3} />
                </motion.span>
              ) : null}
            </button>
          );
        })}
      </div>

      <Label as="p" className="mb-2.5 mt-6">Accent pack</Label>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Accent pack">
        {ACCENT_PACKS.map((a) => {
          const on = a.id === accent;
          return (
            <button
              key={a.id}
              type="button"
              onClick={() => setAccent(a.id)}
              aria-pressed={on}
              className={cn(
                "flex items-center gap-2 rounded-lg border px-3 py-2 text-[13px] font-medium",
                "transition-[border-color,background-color] duration-150 ease-out",
                on ? "border-accent bg-accent/[0.06] text-ink" : "border-line text-muted hover:border-line-strong"
              )}
            >
              <span className="h-4 w-4 rounded-full ring-1 ring-line-strong" style={{ background: a.hex }} aria-hidden="true" />
              {a.name}
            </button>
          );
        })}
      </div>

      <div
        className={cn(
          "mt-3 flex flex-wrap items-center gap-2 rounded-lg border px-3 py-2",
          custom ? "border-accent bg-accent/[0.06]" : "border-line"
        )}
      >
        <label htmlFor="acct-accent-custom" className="flex items-center gap-2 text-[13px] font-medium text-ink">
          <input
            id="acct-accent-custom"
            type="color"
            value={hex}
            onChange={(e) => setHex(e.target.value)}
            className="h-7 w-9 cursor-pointer rounded-md border border-line bg-surface p-0.5"
          />
          Custom
          {custom ? (
            <Badge tone="accent" mono>
              active
            </Badge>
          ) : null}
        </label>
        <span className="font-mono text-2xs uppercase tracking-label text-faint">{hex}</span>
        <div className="ml-auto flex items-center gap-2">
          <Button size="sm" onClick={() => setAccent(hex.toLowerCase())} disabled={!canApply}>
            Use custom colour
          </Button>
          {custom ? (
            <Button size="sm" variant="ghost" onClick={() => setAccent("")}>
              Reset accent
            </Button>
          ) : null}
        </div>
      </div>

      <div className="mt-6 rounded-xl border border-line bg-surface-2 p-4">
        <Label as="p" className="mb-2">Live preview</Label>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="primary" size="sm">
            Primary action
          </Button>
          <Button size="sm">Secondary</Button>
          <Badge tone="success" dot>
            Implemented
          </Badge>
          <Badge tone="warning" dot>
            In progress
          </Badge>
          <Badge tone="danger" dot>
            3d overdue
          </Badge>
          <span className="font-mono text-2xs uppercase tracking-label text-faint">SOC 2 / CC6.1</span>
        </div>
      </div>
    </Panel>
  );
}

function PasswordBlock() {
  const [form, setForm] = useState({ current_password: "", new_password: "", confirm: "" });
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState(null);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const mismatch = form.confirm.length > 0 && form.new_password !== form.confirm;

  const minLength = passwordMinLength();

  async function submit(e) {
    e.preventDefault();
    setMsg(null);
    if (form.new_password !== form.confirm) {
      setMsg({ ok: false, text: "New password and confirmation don't match." });
      return;
    }
    setSaving(true);
    try {
      await api.post("/users/change_password/", {
        current_password: form.current_password,
        new_password: form.new_password,
      });
      setForm({ current_password: "", new_password: "", confirm: "" });
      setMsg({ ok: true, text: "Password updated." });
    } catch (err) {
      const detail = err?.response?.data;
      const text = detail?.new_password?.[0] || detail?.current_password?.[0] || errorText(err, "Couldn't update password.");
      setMsg({ ok: false, text });
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <SubTitle title="Password" />
      <form onSubmit={submit} noValidate className="mt-4 grid max-w-[640px] grid-cols-1 gap-4 sm:grid-cols-2">
        <Field id="pw-current" label="Current password" className="sm:col-span-2">
          <input
            id="pw-current"
            type="password"
            autoComplete="current-password"
            className="input sm:max-w-[312px]"
            value={form.current_password}
            onChange={set("current_password")}
          />
        </Field>
        <Field id="pw-new" label="New password" hint={`At least ${minLength} characters.`}>
          <input
            id="pw-new"
            type="password"
            autoComplete="new-password"
            minLength={minLength}
            className="input"
            value={form.new_password}
            onChange={set("new_password")}
          />
        </Field>
        <Field
          id="pw-confirm"
          label="Confirm new password"
          hint={mismatch ? "Doesn't match the new password." : undefined}
          error={mismatch}
        >
          <input
            id="pw-confirm"
            type="password"
            autoComplete="new-password"
            aria-invalid={mismatch || undefined}
            className={cn("input", mismatch && "border-danger focus:border-danger")}
            value={form.confirm}
            onChange={set("confirm")}
          />
        </Field>
        <div className="flex flex-col items-start gap-3 sm:col-span-2">
          {msg ? <Notice kind={msg.ok ? "ok" : "err"} onDismiss={() => setMsg(null)} className="w-full">{msg.text}</Notice> : null}
          <Button type="submit" variant="primary" disabled={saving || !form.current_password || !form.new_password || !form.confirm}>
            {saving ? "Updating…" : "Update password"}
          </Button>
        </div>
      </form>
    </>
  );
}

function BackupCodes({ codes }) {
  function download() {
    const text = "Conformiti, backup codes\n" + "Each code works once. Keep them somewhere safe.\n\n" + codes.join("\n") + "\n";
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "conformiti-backup-codes.txt";
    document.body.appendChild(a);
    a.click();
    a.remove();
    // Revoking in the same tick can cancel the download in Firefox.
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  }
  return (
    <div className="mt-4 max-w-[640px] rounded-xl border border-success/25 bg-success/10 p-4" role="status">
      <p className="text-[13px] font-semibold text-success">Save your backup codes</p>
      <p className="mt-1 text-xs leading-snug text-muted">Each code works once. They won't be shown again.</p>
      <ul className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1.5 font-mono text-[13px] tracking-wide text-ink sm:grid-cols-3">
        {codes.map((c) => (
          <li key={c} className="tabular select-all">
            {c}
          </li>
        ))}
      </ul>
      <Button
        size="sm"
        className="mt-3"
        onClick={download}
        icon={<DownloadIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />}
      >
        Download .txt
      </Button>
    </div>
  );
}

function MfaBlock() {
  const [status, setStatus] = useState(null);
  const [statusErr, setStatusErr] = useState(null);
  const [setup, setSetup] = useState(null);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [codes, setCodes] = useState(null);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);

  function loadStatus() {
    setStatusErr(null);
    api
      .get("/auth/mfa/status/")
      .then((r) => setStatus(r.data))
      .catch((e) => {
        setStatus(null);
        setStatusErr(errorText(e, "Couldn't load two-factor status."));
      });
  }
  useEffect(() => {
    loadStatus();
  }, []);

  async function begin() {
    setMsg(null);
    setCodes(null);
    setBusy(true);
    try {
      const { data } = await api.post("/auth/mfa/setup/", { password, otp: password });
      setSetup(data);
    } catch (e) {
      setMsg({ ok: false, text: errorText(e, "Couldn't start setup.") });
    } finally {
      setBusy(false);
    }
  }

  async function confirm(e) {
    e.preventDefault();
    setMsg(null);
    setBusy(true);
    try {
      const { data } = await api.post("/auth/mfa/verify/", { code: code.trim(), password, otp: password });
      setCodes(data.backup_codes || null);
      setSetup(null);
      setCode("");
      loadStatus();
      setMsg({ ok: true, text: data.backup_codes
        ? "Two-factor authentication is on."
        : `Two-factor authentication is on. Your existing ${data.backup_codes_remaining === 1 ? "backup code still works" : `${data.backup_codes_remaining} backup codes still work`}.` });
    } catch (err) {
      setMsg({ ok: false, text: errorText(err, "That code isn't valid.") });
    } finally {
      setBusy(false);
    }
  }

  // Both take their proof from the dialog that asks first; a refusal is thrown so the dialog stays open with it.
  async function disable(proof) {
    setMsg(null);
    await api.post("/auth/mfa/disable/", { password: proof, otp: proof }).catch((e) => {
      throw new Error(errorText(e, "Couldn't turn off two-factor."));
    });
    setPassword("");
    setCodes(null);
    loadStatus();
    setMsg({ ok: true, text: "Two-factor authentication is off." });
  }

  async function regen(proof) {
    setMsg(null);
    const { data } = await api.post("/auth/mfa/backup-codes/", { password: proof, otp: proof }).catch((e) => {
      throw new Error(errorText(e, "Couldn't regenerate codes."));
    });
    setCodes(data.backup_codes);
    setPassword("");
    loadStatus();
    setMsg({ ok: true, text: "New backup codes issued. The old ones no longer work." });
  }

  const [proofAsk, setProofAsk] = useState(null);
  const askRegen = () =>
    setProofAsk({
      title: "Regenerate backup codes?",
      description: "Your current backup codes stop working.",
      confirmLabel: "Regenerate",
      tone: "primary",
      run: regen,
    });
  const askTurnOff = () =>
    setProofAsk({
      title: "Turn off two-factor?",
      description: status?.passkeys
        ? "Sign-in stops asking for your authenticator app. Your passkeys and backup codes still work."
        : "Sign-in will ask for your password alone, and your backup codes are deleted.",
      confirmLabel: "Turn off",
      run: disable,
    });

  function cancelSetup() {
    setSetup(null);
    setCode("");
    setMsg(null);
  }

  const secretGrouped = setup?.secret ? setup.secret.replace(/(.{4})/g, "$1 ").trim() : "";
  const remaining = status?.backup_codes_remaining ?? 0;
  const codesLeft = `${remaining} backup ${remaining === 1 ? "code" : "codes"} left`;

  return (
    <>
      <SubTitle title="Two-factor authentication" />

      {statusErr ? (
        <div className="mt-4 flex max-w-[640px] flex-wrap items-center gap-3">
          <div className="notice notice-err flex-1" role="alert">
            {statusErr}
          </div>
          <Button size="sm" onClick={loadStatus}>
            Try again
          </Button>
        </div>
      ) : !status ? (
        <Loading className="py-6 text-left" />
      ) : (
        <ul className="mt-4 max-w-[640px] divide-y divide-line rounded-xl border border-line">
          <li className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
            <span className="min-w-0 flex-1">
              <span className="block text-[13px] font-medium text-ink">Authenticator app</span>
              <span className="block text-xs text-muted">
                {status.enabled ? "Enrolled" : setup || status.pending ? "Enrolment started, not yet verified" : "Not enrolled"}
              </span>
            </span>
            <Badge tone={status.enabled ? "success" : "muted"} dot>
              {status.enabled ? `On · ${codesLeft}` : status.second_factor ? `Off · ${codesLeft} (passkey)` : "Off"}
            </Badge>
            {!status.enabled && !setup ? (
              <Button size="sm" variant="primary" onClick={begin} disabled={busy}>
                {busy ? "Starting…" : "Turn on"}
              </Button>
            ) : null}
          </li>
        </ul>
      )}

      {msg ? (
        <Notice kind={msg.ok ? "ok" : "err"} onDismiss={() => setMsg(null)} className="mt-4 max-w-[640px]">{msg.text}</Notice>
      ) : null}
      {codes ? <BackupCodes codes={codes} /> : null}

      {/* Same proof as removing a factor: a hijacked session must not be able to enrol its own authenticator. */}
      {status && !status.enabled && !setup ? (
        <div className="mt-4 max-w-[640px]">
          <Field id="mfa-enable-password" label="Confirm your password to add an authenticator">
            <input
              id="mfa-enable-password"
              type="password"
              autoComplete="current-password"
              className="input sm:max-w-[312px]"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
        </div>
      ) : null}

      {setup ? (
        <form onSubmit={confirm} noValidate className="mt-4 max-w-[640px] rounded-xl border border-line bg-surface-2 p-4">
          <div className="grid grid-cols-1 gap-4">
            <div>
              <Label as="p" className="mb-1.5">Setup key</Label>
              <p className="select-all rounded-lg border border-line bg-surface px-3 py-2 font-mono text-[13px] tracking-[0.14em] text-ink">
                {secretGrouped}
              </p>
            </div>
            <Field id="mfa-uri" label="Setup link">
              <input
                id="mfa-uri"
                className="input font-mono text-xs"
                readOnly
                value={setup.otpauth_uri}
                onFocus={(e) => e.target.select()}
              />
            </Field>
            <Field id="mfa-code" label="6-digit code">
              <input
                id="mfa-code"
                className="input font-mono sm:max-w-[200px]"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                inputMode="numeric"
                autoComplete="one-time-code"
                placeholder="123456"
                maxLength={8}
                autoFocus
              />
            </Field>
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <Button type="submit" variant="primary" disabled={busy || code.trim().length < 6}>
              {busy ? "Verifying…" : "Verify & turn on"}
            </Button>
            <Button variant="ghost" onClick={cancelSetup} disabled={busy}>
              Cancel
            </Button>
          </div>
        </form>
      ) : null}

      {status?.second_factor && !codes ? (
        <div className="mt-4 flex max-w-[640px] flex-wrap items-center gap-2">
          <Button
            onClick={askRegen}
            disabled={busy}
            icon={<RefreshCwIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />}
          >
            Regenerate backup codes
          </Button>
          {status.enabled ? (
            <Button variant="danger" onClick={askTurnOff} disabled={busy}>
              Turn off
            </Button>
          ) : null}
        </div>
      ) : null}
      <ProofDialog request={proofAsk} onClose={() => setProofAsk(null)} />
    </>
  );
}

/** Adding or removing a key takes proof of the account (the password, or a code from a factor still held), so a
 * hijacked session can neither strip a factor nor plant its own key. */
function PasskeysBlock() {
  const [state, setState] = useState(null);
  const [loadErr, setLoadErr] = useState(null);
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const [codes, setCodes] = useState(null);
  const supported = passkeysSupported();

  function load() {
    setLoadErr(null);
    api.get("/auth/webauthn/")
      .then((r) => setState(r.data))
      .catch((e) => { setState(null); setLoadErr(errorText(e, "Couldn't load passkeys.")); });
  }
  useEffect(() => { load(); }, []);

  async function add(e) {
    e.preventDefault();
    setMsg(null);
    setBusy(true);
    try {
      // The proof goes with the options request, before the ceremony, so nobody touches their authenticator only to be refused.
      const { data } = await api.post("/auth/webauthn/register/options/", { password, otp: password });
      const credential = await createPasskey(data.options);
      const done = await api.post("/auth/webauthn/register/", { state: data.state, name: name.trim(), credential });
      setName("");
      setPassword("");
      setCodes(done.data?.backup_codes || null);
      load();
      setMsg({ ok: true, text: done.data?.backup_codes
        ? "Passkey added. Save the backup codes below."
        : "Passkey added." });
    } catch (err) {
      setMsg({ ok: false, text: passkeyErrorText(err) });
    } finally {
      setBusy(false);
    }
  }

  // The proof comes from the dialog that asks first; a refusal is thrown so the dialog stays open with it.
  async function remove(row, proof) {
    setMsg(null);
    await api.delete(`/auth/webauthn/${row.id}/`, { data: { password: proof, otp: proof } }).catch((err) => {
      throw new Error(errorText(err, "Couldn't remove the passkey."));
    });
    load();
    setMsg({ ok: true, text: `Removed ${row.name}.` });
  }
  const [proofAsk, setProofAsk] = useState(null);
  const askRemove = (row) =>
    setProofAsk({
      title: `Remove “${row.name}”?`,
      description: "It can no longer be used to sign in.",
      confirmLabel: "Remove passkey",
      run: (proof) => remove(row, proof),
    });

  const [renaming, setRenaming] = useState(null);
  const rename = (row) => setRenaming(row);
  async function submitRename(next) {
    if (!renaming || next === renaming.name) return;
    try {
      await api.patch(`/auth/webauthn/${renaming.id}/`, { name: next });
      load();
    } catch (err) {
      setMsg({ ok: false, text: errorText(err, "Couldn't rename the passkey.") });
      throw new Error(errorText(err, "Couldn't rename the passkey."));
    }
  }

  const rows = state?.results || [];
  const suspect = rows.filter((r) => !r.usable).length;

  return (
    <>
      <SubTitle title="Passkeys and security keys" />
      {loadErr ? (
        <div className="mt-4 flex max-w-[640px] flex-wrap items-center gap-3">
          <div className="notice notice-err flex-1" role="alert">{loadErr}</div>
          <Button size="sm" onClick={load}>Try again</Button>
        </div>
      ) : !state ? (
        <Loading className="py-6 text-left" />
      ) : (
        <>
          {suspect ? (
            <div className="notice notice-err mt-4 max-w-[640px]" role="alert">
              {suspect === 1 ? "One passkey was" : `${suspect} passkeys were`} turned off because {suspect === 1 ? "it" : "they"} may have been copied. Remove {suspect === 1 ? "it" : "them"} and add a new one.
            </div>
          ) : null}
          <ul className="mt-4 max-w-[640px] divide-y divide-line rounded-xl border border-line" aria-label="Enrolled passkeys">
            {rows.length === 0 ? (
              <li className="px-4 py-3 text-xs text-muted">No passkeys enrolled.</li>
            ) : rows.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
                <FingerprintIcon
                  className={cn("h-4 w-4 shrink-0", r.usable ? "text-muted" : "text-danger")}
                  strokeWidth={1.75}
                  aria-hidden="true"
                />
                <span className="min-w-0 flex-1">
                  <span className="block text-[13px] font-medium text-ink">{r.name}</span>
                  <span className="block text-xs text-muted">
                    {r.algorithm}{r.backup_eligible ? " · synced passkey" : " · device-bound"}
                    {" · added "}{fmtDate(r.created_at)}
                    {r.last_used_at ? ` · last used ${fmtDate(r.last_used_at)}` : " · never used"}
                  </span>
                </span>
                <Badge tone={r.usable ? "success" : "danger"} dot>{r.usable ? "On" : "Off"}</Badge>
                {r.usable ? <Button size="sm" variant="ghost" onClick={() => rename(r)} disabled={busy}>Rename</Button> : null}
                <Button size="sm" variant="danger" onClick={() => askRemove(r)} disabled={busy} aria-label={`Remove ${r.name}`}>
                  Remove
                </Button>
              </li>
            ))}
          </ul>
        </>
      )}
      {msg ? (
        <Notice kind={msg.ok ? "ok" : "err"} onDismiss={() => setMsg(null)} className="mt-4 max-w-[640px]">{msg.text}</Notice>
      ) : null}
      {codes ? <BackupCodes codes={codes} /> : null}
      {state && supported && rows.length < (state.max || 10) ? (
        <form onSubmit={add} noValidate className="mt-4 flex max-w-[640px] flex-wrap items-end gap-2">
          <Field id="passkey-name" label="Name for the new key" className="min-w-[220px] flex-1">
            <input id="passkey-name" className="input" value={name} placeholder="Work laptop" maxLength={80}
                   onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field id="passkey-password" label="Confirm your password to add a key" className="min-w-[220px] flex-1">
            <input id="passkey-password" type="password" autoComplete="current-password" className="input"
                   value={password} onChange={(e) => setPassword(e.target.value)} />
          </Field>
          <Button type="submit" variant="primary" disabled={busy}
                  icon={<FingerprintIcon className="h-3.5 w-3.5" strokeWidth={2} aria-hidden="true" />}>
            {busy ? "Waiting for your device…" : "Add passkey"}
          </Button>
        </form>
      ) : state && !supported ? (
        <p className="mt-3 max-w-[640px] text-xs text-muted">This browser can't add passkeys.</p>
      ) : null}
      <ProofDialog request={proofAsk} onClose={() => setProofAsk(null)} />
      <TextDialog
        open={!!renaming}
        onClose={() => setRenaming(null)}
        title="Rename passkey"
        label="Name"
        initial={renaming?.name || ""}
        maxLength={80}
        submitLabel="Rename"
        onSubmit={submitRename}
      />
    </>
  );
}

function SecuritySection() {
  return (
    <Panel className="p-5">
      <SectionTitle title="Security" />
      <div className="mt-5">
        <PasswordBlock />
      </div>
      <Divider className="my-6" />
      <MfaBlock />
      <Divider className="my-6" />
      <PasskeysBlock />
    </Panel>
  );
}

const CHANNEL_NAME = { slack: "Slack", teams: "Teams" };
const channelName = (c) => CHANNEL_NAME[c] || c;

/** The newest delivery per channel decides: a channel whose last message failed is worth a line, a log of them is not. */
function failingChannels(deliveries) {
  const seen = new Set();
  const failing = [];
  for (const d of deliveries || []) {
    if (seen.has(d.channel)) continue;
    seen.add(d.channel);
    if (!d.ok) failing.push(channelName(d.channel));
  }
  return failing;
}

function ChannelsBlock({ me, onUpdate }) {
  const [info, setInfo] = useState(null);
  const [digest, setDigest] = useState(me?.digest || "off");
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const admin = !!(me?.is_superuser || me?.capabilities?.manage_users);

  // A failed read is not "nothing configured": that would send an administrator to set up a channel that already works.
  const [loadErr, setLoadErr] = useState(null);
  const load = () => {
    setLoadErr(null);
    return api.get("/notifications/channels/")
      .then((r) => { setInfo(r.data); setDigest(r.data.digest); })
      .catch((e) => setLoadErr(errorText(e, "Couldn't load the notification channels.")));
  };
  useEffect(() => { load(); }, []);

  async function saveDigest(value) {
    const before = digest;
    setDigest(value);
    setMsg(null);
    setBusy(true);
    try {
      const { data } = await api.patch("/users/me/", { digest: value });
      onUpdate?.(data);
      setMsg({ ok: true, text: value === "off" ? "Digest emails are off." : `You'll get a ${value} digest of your tray by email.` });
    } catch (e) {
      setDigest(before);
      setMsg({ ok: false, text: errorText(e, "Couldn't save the preference.") });
    } finally {
      setBusy(false);
    }
  }

  async function sendTest() {
    setMsg(null);
    setBusy(true);
    try {
      const { data } = await api.post("/notifications/channels/", {});
      const failed = (data.results || []).filter((r) => !r.ok);
      setMsg(failed.length
        ? { ok: false, text: `${failed.map((r) => channelName(r.channel)).join(" and ")} did not accept the message. Check the webhook ${failed.length === 1 ? "address" : "addresses"}.` }
        : { ok: true, text: `Test message delivered to ${data.attempted.map(channelName).join(" and ")}.` });
      load();
    } catch (e) {
      setMsg({ ok: false, text: errorText(e, "Couldn't send the test message.") });
    } finally {
      setBusy(false);
    }
  }

  const failing = failingChannels(info?.deliveries);
  const choices = info?.digest_choices || [
    { id: "off", label: "Off" },
    { id: "daily", label: "Daily" },
    { id: "weekly", label: "Weekly (Monday)" },
  ];
  return (
    <>
      <div className="grid grid-cols-1 gap-1 px-5 py-3 sm:grid-cols-[200px_1fr] sm:gap-4">
        <label htmlFor="digest-cadence" className="text-[13px] font-medium text-ink">Digest of your tray</label>
        <span className="text-[13px] leading-snug text-muted">
          <select id="digest-cadence" className="input sm:max-w-[240px]" value={digest} disabled={busy}
                  onChange={(e) => saveDigest(e.target.value)}>
            {choices.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </select>
        </span>
      </div>
      <div className="grid grid-cols-1 gap-1 border-t border-line px-5 py-3 sm:grid-cols-[200px_1fr] sm:gap-4">
        <span className="text-[13px] font-medium text-ink">Chat channels</span>
        <div className="text-[13px] leading-snug text-muted">
          {loadErr ? (
            <span role="alert">
              {loadErr}{" "}
              <button type="button" className="link" onClick={load}>Try again</button>
            </span>
          ) : !info ? (
            <Loading className="px-0 py-1 text-left" />
          ) : (
            <>
              <span className="flex flex-wrap items-center gap-1.5">
                <Badge tone={info.slack ? "success" : "muted"} dot>Slack {info.slack ? "configured" : "not configured"}</Badge>
                <Badge tone={info.teams ? "success" : "muted"} dot>Teams {info.teams ? "configured" : "not configured"}</Badge>
                {admin && (info.slack || info.teams) ? (
                  <Button size="sm" onClick={sendTest} disabled={busy}>{busy ? "Sending…" : "Send a test message"}</Button>
                ) : null}
              </span>
              {admin && failing.length ? (
                <span className="mt-2 block text-xs text-warning" role="status">
                  The last message to {failing.join(" and ")} did not go through.
                </span>
              ) : null}
            </>
          )}
        </div>
      </div>
      {msg ? (
        <div className="px-5 pb-3">
          <Notice kind={msg.ok ? "ok" : "err"} onDismiss={() => setMsg(null)}>{msg.text}</Notice>
        </div>
      ) : null}
    </>
  );
}

function NotificationsSection({ me, onUpdate }) {
  if (!me) {
    return (
      <Panel>
        <Loading />
      </Panel>
    );
  }
  const rows = [
    {
      k: "Reminder address",
      v: me.email ? (
        <span className="font-mono text-xs text-ink">{me.email}</span>
      ) : (
        <span>No email on file. Ask an administrator to add one.</span>
      ),
    },
  ];
  return (
    <Panel className="overflow-hidden">
      <PanelHeader title="Notifications" />
      <ul className="divide-y divide-line">
        {rows.map((r, i) => (
          <motion.li
            key={r.k}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.2, ease: EASE, delay: i * 0.03 }}
            className="grid grid-cols-1 gap-1 px-5 py-3 sm:grid-cols-[200px_1fr] sm:gap-4"
          >
            <span className="text-[13px] font-medium text-ink">{r.k}</span>
            <span className="text-[13px] leading-snug text-muted">{r.v}</span>
          </motion.li>
        ))}
      </ul>
      <div className="border-t border-line">
        <ChannelsBlock me={me} onUpdate={onUpdate} />
      </div>
    </Panel>
  );
}

function AccessSection({ me }) {
  if (!me) {
    return (
      <Panel>
        <Loading />
      </Panel>
    );
  }
  const caps = me.capabilities || {};
  const role = me.role_detail;
  const superuser = !!me.is_superuser;
  return (
    <Panel className="p-5">
      <SectionTitle title="Role & access" />
      <dl className="mt-5 grid max-w-[720px] grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-xl border border-line bg-surface-2 p-4">
          <dt>
            <Label>Role</Label>
          </dt>
          <dd className="mt-1.5">
            <span className="flex flex-wrap items-center gap-1.5">
              <Badge tone={role || superuser ? "accent" : "muted"}>{roleLabel(me)}</Badge>
              {superuser && role ? (
                <Badge tone="warning" mono>
                  superuser
                </Badge>
              ) : null}
            </span>
            {role?.description ? <p className="mt-2 text-[13px] leading-snug text-muted">{role.description}</p> : null}
          </dd>
        </div>
        <div className="rounded-xl border border-line bg-surface-2 p-4">
          <dt>
            <Label>Signs in as</Label>
          </dt>
          <dd className="mt-1.5 font-mono text-[13px] text-ink">{me.username}</dd>
        </div>
      </dl>

      <Label as="p" className="mb-2.5 mt-6">Capabilities</Label>
      <ul className="grid max-w-[720px] grid-cols-1 gap-2 sm:grid-cols-2">
        {Object.entries(CAP_LABELS).map(([k, label]) => {
          const on = !!caps[k];
          return (
            <li
              key={k}
              className={cn(
                "flex items-center gap-2.5 rounded-lg border px-3 py-2 text-[13px]",
                on ? "border-line bg-surface text-ink" : "border-line/60 text-muted"
              )}
            >
              <span
                className={cn(
                  "flex h-5 w-5 shrink-0 items-center justify-center rounded-full",
                  on ? "bg-success/[0.14] text-success" : "bg-surface-2 text-faint"
                )}
                aria-hidden="true"
              >
                {on ? <CheckIcon className="h-3 w-3" strokeWidth={3} /> : <MinusIcon className="h-3 w-3" strokeWidth={2.5} />}
              </span>
              <span>{label}</span>
              <span className="sr-only">{on ? "granted" : "not granted"}</span>
            </li>
          );
        })}
      </ul>
      <WorkspacesBlock me={me} />
    </Panel>
  );
}

const WORKSPACE_FIELDS = {
  name: "Workspace name",
  slug: "Workspace name",
  notification_email: "Reminder address",
  slack_webhook_url: "Slack incoming webhook",
  teams_webhook_url: "Teams incoming webhook",
};

function WorkspacesBlock({ me }) {
  const { ask, confirmDialog } = useConfirm();
  const [current, setCurrent] = useState(null);
  const [list, setList] = useState(null);
  const [name, setName] = useState("");
  const [withFrameworks, setWithFrameworks] = useState(true);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const [inbox, setInbox] = useState("");
  const [slack, setSlack] = useState("");
  const [teams, setTeams] = useState("");
  const superuser = !!me?.is_superuser;
  const [currentErr, setCurrentErr] = useState(null);
  const [listErr, setListErr] = useState(null);

  // Only the newest answer counts: a slower, older one must not overwrite a newer one.
  const asked = useRef(0);
  const load = () => {
    setCurrentErr(null);
    const mine = ++asked.current;
    api.get("/workspaces/current/")
      .then((r) => {
        if (mine !== asked.current) return;
        setCurrent(r.data || null);
        // Fill the address once, never over what was typed since. Webhook URLs are credentials the API never returns,
        // so those boxes stay empty and only say whether one is configured.
        setInbox((typed) => typed || r.data?.notification_email || "");
      })
      .catch((e) => {
        if (mine !== asked.current) return;
        setCurrent(null);
        setCurrentErr(errorText(e, "Couldn't load the workspace."));
      });
    if (superuser) {
      setListErr(null);
      fetchAll("/workspaces/")
        .then((rows) => { if (mine === asked.current) setList(rows); })
        .catch((e) => {
          if (mine !== asked.current) return;
          // A failed read is not an empty list: say so, and offer the read again.
          setList(null);
          setListErr(errorText(e, "Couldn't load the workspaces."));
        });
    }
  };
  useEffect(() => { load(); }, [superuser]); // eslint-disable-line react-hooks/exhaustive-deps

  function switchTo(slug) {
    // Back would bring this page out of the browser's back/forward cache as it was, naming the workspace just left while
    // every request goes to the new one: a page brought back that way is loaded again.
    window.addEventListener("pageshow", (event) => { if (event.persisted) window.location.reload(); }, { once: true });
    // Always send the slug: blanking it for "default" leaves a superuser whose own workspace differs in the one they were in.
    chooseWorkspace(slug);
    window.location.assign("/");
  }

  async function create(e) {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setMsg(null);
    try {
      const { data } = await api.post("/workspaces/", { name: name.trim(), with_frameworks: withFrameworks });
      setName("");
      setMsg({ ok: true, text: `Created ${data.name}${withFrameworks ? " with the framework library" : ""}.` });
      load();
    } catch (err) {
      setMsg({ ok: false, text: errorText(err, "Couldn't create the workspace.", WORKSPACE_FIELDS) });
    } finally {
      setBusy(false);
    }
  }

  async function saveInbox(e) {
    e.preventDefault();
    if (!current) return;
    setBusy(true);
    setMsg(null);
    try {
      // Send a webhook only when typed: the boxes are always empty on load, so an empty one means "leave it", never "clear it".
      const body = { notification_email: inbox.trim() };
      if (slack.trim()) body.slack_webhook_url = slack.trim();
      if (teams.trim()) body.teams_webhook_url = teams.trim();
      await api.patch(`/workspaces/${current.id}/`, body);
      setInbox(inbox.trim());
      setSlack("");
      setTeams("");
      const chatNote = slack.trim() || teams.trim() ? ", and its chat events to its own channel" : "";
      setMsg({ ok: true, text: inbox.trim()
        ? `Reminders for ${current.name} now go to ${inbox.trim()}${chatNote}.`
        : `Reminders for ${current.name} fall back to the default address.` });
      load();
    } catch (err) {
      setMsg({ ok: false, text: errorText(err, "Couldn't save the workspace settings.", WORKSPACE_FIELDS) });
    } finally {
      setBusy(false);
    }
  }

  async function removeWebhook(field) {
    if (!current) return;
    setBusy(true);
    setMsg(null);
    try {
      await api.patch(`/workspaces/${current.id}/`, { [field]: "" });
      if (field === "slack_webhook_url") setSlack(""); else setTeams("");
      setMsg({ ok: true, text: `Channel removed. ${current.name}'s events stop going to it.` });
      load();
    } catch (err) {
      setMsg({ ok: false, text: errorText(err, "Couldn't remove the channel.") });
    } finally {
      setBusy(false);
    }
  }

  function askRemoveWebhook(field) {
    const channel = field === "slack_webhook_url" ? "Slack" : "Teams";
    ask({
      title: `Remove the ${channel} channel?`,
      description: `${current?.name || "This workspace"}'s events stop going to ${channel}, and the saved webhook address is erased.`,
      confirmLabel: "Remove channel",
      onConfirm: () => removeWebhook(field),
    });
  }

  function archive(ws) {
    ask({
      title: `Archive ${ws.name}?`,
      description: "Its people can no longer sign in. Nothing is deleted.",
      confirmLabel: "Archive workspace",
      onConfirm: () => reallyArchive(ws),
    });
  }
  async function reallyArchive(ws) {
    setBusy(true);
    setMsg(null);
    try {
      await api.patch(`/workspaces/${ws.id}/`, { is_active: false });
      setMsg({ ok: true, text: `Archived ${ws.name}.` });
      load();
    } catch (err) {
      setMsg({ ok: false, text: errorText(err, "Couldn't archive the workspace.") });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-6 border-t border-line pt-5" data-testid="workspaces">
      {confirmDialog}
      <Label as="p" className="mb-2.5">Workspace</Label>
      <div className="text-[13px] text-ink">
        {current ? (
          <>
            <span className="font-semibold">{current.name}</span>
            <span className="ml-2 font-mono text-xs text-muted">{current.slug}</span>
          </>
        ) : currentErr ? (
          <span role="alert" className="text-danger">
            {currentErr}{" "}
            <button type="button" className="link" onClick={load}>Try again</button>
          </span>
        ) : <Loading className="px-0 py-1 text-left" />}
      </div>
      {superuser ? (
        <>
          <form onSubmit={saveInbox} className="mt-4 grid gap-2 sm:grid-cols-2">
            <Field id="workspace-inbox" label="Reminder address for this workspace" className="sm:col-span-2">
              <input id="workspace-inbox" type="email" className="input" value={inbox} disabled={busy}
                     placeholder="grc@your-company.example"
                     onChange={(e) => setInbox(e.target.value)} />
            </Field>
            <Field id="workspace-slack" label="Slack incoming webhook for this workspace"
                   hint={current?.slack_configured ? "Configured. Type a new URL to replace it." : null}>
              <input id="workspace-slack" type="url" className="input font-mono text-xs" value={slack} disabled={busy}
                     placeholder={current?.slack_configured ? "••••••••  (configured)" : "https://hooks.slack.com/services/…"}
                     onChange={(e) => setSlack(e.target.value)} />
              {current?.slack_configured ? (
                <Button size="sm" variant="ghost" className="mt-1" disabled={busy} aria-label="Remove Slack channel"
                        onClick={() => askRemoveWebhook("slack_webhook_url")}>Remove</Button>
              ) : null}
            </Field>
            <Field id="workspace-teams" label="Teams incoming webhook for this workspace"
                   hint={current?.teams_configured ? "Configured. Type a new URL to replace it." : null}>
              <input id="workspace-teams" type="url" className="input font-mono text-xs" value={teams} disabled={busy}
                     placeholder={current?.teams_configured ? "••••••••  (configured)" : "https://…webhook.office.com/…"}
                     onChange={(e) => setTeams(e.target.value)} />
              {current?.teams_configured ? (
                <Button size="sm" variant="ghost" className="mt-1" disabled={busy} aria-label="Remove Teams channel"
                        onClick={() => askRemoveWebhook("teams_webhook_url")}>Remove</Button>
              ) : null}
            </Field>
            <div className="sm:col-span-2">
              <Button type="submit" size="sm" variant="secondary" disabled={busy || !current}>{busy ? "Saving…" : "Save changes"}</Button>
            </div>
          </form>
          <ul className="mt-4 divide-y divide-line rounded-xl border border-line bg-surface-2">
            {(list || []).map((ws) => (
              <li key={ws.id} className="flex flex-wrap items-center gap-2 px-3 py-2 text-[13px]">
                <span className={cn("font-medium", ws.is_active ? "text-ink" : "text-faint line-through")}>{ws.name}</span>
                <span className="font-mono text-xs text-muted">{ws.slug}</span>
                <span className="text-xs text-muted">· {ws.users} {ws.users === 1 ? "person" : "people"}</span>
                <span className="ml-auto flex items-center gap-1.5">
                  {current?.id === ws.id ? (
                    <Badge tone="accent">Current</Badge>
                  ) : ws.is_active ? (
                    <Button size="sm" variant="secondary" onClick={() => switchTo(ws.slug)} disabled={busy}>Switch</Button>
                  ) : (
                    <Badge tone="muted">Archived</Badge>
                  )}
                  {ws.is_active && ws.slug !== "default" && current?.id !== ws.id ? (
                    <Button size="sm" variant="ghost" onClick={() => archive(ws)} disabled={busy}>Archive</Button>
                  ) : null}
                </span>
              </li>
            ))}
            {list && !list.length ? <li className="px-3 py-2 text-xs text-muted">No workspaces.</li> : null}
          </ul>
          {listErr ? (
            <div className="mt-2 flex flex-wrap items-center gap-3">
              <div className="notice notice-err flex-1" role="alert">{listErr}</div>
              <Button size="sm" onClick={load}>Try again</Button>
            </div>
          ) : null}
          <form onSubmit={create} className="mt-3 flex flex-wrap items-end gap-2">
            <Field id="new-workspace" label="New workspace" className="min-w-[220px] flex-1">
              <input
                id="new-workspace"
                className="input"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Workspace name"
                disabled={busy}
              />
            </Field>
            <label className="flex items-center gap-2 pb-2 text-xs text-muted">
              <input type="checkbox" checked={withFrameworks} onChange={(e) => setWithFrameworks(e.target.checked)} disabled={busy} />
              Seed the framework library
            </label>
            <Button type="submit" size="sm" disabled={busy || !name.trim()}>{busy ? "Creating…" : "Create"}</Button>
          </form>
        </>
      ) : null}
      {msg ? <Notice kind={msg.ok ? "ok" : "err"} onDismiss={() => setMsg(null)} className="mt-3">{msg.text}</Notice> : null}
    </div>
  );
}

const signingLabel = (key) => {
  if (key?.key_id) return `Ed25519 · key ${key.key_id}`;
  if (key?.enabled === false) return "Off";
  return key?.per_workspace ? "One key per workspace" : "No key configured";
};

// Shown only where Pro is not installed; the same plain link in About and under the Settings list.
function UpgradeLink() {
  return (
    <a href={PRICING_URL} target="_blank" rel="noopener noreferrer" className="link">
      Upgrade to Pro
      <ExternalLinkIcon className="h-3 w-3" strokeWidth={2} aria-hidden="true" />
    </a>
  );
}

function AboutSection({ me }) {
  const { health } = useShell();
  // An external auditor is refused /frameworks/: do not request it, so there is no 403 on their console and no "nothing loaded".
  const auditor = !!me?.capabilities?.auditor;
  const [frameworks, setFrameworks] = useState(null);
  const [err, setErr] = useState(null);

  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let alive = true;
    if (auditor) return undefined;
    setErr(null);
    fetchAll("/frameworks/")
      .then((list) => {
        if (alive) setFrameworks(list);
      })
      .catch((e) => {
        if (!alive) return;
        // A failed read is not an empty library: the row shows a dash, never "0 loaded".
        setFrameworks(null);
        setErr(errorText(e, "Couldn't load frameworks."));
      });
    return () => {
      alive = false;
    };
  }, [auditor, attempt]);

  // /health/ has no workspace, so on a multi-organisation install it names no key: ask as the signed-in person.
  // An auditor is refused and keeps the health figures, as does anyone if the call fails.
  const [workspaceKey, setWorkspaceKey] = useState(null);
  useEffect(() => {
    if (auditor) return undefined;
    let alive = true;
    api.get("/signing-keys/current/")
      .then((r) => {
        if (alive) setWorkspaceKey(r.data);
      })
      .catch((e) => console.warn("Conformiti: signing key unavailable", e?.message));
    return () => {
      alive = false;
    };
  }, [auditor]);
  const signingKey = workspaceKey || health?.signing;

  const scanning = health?.scanning;
  const scannerLabel = !scanning || !scanning.enabled
    ? "Off"
    : scanning.reachable
      ? `On · answering${scanning.latency_ms != null ? ` in ${scanning.latency_ms} ms` : ""}`
      : `On · not answering${scanning.down_since ? ` since ${String(scanning.down_since).slice(0, 16).replace("T", " ")}` : ""}`;
  const rows = [
    ["Version", health?.version ? `v${health.version}` : "-"],
    ["Edition", me?.pro ? editionTitle(me) : "Core"],
    ["Core licence", "AGPL-3.0"],
    ["Data", health?.demo_accounts ? "Seeded demo set" : "Live workspace"],
    ...(auditor ? [] : [["Frameworks", frameworks ? `${frameworks.length} loaded` : err ? "-" : "Loading…"]]),
    ["Malware scanning", scannerLabel],
    ["Package signing", signingLabel(signingKey)],
    ...(signingKey?.fingerprint ? [["Signing key fingerprint", `sha256:${signingKey.fingerprint}`]] : []),
  ];

  return (
    <Panel className="p-5">
      <SectionTitle
        title="About"
        badge={
          health?.demo_accounts ? (
            <Badge tone="warning" mono>
              Demo data
            </Badge>
          ) : null
        }
      />

      <dl className="mt-5 max-w-[720px]">
        {rows.map(([k, v]) => (
          <div key={k} className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 border-b border-line py-2.5">
            <dt className="shrink-0 text-xs text-muted">{k}</dt>
            {/* A 71-character fingerprint is one word: break-words stops it overflowing. */}
            <dd className="tabular min-w-0 grow break-words text-right font-mono text-xs text-ink">{v}</dd>
          </div>
        ))}
      </dl>

      {auditor ? null : (
        <>
          <Label as="p" className="mb-2.5 mt-6">Frameworks</Label>
          {err ? (
            <div className="flex max-w-[720px] flex-wrap items-center gap-3">
              <div className="notice notice-err flex-1" role="alert">
                {err}
              </div>
              <Button size="sm" onClick={() => setAttempt((n) => n + 1)}>
                Try again
              </Button>
            </div>
          ) : frameworks === null ? (
            <Loading className="py-6 text-left" />
          ) : frameworks.length === 0 ? (
            <Empty title="No frameworks loaded" />
          ) : (
            <ShowMore total={frameworks.length} initial={8} noun="frameworks" className="max-w-[720px]">
              {(n) => (
                <ul className="divide-y divide-line rounded-xl border border-line">
                  {frameworks.slice(0, n).map((f) => (
                    <li key={f.key || f.id} className="px-4 py-2.5">
                      <div className="flex items-center justify-between gap-3">
                        <span className="min-w-0 truncate text-[13px] font-medium text-ink" title={f.name}>{f.name}</span>
                        {typeof f.control_count === "number" ? (
                          <span className="tabular shrink-0 font-mono text-2xs text-faint">{f.control_count} controls</span>
                        ) : null}
                      </div>
                      {f.authority || f.version ? (
                        <div className="mt-0.5 flex min-w-0 items-center gap-2 text-xs text-muted">
                          {f.authority ? <span className="min-w-0 truncate" title={f.authority}>{f.authority}</span> : null}
                          {f.version ? (
                            <span className="min-w-0 shrink-0 truncate font-mono text-2xs text-faint" title={f.version}>
                              {f.version}
                            </span>
                          ) : null}
                        </div>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </ShowMore>
          )}
        </>
      )}

      <div className="mt-6 flex max-w-[720px] flex-wrap items-center gap-x-3 gap-y-2">
        {me?.pro ? null : <UpgradeLink />}
        <a href={SITE_URL} target="_blank" rel="noreferrer" className="link">
          conformiti.app
          <ExternalLinkIcon className="h-3 w-3" strokeWidth={2} aria-hidden="true" />
        </a>
        <a href={DOCS_URL} target="_blank" rel="noreferrer" className="link">
          Documentation &amp; source
          <ExternalLinkIcon className="h-3 w-3" strokeWidth={2} aria-hidden="true" />
        </a>
        <a
          href={CREDIT_URL}
          target="_blank"
          rel="noreferrer"
          className="rounded text-2xs text-faint transition-colors duration-150 ease-out hover:text-muted hover:underline focus-visible:underline sm:ml-auto"
        >
          dboudreau00.github.io
        </a>
      </div>
    </Panel>
  );
}

export default function Account({ me, onUpdate }) {
  const [section, setSection] = useState("profile");
  const initial = (me?.full_name || me?.username || "?").trim().slice(0, 1).toUpperCase() || "?";

  return (
    <PanelTransition>
      <Stack className="grid grid-cols-12 gap-4">
        <StackItem className="col-span-12 lg:col-span-3">
          {/* The sticky offset clears the 64px top bar. */}
          <Panel as="aside" className="overflow-hidden lg:sticky lg:top-[80px]">
            <div className="flex items-center gap-3 border-b border-line px-4 py-4">
              <span
                className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent text-[15px] font-semibold text-accent-ink"
                aria-hidden="true"
              >
                {initial}
              </span>
              <span className="min-w-0">
                <span className="block truncate text-[13px] font-semibold text-ink">{me?.full_name || me?.username || "…"}</span>
                <span className="block truncate text-xs text-muted">{roleLabel(me)}</span>
              </span>
            </div>
            <nav aria-label="Settings sections">
              <ul className="p-2">
                {SECTIONS.map((s) => {
                  const on = s.id === section;
                  const Icon = s.icon;
                  return (
                    <li key={s.id}>
                      <button
                        type="button"
                        onClick={() => setSection(s.id)}
                        aria-current={on || undefined}
                        className={cn(
                          "relative flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left transition-colors duration-150 ease-out",
                          on ? "text-accent" : "text-muted hover:bg-surface-2 hover:text-ink"
                        )}
                      >
                        {on ? (
                          <motion.span
                            layoutId="settings-active"
                            className="absolute inset-0 rounded-lg bg-accent/10"
                            transition={{ type: "spring", stiffness: 520, damping: 38 }}
                            aria-hidden="true"
                          />
                        ) : null}
                        <Icon className="relative h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                        <span className="relative text-[13px] font-medium">{s.label}</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </nav>
            {me?.pro ? null : (
              <div className="border-t border-line p-2">
                <a
                  href={PRICING_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-muted transition-colors duration-150 ease-out hover:bg-surface-2 hover:text-ink"
                >
                  <ExternalLinkIcon className="h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                  <span className="text-[13px] font-medium">Upgrade to Pro</span>
                </a>
              </div>
            )}
          </Panel>
        </StackItem>

        <StackItem className="col-span-12 lg:col-span-9">
          <AnimatePresence mode="wait">
            <motion.div
              key={section}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={{ duration: 0.22, ease: EASE }}
            >
              {section === "profile" ? <ProfileSection me={me} onUpdate={onUpdate} /> : null}
              {section === "appearance" ? <AppearanceSection /> : null}
              {section === "security" ? <SecuritySection /> : null}
              {section === "notifications" ? <NotificationsSection me={me} onUpdate={onUpdate} /> : null}
              {section === "access" ? <AccessSection me={me} /> : null}
              {section === "about" ? <AboutSection me={me} /> : null}
            </motion.div>
          </AnimatePresence>
        </StackItem>
      </Stack>
    </PanelTransition>
  );
}
