import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import { ExternalLinkIcon } from "lucide-react";
import axios from "axios";
import { forgetSessionEnded, login, oidcConfig, redeemSso, samlConfig, sessionEndedAt } from "../api/client.js";
import { getAssertion, passkeyErrorText, passkeysSupported } from "../api/webauthn.js";
import { ConformitiLogo } from "../components/brand/ConformitiLogo.jsx";
import { Backlight } from "../components/layout/Backlight.jsx";
import { Button } from "../components/ui/Button.jsx";
import { Panel } from "../components/ui/Panel.jsx";

const SSO_ERRORS = {
  disabled: "Single sign-on is not configured on this server.",
  state: "That sign-in link expired or was already used. Start again.",
  provider: "The identity provider could not be reached. Try again in a moment.",
  token: "The identity provider's response could not be verified.",
  no_email: "The identity provider did not share an email address.",
  unverified_email: "The identity provider has not verified that email address.",
  domain: "That email domain is not allowed to sign in here.",
  privileged: "Administrator accounts sign in with their password.",
  ambiguous_email: "More than one account uses that email address. Ask an administrator to link your identity.",
  email_taken: "An account already uses that email address. Ask an administrator to link your identity.",
  workspace: "Single sign-on is not set up for a workspace on this server. Ask an administrator.",
  unknown_user: "No account is linked to that identity. Ask an administrator to link it.",
  already_linked: "That account is linked to a different identity at your provider. Ask an administrator to link this one.",
  inactive: "That account is deactivated.",
  role: "The server's default single sign-on role is misconfigured.",
  mfa_required: "This server requires two-factor for single sign-on. Sign in with your password once and set up two-factor, or have your identity provider assert it.",
};

// Own keys only: a code like "constructor" would resolve to an inherited function, and rendering that blanks the page.
function ssoErrorText(code) {
  if (typeof code !== "string" || !Object.prototype.hasOwnProperty.call(SSO_ERRORS, code)) return "";
  return SSO_ERRORS[code];
}

const NO_FACTORS = { totp: false, passkey: false, passkey_suspect: 0, backup_codes: false };

const INSTALL_URL = "https://github.com/dboudreau00/Conformiti/blob/main/INSTALL.md";

function Cmd({ children }) {
  return <code className="break-words font-mono text-ink">{children}</code>;
}

function InstallGuide() {
  return (
    <a href={INSTALL_URL} target="_blank" rel="noreferrer" className="link">
      Install guide
      <ExternalLinkIcon className="h-3 w-3" strokeWidth={2} aria-hidden="true" />
    </a>
  );
}

// Why a sign-in failed when it was not about the credentials; null when it was (JSON 400, 401) or the throttle (429).
// Telling someone with the right password that it is wrong sends them after the wrong problem.
function serverRefusal(ex) {
  const res = ex?.response;
  if (!res) {
    return ex?.isAxiosError
      ? "The server could not be reached. Check your connection and try again in a moment."
      : "Sign-in could not be completed in this browser. Reload the page and try again.";
  }
  const { status, data } = res;
  const detail = typeof data?.detail === "string" ? data.detail : "";
  if (status >= 500) {
    return "The server could not sign you in. Try again in a moment. If it keeps happening, tell your administrator.";
  }
  if (status === 403) {
    // Django's CSRF origin check, or its Referer form: this address is not one the server accepts. Its own text is not shown.
    if (data?.code === "csrf_origin" || /origin checking failed|does not match any trusted origins/i.test(detail)) {
      return `This server does not accept sign-ins from the address you opened it from (${window.location.origin}). `
        + "Ask your administrator to add that address to the ones the server accepts.";
    }
    if (data?.code === "csrf_referer" || /referer checking failed/i.test(detail)) {
      return "The server refused the sign-in because your browser did not send a usable referrer, which it requires over https. "
        + "A privacy setting or extension that strips referrers usually does this: allow them for this site "
        + "and try again.";
    }
    return "The server refused the sign-in. Reload the page and try again. If it keeps happening, tell your administrator"
      + (data?.code === "csrf_failed" || /csrf/i.test(detail) ? ": the server's security settings may not match this address." : ".");
  }
  if (status === 400 && (data === null || typeof data !== "object")) {
    return "The server refused the request before checking your password. "
      + "The address you opened it from is probably not one the server accepts. Ask your administrator to add it.";
  }
  // No status at all is the refusal finish() builds for a wrong step-up code.
  if (!status || status === 400 || status === 401 || status === 429) return null;
  return "Sign-in failed. Try again in a moment. If it keeps happening, tell your administrator.";
}

