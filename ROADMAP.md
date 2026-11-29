# Roadmap

## Shipped

- **0.1.0**: the runnable MVP, with three control libraries, evidence tree, document
  lifecycle and reminders, risk register with CSV/XLSX import, access reviews,
  meetings, champion groups, Jira, MFA, audit trail, analytics, theming.
- **0.1.1**: Docker data-loss fix, TLS on the mailbox transport, seed
  integrity, accessibility of the shell.
- **0.2.0**: full security review with fixes (rotating/revocable tokens,
  auth audit events, folder-tree integrity, upload gates, hardened
  containers), 80-test suite and CI, production-safe one-command install,
  readiness history, controls export, current dependencies, and the redesigned
  interface with four theme packs.
- **0.3.0**: audit packages (sealed, hash-pinned evidence issued to a named
  external auditor, with a self-verifying export bundle), per-control readiness
  scoring, field encryption for the TOTP secret and the Jira token,
  authenticated evidence downloads, optional ClamAV scanning, opt-in HttpOnly
  cookie authentication, and an end-to-end browser suite run against both
  transports in CI.
- **0.4.0**: vendor risk management (register, assurance on file, security
  questionnaire, computed posture and rating), a per-vendor shared
  responsibility matrix that is typed, prompted or imported with column and
  value recognition, an onboarding prompt in the notification tray, a RACI
  responsibility matrix for people and vendors, in-browser viewing of PDF,
  image, Word and Excel evidence with a digest the reviewer can check, and
  single sign-on over OpenID Connect configured from the environment.
- **0.4.1**: sample items on a package control (population, sealed items,
  per-item pass/exception/not-tested by the auditor, `samples.csv` in the
  bundle), responsibility matrix export in the vendor's own layout, and a
  bridge-letter reminder when a SOC report lapses.
- **0.5.0**: SAML 2.0 single sign-on, step-up to a local authenticator on
  SSO logins, PDFs drawn by pdf.js instead of a plugin frame, and the fix for
  the duplicate Content-Disposition header that had broken every download
  through nginx since 0.3.0.
- **0.6.0**: the security questionnaire sent to the vendor to answer by a
  time-boxed link, passkeys / security keys (WebAuthn) as a second factor
  with a clone detector that fails closed, and the PBC request list with
  due-date reminders on every audit package.
- **0.6.1**: roll-forward (next year's package from last year's, with a
  year-over-year diff and a manifest that names its predecessor), backup
  codes owned by the account so passkey-only people have them, a watch on
  the malware scanner with re-scan and quarantine, and cookie transport as
  the default, with `__Host-`/`__Secure-` prefixes whenever the cookies are
  Secure (behind TLS).
- **0.7.0**: detached Ed25519 signatures over every sealed manifest, from a
  key kept in a file outside the database, with the public key published,
  a standard-library verifier in the bundle, and key rotation.
- **0.8.0**: Slack and Microsoft Teams by incoming webhook (sealed, issued
  and withdrawn packages, the auditor's requests and returns, returned
  questionnaires, scanner outages, quarantines, a daily summary) and a
  per-person daily or weekly digest of the tray by email.
- **0.9.0**: Workspaces, one installation serving several organisations,
  each seeing only its own; superuser switch, archive, per-workspace jobs
  and seeding.
- **0.9.1 to 0.9.4** closed the findings of an adversarial review of 0.9.0,
  all fifty of them: ORM-level workspace scoping, a bundle-wide signature
  and a per-workspace signing key, MFA on the admin site, the auditor role
  refused everything outside its engagement by a deny-by-default permission
  (bar the audit trail and the access reviews, which it reads by design, see
  [REVIEWS.md](REVIEWS.md)), one-time TOTP and backup codes, a row lock on
  sealing, no third-party assets.
- **0.9.5** closed the second independent review: reminders claimed before
  they are sent (so two schedulers cannot both send one) and retried the next
  day when a send fails, the review clock reset on cadence changes, sessions
  revoked on an administrator's password reset, access-review revocations
  applied on completion, the readiness score on the dashboard and in the
  history, controls added to a package from the page, a document search,
  workspace-scoped chat channels, Redis behind an optional password
  (`REDIS_PASSWORD`; none by default, and the service publishes no port) with
  an eviction policy that cannot drop the queue, a separate scheduler, and a
  backup and restore that CI performs on every push to main and every pull
  request.

- **0.9.5b** closed a third independent review: chat webhook URLs are never
  returned by the API and are encrypted at rest, a webhook may only address a
  host Slack or Teams issues them on and its address is checked and pinned
  before every post (through an egress proxy, the proxy connects), redirects
  are refused, macro-enabled Office is refused as evidence, a questionnaire
  link without `PUBLIC_URL` is refused rather than guessed, a SAML response
  must name its destination and its recipient, signing out revokes the refresh
  token, the signing-key directory no longer lists the organisations on a
  server and answers a name it does not know exactly as it answers one that
  has never signed, and the demo data is no longer loaded by default.
- **0.9.5c to 0.9.5oi** are maintenance revisions. 0.9.5f, 0.9.5h and 0.9.5i
  closed the fourth, fifth and sixth independent reviews
  ([REVIEWS.md](REVIEWS.md)); [CHANGELOG.md](CHANGELOG.md) has each revision.
- **0.9.5oh** gave the interface the Conformiti theme, a dark default pack
  and a light one, lit from behind, with the typefaces bundled so nothing is
  fetched from a third party.

## Beyond 0.9.5

**0.9.5 is the last version number.** It is the feature-complete release of
the open-source edition, and every release after it is a revision letter on
it: 0.9.5b, then c, d, e and so on. That is deliberate, and
it is why this project does not follow semantic versioning: the number is
finished, so only the revision moves.

Those revisions are maintenance: security fixes, dependency updates and
compatibility with new Python, Django and PostgreSQL versions, for as long as
people run it. Automated evidence collection, additional framework libraries
and other extensions are not planned for this edition.