export default function Login({ onDone }) {
  const nav = useNavigate();
  const [health, setHealth] = useState(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [otp, setOtp] = useState("");
  const [mfaStep, setMfaStep] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [factors, setFactors] = useState(NO_FACTORS);
  const [passkey, setPasskey] = useState(null);
  const [method, setMethod] = useState("code");
  // The SSO ticket waits here, never in the URL, while the person types the second factor.
  const [ssoTicket, setSsoTicket] = useState(null);
  const [ssoNext, setSsoNext] = useState("/");
  // Where this tab was when the server ended its session ("" otherwise): read once, then forgotten, so the line and
  // the way back belong to this visit to the screen only.
  const [endedAt] = useState(sessionEndedAt);
  useEffect(() => { forgetSessionEnded(); }, []);
  const sso = oidcConfig();
  const samlSso = samlConfig();
  const canPasskey = passkeysSupported();

  useEffect(() => {
    axios.get("/api/health/").then((r) => setHealth(r.data)).catch(() => setHealth(null));
  }, []);

  function challenge(data) {
    const f = { ...NO_FACTORS, ...(data?.factors || {}) };
    setFactors(f);
    setPasskey(data?.passkey || null);
    setMethod(f.passkey && canPasskey ? "passkey" : "code");
    setMfaStep(true);
    setErr("");
  }

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const ticket = params.get("sso");
    const code = params.get("sso_error");
    if (code) {
      setErr(ssoErrorText(code) || "The identity provider declined the sign-in.");
      window.history.replaceState(null, "", "/login");
      return;
    }
    if (!ticket) return;
    const next = params.get("next") || "/";
    // A URL parser drops a tab or a line break, so "/<tab>/host" would read as "//host": no control character or space.
    const safeNext = next.startsWith("/") && !next.startsWith("//") && !/[\u0000-\u0020\u007f\\]/.test(next) ? next : "/";
    window.history.replaceState(null, "", "/login");
    setBusy(true);
    redeemSso(ticket)
      .then((data) => {
        if (data?.mfa_required) {
          setSsoTicket(ticket);
          setSsoNext(safeNext);
          challenge(data);
          return;
        }
        onDone?.(null);
        nav(safeNext);
      })
      .catch((ex) => {
        // A dropped connection or a server fault is not an expired link, and the server's own detail is the last resort.
        const data = ex?.response?.data;
        setErr(ex?.response?.status === 429
          ? "Too many attempts. Wait a minute and try again."
          : serverRefusal(ex) || ssoErrorText(data?.code) || (typeof data?.detail === "string" && data.detail) || SSO_ERRORS.state);
      })
      .finally(() => setBusy(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Enter in any field submits, independent of implicit-submission quirks.
  function onEnter(e) {
    if (e.key === "Enter") {
      e.preventDefault();
      e.currentTarget.form?.requestSubmit();
    }
  }

  /** Complete the sign-in with a second factor, by either route. */
  async function finish(second) {
    if (ssoTicket) {
      const data = await redeemSso(ssoTicket, second);
      if (data?.mfa_required) throw Object.assign(new Error("mfa"), { response: { data: { code: "mfa_invalid" } } });
      onDone?.(null);
      nav(ssoNext);
      return;
    }
    await login(username.trim(), password, second);
    onDone?.(null);
    nav(endedAt || "/");
  }

  /** A passkey challenge answers once; after a refusal, ask for a fresh one. */
  async function refreshChallenge() {
    try {
      if (ssoTicket) {
        const data = await redeemSso(ssoTicket);
        if (data?.mfa_required) setPasskey(data.passkey || null);
      } else {
        await login(username.trim(), password);
      }
    } catch (ex) {
      if (ex?.response?.data?.mfa_required) setPasskey(ex.response.data.passkey || null);
    }
  }

  async function usePasskey() {
    if (!passkey) return;
    setErr("");
    setBusy(true);
    try {
      const credential = await getAssertion(passkey.options);
      await finish({ passkey: { state: passkey.state, credential } });
    } catch (ex) {
      const data = ex?.response?.data;
      if (ex?.response?.status === 429) {
        setErr("Too many attempts. Wait a minute and try again.");
      } else if (ssoTicket && data?.code && data.code !== "mfa_invalid") {
        resetToStart(ssoErrorText(data.code) || data.detail || SSO_ERRORS.state);
      } else {
        // Off the network (not the browser's passkey prompt): a dropped connection or a server fault says so.
        const refused = ex?.response || ex?.isAxiosError ? serverRefusal(ex) : null;
        setErr(refused || data?.detail || passkeyErrorText(ex));
        await refreshChallenge();
      }
    } finally {
      setBusy(false);
    }
  }

  function resetToStart(message) {
    setSsoTicket(null);
    setMfaStep(false);
    setOtp("");
    setFactors(NO_FACTORS);
    setPasskey(null);
    setErr(message || "");
  }

  async function submit(e) {
    e.preventDefault();
    setErr("");
    setBusy(true);
    try {
      if (mfaStep) {
        await finish({ otp });
        return;
      }
      await login(username.trim(), password);
      onDone?.(null);
      nav(endedAt || "/");
    } catch (ex) {
      const data = ex?.response?.data;
      const refused = serverRefusal(ex);
      if (data?.mfa_required) {
        challenge(data);
      } else if (ex?.response?.status === 429) {
        setErr("Too many attempts. Wait a minute and try again.");
      } else if (refused) {
        setErr(refused);
      } else if (ssoTicket && data?.code && data.code !== "mfa_invalid") {
        // The ticket is gone (expired, or too many tries): back to the start.
        resetToStart(ssoErrorText(data.code) || data.detail || SSO_ERRORS.state);
      } else if (mfaStep) {
        setErr(data?.detail && !/invalid authentication code/i.test(String(data.detail))
          ? String(data.detail)
          : "That code isn't valid. Try again, or use a backup code.");
      } else if (ex?.response?.status === 401 && /workspace is archived/i.test(String(data?.detail || ""))) {
        // The password was right; the workspace it belongs to is closed.
        setErr(String(data.detail));
      } else {
        setErr("Incorrect username or password.");
      }
    } finally {
      setBusy(false);
    }
  }

  const codeWorks = factors.totp || factors.backup_codes;
  const lockedOut = mfaStep && !codeWorks && !factors.passkey && factors.passkey_suspect > 0;
  const showCode = mfaStep && !lockedOut && (method === "code" || !factors.passkey);
  const showPasskey = mfaStep && !lockedOut && factors.passkey && method === "passkey";

  const heading = mfaStep ? "Two-factor authentication" : "Sign in";
  let intro = "";
  if (lockedOut) {
    intro = "Your only passkey was disabled because it may have been cloned, and there is no "
      + "authenticator app or backup code left on this account. Ask an administrator to reset your two-factor.";
  } else if (mfaStep && showCode && !factors.totp) {
    intro = ssoTicket
      ? "Your identity provider signed you in, but did not assert two-factor. Enter one of your backup codes."
      : "Enter one of your backup codes.";
  } else if (showPasskey) {
    intro = ssoTicket
      ? "Your identity provider signed you in, but did not assert two-factor. Confirm with your passkey."
      : "Confirm it's you with your passkey or security key.";
  } else if (mfaStep) {
    intro = ssoTicket
      ? "Your identity provider signed you in, but did not assert two-factor. Enter the code from your authenticator app, or a backup code."
      : "Enter the 6-digit code from your authenticator app, or a backup code.";
  }

  return (
    <div className="relative isolate flex min-h-screen items-center justify-center bg-bg px-4">
      <Backlight variant="center" />
      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.3, ease: [0.23, 1, 0.32, 1] }}
        className="w-full max-w-[400px]"
      >
        <Panel as="div" lit bodyClassName="p-6 sm:p-7">
          <form onSubmit={submit} noValidate>
            <ConformitiLogo colour="accent" size={40} />
            <h1 className="mt-6 text-2xl font-extrabold tracking-tight text-ink">{heading}</h1>
            {intro ? <p className="mt-1 text-[13px] leading-snug text-muted">{intro}</p> : null}
            {endedAt && !mfaStep && !err ? (
              <p className="notice notice-warn mt-4" role="status">Your session ended. Sign in again.</p>
            ) : null}
            {err ? <div className="notice notice-err mt-4" role="alert">{err}</div> : null}
            {!mfaStep ? (
              <>
                <div className="mt-5">
                  <label htmlFor="login-username" className="field-label">Username</label>
                  <input
                    id="login-username"
                    name="username"
                    autoComplete="username"
                    className="input"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    onKeyDown={onEnter}
                    autoFocus
                  />
                </div>
                <div className="mt-4">
                  <label htmlFor="login-password" className="field-label">Password</label>
                  <input
                    id="login-password"
                    name="password"
                    type="password"
                    autoComplete="current-password"
                    className="input"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    onKeyDown={onEnter}
                  />
                </div>
              </>
            ) : null}
            {showCode ? (
              <div className="mt-5">
                <label htmlFor="login-otp" className="field-label">Authentication code</label>
                <input
                  id="login-otp"
                  name="otp"
                  className="input font-mono"
                  value={otp}
                  onChange={(e) => setOtp(e.target.value)}
                  onKeyDown={onEnter}
                  autoFocus
                  inputMode="text"
                  autoComplete="one-time-code"
                  placeholder="123456 or backup code"
                />
              </div>
            ) : null}
            {showPasskey ? (
              <Button
                type="button"
                variant="primary"
                className="mt-5 w-full"
                disabled={busy || !passkey}
                onClick={usePasskey}
                autoFocus
              >
                {busy ? "Waiting for your passkey…" : "Use passkey"}
              </Button>
            ) : !lockedOut ? (
              <Button
                type="submit"
                variant="primary"
                className="mt-5 w-full"
                disabled={busy || (mfaStep ? !otp : (!username || !password))}
              >
                {busy ? "Signing in…" : mfaStep ? "Verify" : "Sign in"}
              </Button>
            ) : null}
            {mfaStep && !lockedOut && factors.passkey && codeWorks ? (
              <button
                type="button"
                className="link mt-3 block"
                disabled={busy}
                onClick={() => {
                  setErr("");
                  setMethod(method === "passkey" ? "code" : "passkey");
                }}
              >
                {method === "passkey" ? (factors.totp ? "Use a code instead" : "Use a backup code instead") : "Use a passkey instead"}
              </button>
            ) : null}
            {mfaStep && !lockedOut && factors.passkey && !canPasskey && !codeWorks ? (
              <p className="mt-3 text-xs text-muted">
                This browser cannot use passkeys. Sign in from a browser that can, or ask an administrator to reset your two-factor.
              </p>
            ) : null}
            {(sso.enabled || samlSso.enabled) && !mfaStep ? (
              <>
                <div className="my-4 flex items-center gap-3" aria-hidden="true">
                  <span className="h-px flex-1 bg-line" />
                  <span className="font-mono text-2xs uppercase tracking-label text-faint">or</span>
                  <span className="h-px flex-1 bg-line" />
                </div>
                {sso.enabled ? (
                  <Button
                    type="button"
                    variant="secondary"
                    className="w-full"
                    disabled={busy}
                    onClick={() => window.location.assign("/api/auth/oidc/start/")}
                  >
                    {sso.label}
                  </Button>
                ) : null}
                {samlSso.enabled ? (
                  <Button
                    type="button"
                    variant="secondary"
                    className={sso.enabled ? "mt-2 w-full" : "w-full"}
                    disabled={busy}
                    onClick={() => window.location.assign("/api/auth/saml/start/")}
                  >
                    {samlSso.label}
                  </Button>
                ) : null}
              </>
            ) : null}
            {mfaStep ? (
              <button type="button" className="link mt-4" onClick={() => resetToStart("")}>
                {ssoTicket ? "← Start over" : "← Back to password"}
              </button>
            ) : health?.demo_accounts ? (
              <p className="mt-4 text-center text-xs text-muted">
                This server still has its demo accounts. Create an administrator of your own and remove them before real use.{" "}
                <InstallGuide />
              </p>
            ) : health?.first_admin_needed === true ? (
              // Only while no active account exists, so a working deployment never shows it.
              <p className="mt-4 text-center text-xs text-muted">
                No account can sign in on this server. With Docker, run <Cmd>docker compose exec backend python manage.py createsuperuser</Cmd> in
                the install folder, or to look around first set <Cmd>SEED_DEMO_DATA=true</Cmd> in <Cmd>.env</Cmd> and run <Cmd>docker compose up -d</Cmd>;
                the sample password is printed once in <Cmd>docker compose logs backend</Cmd>. Without Docker, run <Cmd>python manage.py createsuperuser</Cmd> in{" "}
                <Cmd>backend/</Cmd>.{" "}
                <InstallGuide />
              </p>
            ) : null}
            {!mfaStep && health?.first_admin_needed !== true ? (
              <p className="mt-4 text-center text-xs text-muted">Forgotten your password? Ask an administrator.</p>
            ) : null}
          </form>
        </Panel>
        {/* normal-case: the revision letter in a release name is lower-case, as /api/health/ and the tags spell it. */}
        <p className="mt-4 text-center font-mono text-2xs uppercase tracking-label text-faint">
          {health?.version ? <>Conformiti <span className="normal-case">v{health.version}</span></> : ""}
        </p>
      </motion.div>
    </div>
  );
}
