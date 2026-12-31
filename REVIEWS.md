# Security and code reviews

This document consolidates eleven review records of Conformiti core: one
internal line-by-line review (0.2.0), seven independent reviews (an
adversarial review of 0.9.0, a source review of 0.9.5, four further
source reviews closed in 0.9.5f, 0.9.5h, 0.9.5i and 0.9.5oc, and a release
review of 0.9.5ol closed in 0.9.5om), an engineering review of 0.9.5oi
closed in 0.9.5oj, an internal source review of 0.9.5ok closed in 0.9.5ol,
and the internal code review that followed the release review, also closed
in 0.9.5om. For each review it gives
the method, every finding, and where the finding stands today.

The finding identifiers (S-1, M-4, L-8 and so on) are the ones the code, the
tests and the changelog cite. They are kept exactly as the original review
records numbered them. The same identifier recurs across reviews (an S-1 in
the 0.9.5 review and an S-01 in the 0.2.0 review, an M-1 in three reviews), so
a citation always names its review: "0.9.5 review, S-3" or "0.9.5f review,
H-3". Reviews are named by the release that closed them, as the code comments
do, with the release reviewed given in the heading. SECURITY.md lists the same
reviews by the release each one reviewed, so its 0.9.5e review is the "0.9.5f
review" here.

**Status means status at v0.9.5ma (HEAD b580826)**, except in the 0.9.5oc,
0.9.5oj, 0.9.5ol and 0.9.5om sections, which give it at the release that closed them. How a
status was set:

- *Fixed*: the named function, setting or file was read at that commit and
  the fix is there, and the backend test modules that lock it pass.
- *Fixed (not re-verified)*, or a stated part that was not re-checked:
  something the tree cannot show on its own (a browser rendering, `npm
  audit`).
- *Accepted* and *Deferred*: the finding was left as it is, on the reasoning
  given under "Deferred and accepted".
- *Regressed*: a fix that has gone. None was found.

Limits of the re-check: the backend suite (829 tests, 1 skipped) was run
against SQLite with the password hasher swapped for a fast one, and passed.
`tools/validate.py` passed (20 checks). The frontend build, the Playwright
suite, `npm audit` and the container and compose jobs were not re-run for this
document. Where no test in the tree exercises a fixed behaviour, the row says
so.

## Summary

| Review | Kind | Reviewed | Findings | Fixed | Deferred or accepted | Open | Fixed in |
|---|---|---|---|---|---|---|---|
| 0.2.0, line by line | internal | 0.1.1 | 34 | 32 | 2 | 0 | 0.2.0 |
| 0.9.0, adversarial | independent | 0.9.0 | 50 (of 69 candidates) | 48 in full, 2 in part | 1 part (H-16) | 1 part (H-14) | 0.9.1 to 0.9.4 |
| 0.9.5, source review | independent | 0.9.5 | 9, plus 2 found while fixing | 11 | 0 | 0 | 0.9.5b |
| 0.9.5f, fourth independent | independent | 0.9.5e | 14, plus 3 raised in passing | 17 | 0 | 0 | 0.9.5f (0.9.5g for one follow-up) |
| 0.9.5h, fifth independent | independent | 0.9.5g | 14 | 13 | 1 | 0 | 0.9.5h |
| 0.9.5i, sixth independent | independent | 0.9.5h | 3 | 3 | 0 | 0 | 0.9.5i |
| 0.9.5oc, seventh independent | independent | 0.9.5ob | 70 (6 not defects as reported) | 62 | 2 deferred | 0 | 0.9.5oc |
| 0.9.5oj, engineering review | engineering | 0.9.5oi | 5 | 4 in full, 1 in part | 1 part (F1) | 0 | 0.9.5oj |
| 0.9.5ol, source review | internal | 0.9.5ok | 76 | 65 in full, 9 in part | 2 (A16, B7), and the 9 parts; B7 and C12's part closed in 0.9.5om | 0 | 0.9.5ol |
| 0.9.5om, release review | independent | 0.9.5ol | 10, and 3 known items | 10, and the 3 known items | 0 | 0 | 0.9.5om |
| 0.9.5om, code review | internal | 0.9.5ol with the release review's fixes | not counted | all but those listed as left | see "Deferred and accepted" | 0 | 0.9.5om |

Notes on the counts:

- 0.2.0: 19 security findings (S-01 to S-19), 10 on correctness and
  operations (C-01 to C-10), 5 on the interface (U-01 to U-05). Two of the 32
  fixed carry a limited check (U-02, U-03), and one has a part not re-run
  (C-04). Four deliberate non-changes named in the review (its section 3) are
  not numbered findings and are listed under "Deferred and accepted".
- 0.9.0: 69 candidates, 50 confirmed, 5 contested, 14 killed in
  verification. The review counts all 50 as fixed. Two were closed in part
  only: H-14 (the throttle key was fixed, no account lockout was added) and
  H-16 (quarantined bytes are no longer archived, but a new version still
  clears quarantine). The 5 contested were not fixed on that evidence; each
  is taken up under "Deferred and accepted" with its status today.
- Other reviews listed in `SECURITY.md` have no review record of their own and
  are not consolidated here: the 0.1.0 first pass, the 0.9.4 review, the 0.9.5j
  code review, the 0.9.5l post-release install check and the 0.9.5m release
  review. `CHANGELOG.md` describes them.

---

## 0.2.0 review: internal, line by line (v0.1.1)

Internal, dated 2026-09-03, of the whole repository at v0.1.1: backend,
frontend, installers, containers and documentation. Every app and page was
read in full, the running system was driven over HTTP (five personas,
adversarial requests, the installer on Windows, the compose stack in Docker),
and a test was written for each finding. Two more defects (S-19, C-10) were
found afterwards by running the release rather than reading it. Severity:
High is exploitable for data loss, escalation or denial of service; Medium is
a control materially weaker than documented; Low is hardening; Info is a
noted limit.

### Security

| ID | Sev | Finding | Status at 0.9.5ma |
|---|---|---|---|
| S-01 | High | Folder parent cycle loops forever in every access check | Fixed. `Folder.ancestors` (bounded, raises), `Folder.would_cycle`, `FolderSerializer.validate_parent`; `FolderIntegrityTests` |
| S-02 | High | Re-parenting planted a subtree under a folder the mover could not see | Fixed. `FolderViewSet.perform_update`: manage on the folder, edit on the destination, top level needs the folders capability, seeded folders immovable; `FolderIntegrityTests` |
| S-03 | High | Refresh tokens neither rotated nor revocable | Fixed. `ROTATE_REFRESH_TOKENS`, `BLACKLIST_AFTER_ROTATION`, `LogoutView`, weekly `accounts.tasks.flush_expired_tokens`, rotated token stored in `frontend/src/api/client.js`; `TokenLifecycleTests`. Later hardened by 0.9.5f M-4 |
| S-04 | Med | Throttle counters per process | Fixed. `CACHE_URL` selects Redis in `config/settings.py`, compose sets it; without it the boot emits a warning and each worker counts alone |
| S-05 | Med | Owner could delete own evidence with view-only folder access | Fixed. `documents/permissions.py` (DELETE needs manage); `DocumentLifecycleTests.test_owner_may_edit_but_not_delete_without_manage` |
| S-06 | Med | No upload size or type limit | Fixed. `validate_upload` in `documents/uploads.py` on every upload path, `MAX_UPLOAD_MB`, nginx `/media/` sandbox CSP; `test_upload_size_ceiling`, `test_active_content_extensions_are_refused`. Extended by 0.9.5 S-4 and 0.9.5f M-2 |
| S-07 | Med | Auth events absent from the audit trail, mutation entries recorded the path only | Fixed. `audit/events.py`, `audit/middleware.py` (`SENSITIVE_KEYS` excluded); `AuditMiddlewareTests`, `LoginTests` |
| S-08 | Med | Docker path ran DEBUG on with the published placeholder key | Fixed. Compose sets `DJANGO_DEBUG: ${CONFORMITI_DEBUG:-false}`, key generated into a volume. Two follow-ups: S-19 and 0.9.5f H-3 |
| S-09 | Med | API and admin published on all interfaces, browsable API on | Fixed. Compose publishes `127.0.0.1:${CONFORMITI_API_PORT:-8000}`; `DEFAULT_RENDERER_CLASSES` is JSON only off DEBUG. Since 0.9.5oc compose publishes no API port at all (INSTALL.md, Debugging the API) |
| S-10 | Low | Built-in role flags editable through the API | Fixed. `RoleViewSet.perform_update`; `test_builtin_role_flags_are_locked_but_custom_roles_work` |
| S-11 | Low | Non-superuser admin could reset a superuser's MFA | Fixed. `UserViewSet.reset_mfa` |
| S-12 | Low | Folder names unvalidated | Fixed. `validate_folder_name` (`documents/models.py`), migration 0002; `test_folder_names_are_single_path_segments` |
| S-13 | Low | Notification dismiss accepted arbitrary keys | Fixed. `NotificationDismissView` accepts only keys in the caller's live feed; `test_mark_read_and_dismiss` |
| S-14 | Low | CSP shipped commented out (inline script) | Fixed. `frontend/public/theme-init.js`; nginx sends a CSP with `script-src 'self' 'wasm-unsafe-eval'` |
| S-15 | Low | Password minimum 8 | Fixed. `PASSWORD_MIN_LENGTH` defaults to 12 |
| S-16 | Low | Container ran as root | Fixed. `backend/Dockerfile` creates uid 10001 and sets `USER app` |
| S-17 | Info | `GET /users/` readable by every signed-in user | Accepted; see below |
| S-18 | Info | MFA challenge confirms the password before asking for the code | Accepted; see below |
| S-19 | High | `DEBUG=true` from a developer `.env` leaked into the Docker stack | Fixed. Compose reads `CONFORMITI_DEBUG` and `CONFORMITI_SECRET_KEY`; validator check 16 (compose isolation) passes |

### Correctness and operations

| ID | Sev | Finding | Status at 0.9.5ma |
|---|---|---|---|
| C-01 | High | Installers and container ran `makemigrations` at install time | Fixed. `install.sh` and `install.ps1` run only `makemigrations --check`; `entrypoint.sh` applies shipped migrations; CI runs `--check`; validator check 2 fails on any other use |
| C-02 | Med | `install.ps1` ignored native exit codes and versions | Fixed. `Fail` on non-zero `$LASTEXITCODE`, Python 3.11+ and Node 20.19+ checks in `install.ps1`, matching checks in `install.sh` |
| C-03 | Med | Celery beat "24 h after start" schedule, worker started before migrations | Fixed. `crontab(hour=REVIEW_SCAN_HOUR)` in settings; compose `depends_on` uses `service_healthy`; a separate `beat` service since 0.9.5 |
| C-04 | Med | End-of-life Django, React Router advisories, psycopg2 | Fixed (versions re-verified, `npm audit` not re-run). `requirements.txt`: Django `>=5.2.17,<6.0`, `psycopg[binary]>=3.3.5`; `package.json`: react-router-dom `^7.9.0`, vite `^8.2.2` (Vite 7 at the time) |
| C-05 | Low | `date.today()` ignored `TIME_ZONE` | Fixed. `timezone.localdate()` in analytics, attestations, notifications; only the demo seeder (`bootstrap_demo`) still calls `date.today()` |
| C-06 | Low | Duplicate evidence link or group membership gave a 500 | Fixed. Unique constraints with serializer validation; tests in `compliance/tests.py` ("duplicate link -> 400") and `governance/tests.py` ("duplicate membership is a 400") |
| C-07 | Low | `LICENSE` missing | Fixed. MIT `LICENSE` at the repository root |
| C-08 | Low | No health endpoint | Fixed. `/api/health/` (`config/health.py`), compose healthchecks |
| C-09 | Low | No tests, no CI | Fixed. `.github/workflows/ci.yml`; the backend suite is 829 tests at 0.9.5ma |
| C-10 | Med | Audit-log filter dropdowns listed each action once per entry | Fixed. `AuditLogViewSet.facets` uses `.order_by()` before `.distinct()`; `test_facets_are_deduplicated` |

### Interface

| ID | Sev | Finding | Status at 0.9.5ma |
|---|---|---|---|
| U-01 | Med | Write controls shown to roles the API rejects | Fixed. `can_unlink` (`compliance/serializers.py`, `ControlDetail.jsx`), `manage_users` gate (`pages/UserAudit.jsx`, `canWrite`), skipped reasons surfaced (`ControlDetail.jsx`) |
| U-02 | Med | Folder tree, tabs, chips and rows not keyboard-operable | Fixed for the folder tree (`FolderTree.jsx`: `role="tree"`, arrow keys); tabs, chips and rows not re-verified |
| U-03 | Low | Light-only backgrounds broke the dark themes | Fixed (not re-verified). Needs a browser; not checked |
| U-04 | Low | Login screen always advertised the demo password | Fixed. `Login.jsx` shows a notice only while `/api/health/` reports demo accounts; it no longer prints a password (0.9.0 C-2) |
| U-05 | Low | Sign-out revoked nothing server-side | Fixed. See S-03 |

---

## 0.9.0 review: adversarial (v0.9.0)

Independent, dated 2026-09-07, of the whole repository at v0.9.0 (`0ded621`).
Sixteen reviewers each attacked one dimension (tenancy, authentication, single
sign-on, authorisation, the unauthenticated surface, file ingest, cryptography,
injection and SSRF, the browser, concurrency, background jobs, denial of
service, deployment). Every candidate was then attacked by three more (can it
be carried out, does the cited code say this, is it already mitigated) and was
listed only if two of the three could not kill it. Result: 69 candidates, 50
confirmed (3 Critical, 25 High, 12 Medium, 10 Low), 5 contested, 14 killed.

Identifiers: the review numbers findings inside each severity table, so they
are written here C-1 to C-3 (Critical), H-1 to H-25, M-1 to M-12 and L-1 to
L-10, as later reviews cite them ("M-1" in the 0.9.5f review). Several
findings are one defect reached from two directions and were verified
separately; a row says "same as" where the fix is shared. The original tables
truncate the titles; the titles below are completed from the code.

### Critical

| ID | Finding | Fixed in | Status at 0.9.5ma |
|---|---|---|---|
| C-1 | Docker stack seeded a superuser with a published password | 0.9.2 | Fixed. `bootstrap_demo` generates the password per installation (`secrets.token_urlsafe`, or `DEMO_PASSWORD`); the demo is not seeded unless `SEED_DEMO_DATA=true` (0.9.5 S-9); `accounts/tests_demo.py` |
| C-2 | Login page printed working superuser credentials | 0.9.1 | Fixed. `Login.jsx` says the demo accounts exist and how to retire them; no password is printed |
| C-3 | Sealed-manifest workpaper fields writable after sealing | 0.9.1 | Fixed. `PackageControlViewSet.perform_update` authorises the whole request, then saves once; `SealedManifestTests` |

### High

| ID | Finding | Fixed in | Status at 0.9.5ma |
|---|---|---|---|
| H-1 | PATCH on package evidence re-pointed `document` without `assert_pinnable` | 0.9.1 | Fixed. `PackageEvidenceViewSet.perform_update`: `document` and `package_control` fixed once pinned; `test_a_pinned_artefact_cannot_be_repointed` |
| H-2 | PATCH on package samples with only `package_control` ran no authorisation | 0.9.1 | Fixed. `PackageSampleViewSet.perform_update` needs the assemble capability when no result or item field is touched; `test_a_sample_row_needs_a_reason_to_be_touched` |
| H-3 | Audit rows stamped with the actor's workspace, not the action's | 0.9.2 | Fixed. `AuditLog` is a `TenantModel` stamped with the active workspace; `accounts/tests_tenancy.py`, `test_save_with_nothing_to_go_on_refuses` |
| H-4 | A superuser's writes in a switched workspace audited into their own | 0.9.2 | Fixed. Same code and test as H-3 |
| H-5 | One installation-wide signing key, manifest with no tenant identity | 0.9.3 | Fixed. `derive_workspace_key` (HKDF over the workspace slug) in `attestations/signing.py`, manifest names the workspace; `ManifestIdentityTests`, `PerWorkspaceKeyTests` |
| H-6 | Per-IP throttles keyed on the whole `X-Forwarded-For` header | 0.9.1 | Fixed. `NUM_PROXIES` defaults to 1 in `config/settings.py`; boot warning when `BEHIND_TLS` is set and `NUM_PROXIES` is not (0.9.5h M-4). No test drives a rotating header against a throttle |
| H-7 | Django admin login bypassed MFA, the throttle and the archived-workspace refusal | 0.9.3 | Fixed. `accounts/tests_admin_login.py` (`AdminLoginTests`, `AdminSessionIsNotAnApiCredentialTests`); `SessionAuthentication` is DEBUG-only |
| H-8 | SSO account resolution ran with no active workspace | 0.9.2 | Fixed. `sso_workspace` and `resolve_user` in `accounts/oidc.py` link, match and provision inside `SSO_WORKSPACE`; an identity whose account is in another workspace is refused. No test names the cross-workspace case |
| H-9 | A revoked or expired grant did not stop an auditor reading evidence bytes through PBC assignment | 0.9.2 | Fixed. `readable_pbc_requests` (`attestations/access.py`) gives an auditor the request list through the grant only; `attestations/tests_pbc.py` |
| H-10 | Auditor could write the management response and mutate sealed sampling data | 0.9.1 | Fixed. `PackageControlViewSet.perform_update`; `SealedManifestTests`, `attestations/tests.py` `test_the_management_response_is_written_by_the_organisation_not_the_auditor` |
| H-11 | `Folder.owner` writable with EDIT, and owner means MANAGE | 0.9.1 | Fixed. `FolderViewSet.perform_update`; `test_taking_folder_ownership_needs_manage` |
| H-12 | PATCH on a document replaced the stored bytes with no edit check, scan or version | 0.9.1 | Fixed. `DocumentViewSet.perform_update` refuses `file`; `new_version` takes edit, scans, archives, bumps; `test_patching_a_file_is_refused` |
| H-13 | The Auditor role read the whole workspace | 0.9.4 | Fixed. Default permissions are `IsAuthenticated` plus `NotExternalAuditor`; routes an auditor may reach are an explicit allow-list walked by `accounts/tests_auditor_surface.py`. The audit log and access reviews stay readable by design (see Deferred and accepted) |
| H-14 | Rate limits keyed on `X-Forwarded-For`, and no account lockout | 0.9.1 | Fixed for the header keying (see H-6). No per-account lockout exists: limits are per client address (see Deferred and accepted) |
| H-15 | PATCH replaced document bytes with no scan or version snapshot | 0.9.1 | Same as H-12 |
| H-16 | A new version silently released a quarantined document and kept its bytes downloadable | 0.9.1 | Fixed for the bytes: `new_version` no longer archives quarantined bytes. A new version still clears quarantine, after a scan when scanning is on and without one when it is off (see Deferred and accepted); `test_uploads_are_marked_clean_and_a_new_version_resets_the_verdict` |
| H-17 | The audit-package ZIP streamed quarantined bytes to the auditor | 0.9.1 | Fixed. `write_bundle` (`attestations/bundle.py`) calls `refuse_if_quarantined` before writing. No test in the tree drives the export against a quarantined file; a throwaway check returned 403 |
| H-18 | PATCH re-pointed a pinned row at any document, bypassing folder permission | 0.9.1 | Same as H-1 |
| H-19 | A sealed, signed package could gain evidence rows and `/verify/` still said ok | 0.9.2 | Fixed. `package_control` fixed once pinned and `assert_open` in `PackageEvidenceViewSet.perform_update`; `lock_open` on create and delete |
| H-20 | An auditor kept reading PBC attachments after revocation by self-assigning | 0.9.2 | Same as H-9; `test_patching_an_assignee_onto_their_own_line_is_refused_too` |
| H-21 | Meeting minutes and form templates downloadable by every account, auditors included | 0.9.2 | Fixed. `MeetingMinuteViewSet.download` refuses auditors; both are on the denied list in `tests_auditor_surface.py` |
| H-22 | The signature covered only `manifest.json`; conclusions sat outside it | 0.9.3 | Fixed. `write_bundle` also signs `SHA256SUMS`; `attestations/verifier.py` checks both; `BundleSignatureCoverageTests`, `tests_release_095.py` |
| H-23 | One installation key signed every workspace's packages | 0.9.3 | Same as H-5 |
| H-24 | Sidebar showed the superuser's home workspace, not the active one | 0.9.2 | Fixed. `UserSerializer.get_active_workspace`, `Sidebar.jsx` |
| H-25 | A write refused with 403 had already been committed | 0.9.1 | Fixed. Same code as C-3; `test_a_refused_mixed_write_commits_nothing` |

### Medium

| ID | Finding | Fixed in | Status at 0.9.5ma |
|---|---|---|---|
| M-1 | Cross-workspace username oracle (DRF check workspace-pinned, constraint global) | 0.9.2 | Fixed. `UserWriteSerializer.validate_username`; the first fix was a no-op and was redone in 0.9.5f M-3; `CrossTenantUniquenessTests` |
| M-2 | A tenant administrator read every organisation's webhook delivery log | 0.9.2 | Fixed. `ChannelsView.get` returns `deliveries` to a superuser only; `test_the_channels_endpoint_and_the_test_message` (`notifications/tests_channels.py`) |
| M-3 | Changing a password or resetting MFA revoked nothing | 0.9.2 | Fixed. `end_all_sessions` (`accounts/session_views.py`) called from the serializers and `reset_mfa`; `accounts/tests_release_095.py` `test_setting_somebody_elses_password_revokes_their_refresh_tokens`. The Django admin half was not in force until 0.9.5mb: see 0.9.5f M-4. Access tokens: 0.9.5f M-4 |
| M-4 | A TOTP code was accepted repeatedly for up to 90 seconds | 0.9.4 | Fixed. Last accepted time step recorded on the device, claimed by a conditional UPDATE; `TotpReplayTests` |
| M-5 | SSO provisioning probed username uniqueness workspace-scoped | 0.9.2 | Fixed. `_unique_username` (`accounts/oidc.py`) runs unscoped |
| M-6 | XLSX importer trusted declared sizes, then decompressed unbounded | 0.9.2 | Fixed. `_bounded_read` in `governance/risk_import.py`; no test in the tree names it; a throwaway check confirmed the ceiling |
| M-7 | In-app signature verification trusted the key stored in the same row | 0.9.4 | Fixed. `signature_status` (`attestations/signing.py`) checks the registered key for that key id and organisation; `SignatureStatusTests` |
| M-8 | Unbounded XLSX column index allocated gigabytes | 0.9.2 | Fixed. `MAX_COLS` (512) in `governance/risk_import.py`; same check and same gap as M-6 |
| M-9 | Vendor column headings written to the matrix CSV without `csv_safe` | 0.9.2 | Fixed. `csv_safe` on the vendor-layout headings in `matrix_export` (`vendors/views.py`); `vendors/tests.py` covers the export, not a formula in a heading |
| M-10 | Switched-workspace choice survived a change of user | 0.9.2 | Fixed. `login()` calls `clearSession()`, which clears the workspace choice (`frontend/src/api/client.js`). Browser suite not re-run |
| M-11 | Sealing was check-then-act with no row lock | 0.9.4 | Fixed. `lock_open` (`select_for_update`) on seal, pin, unpin; `SealLockTests` |
| M-12 | Quarantine events from the sweep landed with no workspace | 0.9.2 | Fixed. `workspace_id=document.workspace_id` in `documents/monitor.py` |

### Low

| ID | Finding | Fixed in | Status at 0.9.5ma |
|---|---|---|---|
| L-1 | Every workspace's reminders went to one installation-wide address | 0.9.4 | Fixed. `compliance_inbox` (`notifications/tasks.py`) uses the workspace's own address; the installation setting remains the fallback; `ComplianceInboxTests` |
| L-2 | `TenantQuerySet._pin()` skipped the filter on a sliced queryset | 0.9.4 | Fixed. `tenancy.UnscopedRead` is raised instead; `SlicedQuerysetTests` |
| L-3 | Passkey enrolment needed no re-authentication | 0.9.4 | Fixed. `reauthenticated` (`accounts/reauth.py`) guards passkey enrolment; widened to the authenticator app in 0.9.5f H-1 |
| L-4 | Default `SSO_MFA_ASSERTIONS` accepted `amr` values that are not second factors | 0.9.4 | Fixed. `user` and `pin` are out of the default in `config/settings.py`; `SsoAssertionDefaultTests` |
| L-5 | Folder access map readable with only VIEW | 0.9.2 | Fixed. `FolderViewSet.permissions` needs manage, or the folders or view-all capability, or superuser |
| L-6 | Health endpoint disclosed the signing key's filesystem path | 0.9.2 | Fixed. `signing_state` (`config/health.py`) returns `"misconfigured"`, never the error text. No test names it |
| L-7 | Switching to the workspace slugged "default" landed in the home workspace | 0.9.2 | Fixed. `Account.jsx` always sends the slug. Browser suite not re-run |
| L-8 | Every page fetched a webfont from Google | 0.9.4 | Fixed. No third-party reference in `frontend/index.html` or `nginx.conf`; validator check 18 |
| L-9 | Backup codes single-use only in Python | 0.9.4 | Fixed. Conditional UPDATE in `verify_backup_code`; `BackupCodeClaimTests` |
| L-10 | Two concurrent questionnaire sends left two live links | 0.9.4 | Fixed. The vendor row is locked during the swap (`vendors/questionnaire.py`); `test_a_second_send_supersedes_the_first` covers the outcome, not the race |

---

## 0.9.5 review: source review of v0.9.5, closed in 0.9.5b

Independent source review of v0.9.5 (local `a96ff49`, publish `85e5f00`),
received 2026-09-12 and fixed 2026-09-15 in 0.9.5b. Every finding was checked
against the tree before it was accepted: 9 received, 9 verified, none
rejected; S-7 is real but reaches less far than reported and was re-scored.
Each fix has a test that fails against 0.9.5. Two more defects were found
while fixing and are listed as (a) and (b) below.

| ID | Sev | Finding | Status at 0.9.5ma |
|---|---|---|---|
| S-1 | High | Slack and Teams webhook URLs returned to every signed-in member, auditors included | Fixed. `WorkspaceSerializer` (`accounts/workspace_views.py`): URLs write-only, `*_configured` booleans, non-superusers get `PUBLIC_FIELDS` only (today that adds `can_switch`); `Account.jsx` sends a webhook only when typed; `WebhookSecrecyTests`, `tests_auditor_surface.py`, `e2e/tests/settings.spec.js` |
| S-2 | Med | Slack host check was a substring test, Teams had none, dispatcher followed redirects | Fixed. `config/outbound.py` (`check_shape`, `assert_safe_url`, `NoRedirect`, pinned connection), run by `validate_webhook_url` at save and `webhooks._post` before every send; host lists in settings; `config/tests_outbound.py`, `WebhookDestinationTests` |
| S-3 | Med | Webhook URLs stored in plaintext, admin skipped the serializer | Fixed. `EncryptedCharField(max_length=800, aad_from="id")` on both columns, migration `0011_encrypt_webhooks`, `Workspace.clean`; `WebhookAtRestTests` |
| S-4 | Med | Macro-enabled Office documents accepted as evidence | Fixed. `BLOCKED_EXTENSIONS` and `_holds_macros` in `documents/uploads.py` (opens `.docx`, `.xlsx`, `.pptx` and refuses macro parts); `documents/tests.py`. Scanning stays off by default (see Deferred and accepted) |
| S-5 | Med | Mailed questionnaire links fell back to the request `Origin` | Fixed. `public_base` (`vendors/questionnaire.py`) raises `LinkBaseUnset` off DEBUG without `PUBLIC_URL`; `QuestionnaireLinkBaseTests` |
| S-6 | Low to Med | SAML `Destination` and `Recipient` accepted when absent | Fixed. Both required in `accounts/saml.py`; `SAML_ACS_URL` and `OIDC_REDIRECT_URI` required only with SSO on, off DEBUG, and `DJANGO_ALLOWED_HOSTS=*` (`config/settings.py`); `tests_saml.py` |
| S-7 | Low | Sign-out could not see the refresh cookie | Fixed. `POST /api/auth/token/clear/` (`config/urls.py`) inside the cookie's path, used first by `client.js`; `SignOutTests` |
| S-8 | Low | Signing-key directory distinguished a real slug from a wrong one | Superseded by 0.9.5f L-2. The 400 for an unknown slug that fixed it is not today's behaviour: an unknown slug now answers 200 with an empty list, like an organisation that never signed (`SigningKeysView`). See 0.9.5f L-2 |
| S-9 | Info | Demo dataset seeded by default and advertised on the health endpoint | Fixed for the default: `SEED_DEMO_DATA` defaults to false in compose, `entrypoint.sh` and both installers (`--demo` and `-Demo` opt in). `demo_accounts` stays on the health payload (see Deferred and accepted) |
| (a) | n/a | Unnumbered: key rotation used a hand-written column list and would have stranded the new webhook columns | Fixed. `encrypted_columns` (`rotate_field_keys`) reads the model registry; `KeyRotationCoverageTests` |
| (b) | n/a | Unnumbered: carrier-grade NAT (`100.64.0.0/10`) read as public | Fixed. Explicit list in `config/outbound.py` (RFC 6598, 6890, 2544, NAT64); `config/tests_outbound.py` |

Rows (a) and (b) were unnumbered in the original and are lettered here.

---

## 0.9.5f review: source review of 0.9.5e, closed in 0.9.5f

Fourth independent review, of 0.9.5e, closed in 0.9.5f (the second half of H-3
in 0.9.5g). The reviewer opened fourteen findings against the claims the
repository makes about itself, and named what was checked and sound (the ORM
tenancy pin, the cookie prefixes, webhook secrecy, the auditor deny list, SAML
signature wrapping and replay, OIDC PKCE, TOTP counter spending, the passkey
clone detector, the preview bounds, the X-Accel path). All fourteen were real
and fixed, each with a test that fails on 0.9.5e. Tests are in
`accounts/tests_review_095f.py` unless noted.

| ID | Sev | Finding | Status at 0.9.5ma |
|---|---|---|---|
| H-1 | High | A hijacked session could enrol its own authenticator | Fixed. `accounts/reauth.py` guards `MfaSetupView`, `MfaVerifyView`, `MfaDisableView`, `MfaBackupCodesView` and passkey enrolment and removal; a first enrolment with no usable password and no factor stays open. `ReauthOnEveryFactorChangeTests` |
| H-2 | High | A self-edited email decided who single sign-on linked to | Fixed. `email` removed from `ProfileUpdateSerializer`; `UserWriteSerializer.validate_email` refuses a duplicate within the workspace. `SelfServiceEmailTests` |
| H-3 | High | The published image booted with DEBUG on | Fixed. `backend/Dockerfile` pins `DJANGO_DEBUG=false` and `BEHIND_TLS=false`; validator refuses a Dockerfile without the first; both CI workflows boot a container and fail unless the banner says `DEBUG=off`, `/api/` is not the browsable API, and the health check returns 200 |
| M-1 | Med | An issued auditor could read the Jira backlog (action replaced viewset permissions) | Fixed. `JiraBoardViewSet.issues` declares no `permission_classes`; `accounts/tests_auditor_surface.py` walks `get_extra_actions()` on every viewset |
| M-2 | Med | Legacy Office (`.doc`, `.xls`, `.ppt`, `.rtf`) still accepted | Fixed. `_is_ole2` signature check, legacy extensions blocked, packaged OLE objects in OOXML refused, macro scan reads every zip entry (`documents/uploads.py`); `documents/tests.py` `test_legacy_office_is_refused_by_name_and_by_shape` |
| M-3 | Med | The cross-tenant username check was a no-op | Fixed. Queryset built inside `unscoped()` in `UserWriteSerializer.validate_username`; `CrossTenantUniquenessTests` |
| M-4 | Med | A reset left the access token alive | Fixed. `User.sessions_valid_from` stamped by `end_all_sessions`, enforced by `_refuse_if_superseded` (`accounts/cookie_auth.py`); signing out does not stamp. `AccessTokenEpochTests`. The admin hook this fix added, in `CustomUserAdmin.save_model`, never ran (the admin sets a password on its own page, which does not call it), so a password set in the Django admin ended no session until 0.9.5mb moved it to `user_change_password`; `AdminPasswordPageTests` in `accounts/tests_review_095mb.py` |
| M-5 | Med | Signing in was not CSRF-protected in cookie mode | Fixed. `csrf_required` (`accounts/cookie_auth.py`) on token, refresh and OIDC redeem; `/api/auth/config/` seeds the token. `LoginCsrfTests` |
| M-6 | Med | An SSO account could not remove a factor | Fixed. `reauthenticated` accepts a backup code; `test_an_sso_account_disables_with_a_backup_code` |
| M-7 | Med | A build could bake a developer's keys into the image | Fixed. `backend/.dockerignore` lists `.field-encryption-key`, `.package-signing-key`, `*.pem`, `*.key`; validator check enforces it |
| L-1 | Low | SAML bearer confirmation with no expiry | Fixed. `NotOnOrAfter` required in `accounts/saml.py`; `test_a_confirmation_with_no_expiry_confirms_nothing` |
| L-2 | Low | Published-keys route still distinguished slugs | Fixed, narrowed and not closed. `SigningKeysView` resolves the single-tenant case to that workspace and answers an unknown slug like an organisation with no key; `SigningKeyDirectoryTests` in `attestations/tests_release_095.py`. An organisation that has published a key still answers differently (see Deferred and accepted) |
| L-3 | Low | Boot banner contradicted the boot | Fixed. `backend/entrypoint.sh` reads `DJANGO_DEBUG` and `SEED_DEMO_DATA` with off defaults |
| L-4 | Low | nginx overwrote the scheme | Fixed. `map $http_x_forwarded_proto $forwarded_proto` in `frontend/nginx.conf`, `$scheme` as fallback |
| (a) | n/a | `.env` written mode 600 by the POSIX installer | Fixed. `chmod 600 .env` in `install.sh`; `install.ps1` states it sets no ACL |
| (b) | n/a | `ip_is_public` unwraps IPv4-mapped IPv6 addresses | Fixed. `config/outbound.py` |
| (c) | n/a | OIDC client outbound requests go through `config.outbound` | Fixed. `accounts/oidc.py` uses `outbound.assert_safe_url` and `outbound.opener` |

Rows (a) to (c) are the three items the review raised in passing. They were
unnumbered in the original and are lettered here. The follow-up to H-3
(the redirect found by publishing the fix, 0.9.5g) is part of the H-3 row, not
a separate finding.

---

## 0.9.5h review: source review of 0.9.5g, closed in 0.9.5h

Fifth independent review, of 0.9.5g, closed in 0.9.5h: fourteen findings (six
Medium, eight Low, no High). The reviewer also re-read all fourteen findings
of 0.9.5f as claims and confirmed each still held. Thirteen are fixed, each
with a test that fails on 0.9.5g; L-8 is deferred. The review names the shape
of the set: a rule applied in one place and not in the place beside it. Tests
are in `accounts/tests_review_095h.py` except M-2 (`attestations/tests_pbc.py`),
L-1 (`attestations/tests_review_fixes.py`), L-5 (`documents/tests.py`), L-6
(`vendors/tests_questionnaire.py`); L-3 is a shell script.

| ID | Sev | Finding | Status at 0.9.5ma |
|---|---|---|---|
| M-1 | Med | Login minted a refresh token before the second factor | Fixed. `MFATokenObtainPairSerializer` authenticates through the grandparent and mints in `_issue()` after the factor passes; `LoginMintsAfterTheFactorTests` |
| M-2 | Med | An issued auditor could walk the staff directory through the PBC `assignee` field | Fixed. `PbcRequestSerializer` empties the `assignee` queryset for an external auditor, so a real and an unknown id both answer 400; `test_a_real_pk_and_an_unknown_one_look_the_same` |
| M-3 | Med | An auditor role could hold capabilities, and they worked | Fixed. `User._cap` returns False for an external auditor; `RoleSerializer.validate` refuses to introduce the combination and does not strip stored flags; `AuditorRoleHoldsNoCapabilitiesTests` |
| M-4 | Med | Production checklist collapsed every throttle into one bucket | Fixed. INSTALL.md production section and `.env.example` explain `NUM_PROXIES`; settings warn at boot when `BEHIND_TLS` is on and `NUM_PROXIES` is unset; `ThrottleDepthTests` |
| M-5 | Med | `fec0::/10` and IP literals under a proxy treated as public | Fixed. `fec0::/10` listed in `config/outbound.py`; `assert_safe_url` checks a literal even when a proxy applies; `OutboundAddressTests` |
| M-6 | Med | The server believed the client about https | Fixed. `SECURE_PROXY_SSL_HEADER` set only when `BEHIND_TLS` is on (`config/settings.py`); nginx map unchanged; `ForwardedProtoTests` |
| L-1 | Low | A sealed package published every live grant to each grantee | Fixed. `PackageGrantViewSet.get_queryset` filters a non-assembler to their own row; `GrantListDisclosureTests` |
| L-2 | Low | `POST /api/auth/token/clear/` had no CSRF check | Fixed. `SessionClearView` calls `csrf_required`; `SignOutCsrfTests` |
| L-3 | Low | `scripts/backup.sh` wrote `secrets.tgz` at mode 644 | Fixed, and the first fix was itself redone in 0.9.5i L-2. `umask 077`, mode set inside the container, directory 700 |
| L-4 | Low | Moving the Jira base URL to another host carried the saved token across | Fixed. `JiraConfigSerializer.update` clears the token and disables the integration on a host change (`integrations/serializers.py`); no test in the tree covers it; a throwaway check confirmed it |
| L-5 | Low | Document writes took the owner short-circuit before the auditor check | Fixed. `DocumentAccessPermission` refuses an external auditor first (`documents/permissions.py`); `AuditorWriteTests` |
| L-6 | Low | A dead questionnaire link still returned names, sender, address and message | Fixed. `public_state` (`vendors/questionnaire.py`); `DeadLinkDisclosureTests`. Timestamps removed by 0.9.5i L-3 |
| L-7 | Low | `csv_safe` judged the raw first character | Fixed. The stripped value decides (`config/csvsafe.py`); `CsvFormulaTests` |
| L-8 | Low | A passkey cannot be used as proof when changing a factor | Deferred; see below |

---

## 0.9.5i review: source review of 0.9.5h, closed in 0.9.5i

Sixth independent review, of 0.9.5h, closed in 0.9.5i. Three Low findings, two
of them defects in fixes 0.9.5h shipped the same day; the reviewer re-read the
fixes rather than the code they replaced. Each has a test. Tests are in
`accounts/tests_review_095i.py`.

| ID | Sev | Finding | Status at 0.9.5ma |
|---|---|---|---|
| L-1 | Low | The assignee oracle was closed on write and open on the filter | Fixed. `person()` in `config/personfilters.py` filters by number for `assignee` (`attestations/pbc_views.py`), `owner` (`documents/views.py`) and `user` (`audit/views.py`); `FilterOracleTests`; `EveryAuditorReadableFilterTests` walks every collection an auditor can read and refuses a filter that validates a person |
| L-2 | Low | The file mode 0.9.5h set could not take | Fixed. `scripts/backup.sh` sets `umask 077`, the archive and `chmod 600` inside the container; the validator refuses a backup script that hides a `chmod` failure or does not set the mode in the container |
| L-3 | Low | The dead-link payload was wider than the changelog sentence | Fixed. `public_state` returns state, empty questions and empty answers for a link that is not open; `DeadQuestionnaireStateTests` |

---

## 0.9.5oc review: source review of 0.9.5ob, closed in 0.9.5oc

Seventh independent review, of 0.9.5ob, closed in 0.9.5oc. Seventy findings in
eight areas (authentication, files, sealed packages, tenancy, the programme,
background jobs and dates, the SPA, operations): 62 fixed, 56 with a test or a
check and 6 with none; 6 not defects as reported, with the reason; 2 deferred,
below. Two findings are the same defect seen twice and keep both identifiers
(WEB-01 is AUTH-01, ROB-01 is TEN-01). Tests are in each app's
`tests_review_095oc*.py`, `attestations/tests_seals_095oc.py`,
`compliance/tests_responsibility_095oc.py` and the new specs in `e2e/tests/`.

| ID | Sev | Finding | Status at 0.9.5oc |
|---|---|---|---|
| AUTH-01 | Med | cookie-mode cold load never renews (= WEB-01) | Fixed; `accounts.tests_review_095oc_sessions.CookieModeRenewalTests` |
| AUTH-02 | High | SimpleJWT outstands the rotated token | Not a defect as reported: SimpleJWT 5.5.1 calls refresh.outstand() after set_iat(), so the rotated token has an OutstandingToken row and _blacklist_all revokes it. |
| AUTH-03 | Med | SAML assertion replay for 180 s after NotOnOrAfter (replay row expires with the assertion, acceptance allows the skew) | Fixed; `accounts.tests_saml.SamlFlowTests.test_an_assertion_cannot_be_replayed_inside_the_clock_skew_after_it_expires` |
| AUTH-04 | Low | passkey counter check is read then write | Fixed; `accounts.tests_review_095oc_demo_and_admins.PasskeyCounterRaceTests` |
| FIL-01 | Med | folder ownership inconsistency | Fixed; `documents.tests_review_095oc_folders_and_scans.FolderOwnershipTests` |
| FIL-02 | Low | hidden ancestor's name in `path` | Fixed; `documents.tests_review_095oc_folders_and_scans.FolderPathVisibilityTests` |
| FIL-03 | Med | re-scan skips versions, templates, minutes | Fixed; `documents.tests_review_095oc_folders_and_scans.ScanVersionsAndTemplatesTests` |
| FIL-04 | Med | re-scan saves a stale verdict | Fixed; `documents.tests_review_095oc_folders_and_scans.StaleVerdictTests` |
| FIL-05 | Low | xlsx preview column letters | Fixed; `documents.tests_review_095oc.PreviewColumnReferenceTests` |
| FIL-06 | Low | public questionnaire draft writes no audit row | Fixed; `vendors.tests_review_095oc.QuestionnaireDraftAuditTests` |
| FIL-07 | Low | attach-assessment id oracle | Fixed; `vendors.tests_review_095oc.HiddenReportIdTests` |
| FIL-08 | Low | over-deep folder chain | Fixed; `documents.tests_review_095oc.FolderDepthTests` |
| OPS-01 | Med | install.sh --reset prefix test on an unresolved path | Fixed; no automated test (`install.sh` has no test harness; checked by hand) |
| OPS-02 | Med | worker and beat load the whole .env | Fixed; `tools/validate.py` check 16 |
| OPS-03 | Med | restore is not transactional | Fixed; the compose job in `.github/workflows/ci.yml` (a restore whose dump the server rejects) |
| OPS-04 | Low | beat healthcheck is `kill -0` | Fixed; the compose job waits for the scheduler's healthcheck |
| OPS-05 | Low | loopback API port trusts a client X-Forwarded-For | Deferred, see below |
| OPS-06 | Low | scanner warning only for the string `true` | Fixed; `accounts.tests_review_095oc.ScannerBootWarningTests` |
| OPS-07 | Med | release workflow actions pinned by tag | Fixed; `tools/validate.py` check 10 |
| PRG-01 | High | DELETE framework destroys the library | Fixed; `compliance.tests_review_095oc.FrameworkWriteTests` |
| PRG-02 | Med | PATCH key forks the library at next boot | Fixed; `compliance.tests_review_095oc.FrameworkWriteTests` |
| PRG-03 | Med | stale item save overwrites a concurrent decision | Fixed; `governance.tests_review_095oc.StaleItemSaveTests` |
| PRG-04 | Med | access review can deactivate the last administrator | Fixed; `governance.tests_review_095oc.LastAdministratorTests` |
| PRG-05 | Med | risk import picks one of two same-named users silently | Fixed; `governance.tests_review_095oc.RiskImportTests.test_two_people_with_one_name_are_not_picked_between` |
| PRG-06 | Med | `%m/%d/%Y` before `%d/%m/%Y` (tidy list) | Fixed; `governance.tests_review_095oc.RiskImportTests.test_a_date_valid_in_both_orders_is_reported` |
| PRG-07 | Low | non-UTF-8 CSV imported with U+FFFD | Fixed; `governance.tests_review_095oc.RiskImportTests` |
| PRG-08 | Low | see above | Not a defect as reported: DRF 3.18 OrderingFilter ignores a non-column ordering field: all seven URLs answer 200 (reproduced). |
| PRG-09 | Med | multi-day event dropped when its start leaves the grid (tidy list) | Fixed; `calendar_app.tests_review_095oc.FeedWindowTests` |
| PRG-10 | Low | xlsx import reads the first sheet file by name | Fixed; `governance.tests_review_095oc.RiskImportTests` |
| PRG-11 | Low | two Accountable parties by a race | Fixed; `compliance.tests_responsibility_095oc.SingleAccountableTests` |
| ROB-01 | High | = TEN-01 | Not a defect as reported: Same bug as TEN-01. |
| ROB-02 | High | review scan claim ignores the review date | Fixed; `notifications.tests_review_095oc.ReviewScanRaceTests` |
| ROB-03 | Med | PBC and bridge-letter claims, same shape | Fixed; `attestations.tests_review_095oc.PbcScanRaceTests` |
| ROB-04 | Med | UTC `.date()` vs `localdate()` when TIME_ZONE is not UTC | Fixed; `notifications.tests_review_095oc.LocalCalendarDayTests` |
| ROB-05 | Med | new_version and mark_reviewed read-modify-write | Fixed; `documents.tests_review_095oc_folders_and_scans.VersioningAndReviewTests` |
| ROB-06 | Med | weekly digest skipped if Monday's run is missed | Fixed; `notifications.tests_review_095oc.WeeklyDigestCatchUpTests` |
| ROB-07 | Med | lists scale with the library | Fixed; `documents.tests_review_095oc_folders_and_scans.ListCostTests` |
| ROB-08 | Low | the row is loaded after the ping; no race window | Not a defect as reported: monitor.probe pings first and loads the status row after, so the described race (load, 3 s ping, save) has no window. |
| ROB-09 | Low | end_all_sessions floors to the second | Deferred, see below |
| ROB-10 | Low | annual is 365 days | Fixed; `vendors.tests_review_095oc.VendorCadenceCalendarTests` |
| ROB-11 | Low | matrix_save accepts `true` and 12.9 as control ids | Fixed; `vendors.tests_review_095oc.MatrixControlIdTests` |
| ROB-12 | Low | two simultaneous imports duplicate a title | Fixed; `governance.tests_review_095oc.RiskImportTests.test_an_import_skips_a_title_that_landed_while_it_waited_for_the_lock` |
| SEA-01 | High | verifier accepts a substituted sums key | Fixed; `attestations.tests_seals_095oc.SubstitutedSumsKeyTests` |
| SEA-02 | High | reused slug inherits the old key | Fixed; `attestations.tests_seals_095oc.ReusedSlugTests` |
| SEA-03 | Med | withdrawn package still takes edits | Fixed; `attestations.tests_review_095oc.WithdrawnPackageTests` |
| SEA-04 | Med | reminder claim ignores the date | Fixed; `notifications.tests_review_095oc.ReviewScanRaceTests` |
| SEA-05 | Med | cannot reissue or extend a grant | Fixed; `attestations.tests_seals_095oc.ReissueGrantTests` |
| SEA-06 | Low | signing-keys answers differ for a real slug | Fixed; `attestations.tests_seals_095oc.UnsealedKeyDirectoryTests` |
| SEA-07 | Low | grantee sees name and status of a draft successor | Fixed; `attestations.tests_seals_095oc.SuccessorDisclosureTests` |
| SEA-08 | Low | first two concurrent seals can 500 | Not a defect as reported: Django's get_or_create already handles this: when the insert hits the unique key_id it re-reads by the lookup (public_key) and returns the row the winner committed (django/db/models/query.py get_or_create), so the loser... |
| SEA-09 | Low | standalone verifier follows symlinks | Fixed; `attestations.tests_seals_095oc.SymlinkTests` |
| TEN-01 | High | remove_demo_data (= ROB-01) | Fixed; `accounts.tests_review_095oc_demo_and_admins.RemoveDemoDataRealRowsTests` |
| TEN-02 | Med | session cookie plus X-Workspace gives 401 | Fixed; `accounts.tests_review_095oc_sessions.AdminSessionDoesNotPinTheTokenUserTests` |
| TEN-03 | Med | Django admin can archive Default or rename its slug | Fixed; `accounts.tests_review_095oc_demo_and_admins.WorkspaceAdminDefaultRulesTests` |
| TEN-04 | Med | padded body keeps field names out of the audit row | Fixed; `audit.tests_review_095oc.PaddedBodyFieldNamesTests` |
| TEN-05 | Med | bootstrap_demo on a second workspace collides on username | Fixed; `accounts.tests_review_095oc_demo_and_admins.BootstrapDemoSecondWorkspaceTests` |
| TEN-06 | Low | two administrators can demote each other at once | Fixed; `accounts.tests_review_095oc_demo_and_admins.LastAdministratorLockTests` |
| WEB-01 | Med | = AUTH-01 | Not a defect as reported: Same finding as AUTH-01 seen from the SPA side; fixed there. |
| WEB-02 | Med | header-mode sign-out with an expired access token does not revoke | Fixed; `e2e/tests/auth-client.spec.js` |
| WEB-03 | Med | SSO keeps the previous superuser's workspace | Fixed; `e2e/tests/auth-client.spec.js` |
| WEB-04 | Med | failed password on /login clears the other tab's session | Fixed; `e2e/tests/auth-client.spec.js` |
| WEB-05 | Med | one tab's failed refresh signs every tab out | Fixed; `e2e/tests/auth-client.spec.js` |
| WEB-06 | Med | switcher lists 50 organisations | Fixed; `e2e/tests/account-lookup.spec.js` |
| WEB-07 | Med | dashboard spinner never ends when /users/me/ fails | Fixed; `e2e/tests/account-lookup.spec.js` |
| WEB-08 | Low | last-tested max uses the UTC date | Fixed; no automated test (a front-end change no spec reaches) |
| WEB-09 | Low | blob URL revoked in the same turn | Fixed; no automated test (a front-end change no spec reaches) |
| WEB-10 | Low | fetchAll stops at 2,500 rows silently | Fixed; `e2e/tests/auth-client.spec.js` |
| WEB-11 | Low | instants shown as the UTC calendar day | Fixed; no automated test (a front-end change no spec reaches) |
| WEB-12 | Low | DocumentViewer has no Tab trap | Fixed; no automated test (a front-end change no spec reaches) |
| WEB-13 | Med | a failed document list looks like an empty library | Fixed; no automated test (a front-end change no spec reaches) |

---

## 0.9.5oj review: engineering review of 0.9.5oi, closed in 0.9.5oj

Engineering review of 0.9.5oi (5c76f09), dated 2026-12-06, closed in 0.9.5oj.
Five findings in the sealed packages and the vendor questionnaire, all rated
P2: four fixed as reported, one (F1) fixed in part, for the reason under
"Deferred and accepted". The review read the source and ran the validator and
two test modules; it did not run concurrent requests. Each fix has a test that
fails on 0.9.5oi. Tests are in `attestations/tests.py`
(`DisclosureBoundaryTests`), `attestations/tests_rollforward.py` and
`vendors/tests_questionnaire.py` (`LateWriteTests`).

| ID | Sev | Finding | Status at 0.9.5oj |
|---|---|---|---|
| F1 | P2 | Predecessor metadata bypasses package visibility | Fixed in part. A package carries `prior_package_readable`, and the Packages page offers neither a link nor a comparison the API would refuse. The predecessor's id and name stay in the response: the sealed manifest the same reader downloads carries both. `test_a_grantee_of_the_successor_is_offered_no_link_or_comparison_it_cannot_open` |
| F2 | P2 | Skipped evidence identifies restricted documents | Fixed. `add_controls` and `roll_forward` report `{control, reason}` for each skipped document, never its name, and the notice names controls. `test_pinning_requires_visibility_and_is_not_launderable` |
| F3 | P2 | A removed control's prior exception disappears from the summary | Fixed. `rollforward.diff` counts every prior control with an exception, once, and the dropped ones apart (`prior_exceptions_dropped`). `test_a_control_dropped_this_year_keeps_its_prior_exception_in_the_count` |
| F4 | P2 | A late draft save can overwrite the invitation's submitted answers | Fixed. `save_draft` rereads the invitation under the row lock `submit` takes and refuses a link that has closed. `LateWriteTests` |
| F5 | P2 | Revocation and submission can both record success | Fixed. `revoke` decides under the same lock, is refused once the vendor has submitted, and records a withdrawal only when it withdrew the link. `LateWriteTests` |

F4 and F5 are tested by replaying the losing request from the row as it read
it before the other request committed, on SQLite and PostgreSQL, and by
checking that both writes take the row lock (PostgreSQL only, in CI). Two
requests were not run against each other.

---

## 0.9.5ol review: source review of 0.9.5ok, closed in 0.9.5ol

Source review of 0.9.5ok (cdb59a9), dated 2026-12-24, closed in 0.9.5ol. It was
run by the maintainer with four automated reviewers, so it is counted as
internal: one read accounts, configuration, the audit trail, governance,
integrations and the installers (A), one the packages, documents, controls,
vendors and notifications (B), one the web application (C), and one went
through the whole product for security alone (S). They reported 76 defects:
2 high, 23 medium, 51 low. 65 are fixed, 9 fixed in part and 2 left as they
are, for the reasons under "Deferred and accepted".

The reviewers read the source and ran existing tests only, so each finding
arrived as a trace through the code. Fixing them is what tested them: each
backend fix that changes behaviour has a test, in the app's
`tests_review_095ol.py`, that fails on 0.9.5ok. The web application's fixes
were checked by reading and by the browser suite, which gained a test for C1
and three tightened ones; the others have no test of their own. A9 was not
run under Docker, and A10 and B16 were tested by replaying the losing request
from a copy of the row read before the other committed, not by running two
requests against each other.

Fifteen of the findings were an earlier fix applied in one place and not the
place beside it: S1 (0.9.0 H-11), S2 (0.9.5f M-4), S3 and S5 (0.9.5f H-1), S8
(0.9.5oc FIL-03), S9 (0.9.5oc FIL-07), S10 and S11 (0.9.5 S-1), S12 and S13
(0.9.5h M-2, 0.9.0 H-9), A2 (0.2.0 C-06), A3 (0.9.5oc AUTH-01), A11 (0.9.5oc
OPS-06), B21 (0.9.5oc SEA-06), C7 (0.9.5oc WEB-11) and C18 (0.9.5oc WEB-10).

| ID | Sev | Finding | Status at 0.9.5ol |
|---|---|---|---|
| S1 | medium | Naming a folder's owner on create took only edit access, which made edit into manage | Fixed |
| S2 | medium | A password changed on the admin's own page, or with `changepassword`, ended no session and left no entry | Fixed |
| S3 | medium | The current-password check on `change_password` had no limit on attempts | Fixed |
| S4 | low | A workspace administrator could take over a staff account that signs in to the Django admin | Fixed |
| S5 | low | An administrator could set their own password and reset their own two-factor with no proof | Fixed |
| S6 | low | The audit entry of a write named whatever keys the request carried | Fixed |
| S7 | low | Anonymous callers could write audit entries, with their own text on a failed single sign-on | Fixed. The questionnaire's draft saves write one entry an hour at most |
| S8 | low | Files on meeting minutes were never re-scanned or checked for quarantine | Fixed (governance migration 0005) |
| S9 | low | A hidden id answered differently from a missing one on four filters and four writes | Fixed |
| S10 | low | The Teams card did not escape Markdown | Fixed |
| S11 | low | The Workspace admin form showed the webhook URLs in clear | Fixed |
| S12 | low | An auditor could clear the assignee of a request they raised | Fixed |
| S13 | low | The feed and the reminder kept reaching an auditor assignee after their grant ended | Fixed |
| S14 | low | Runnable Windows file types were missing from the refused list, and a renamed macro part passed | Fixed |
| S15 | low | The post sign-in path accepted control characters; only a dependency stopped the redirect | Fixed |
| A1 | medium | The installers could offer the demo data to a kept database | Fixed |
| A2 | medium | A workspace whose derived slug was taken answered 500 | Fixed |
| A3 | medium | A refresh for a deleted account answered 500, which the client read as the server being down | Fixed |
| A4 | medium | Re-linking an identity stored with a trailing slash added a second record | Fixed |
| A5 | low | Sign-out answered 401 and cleared nothing when the access cookie was refused | Fixed |
| A6 | low | A one-time code sent as a JSON number answered 500 | Fixed |
| A7 | low | A long digit string or an unreadable member in a risk import answered 500 | Fixed |
| A8 | low | `LastAdministratorLockTests` could not fail | Fixed |
| A9 | low | `restore.sh` could recreate a changed container before recording what was running | Fixed (not run under Docker) |
| A10 | low | A token rotation in flight could outlive `end_all_sessions` | Fixed (both now hold the account's row; two requests were not run against each other) |
| A11 | low | `SEED_DEMO_DATA=True` was read as off, and a folder tree failure was always reported as one cause | Fixed |
| A12 | low | `NUM_PROXIES` blank gave a traceback; a blank boolean reads as off whatever its default | Fixed in part. `NUM_PROXIES` fixed; blank booleans are under "Deferred and accepted" |
| A13 | low | `install.ps1 -Reset` reported a clean slate when a delete had failed | Fixed |
| A14 | low | Nothing pruned the session rows single sign-on creates | Fixed |
| A15 | low | The user list, the access review snapshot and its list ran queries per row | Fixed in part. The user list is fixed; the two access review counts remain |
| A16 | low | The access review does not list administrators who work across workspaces | Left as it is, see "Deferred and accepted" |
| A17 | low | The demo package was stored as manifest version 1 while its manifest says 4 | Fixed |
| A18 | low | Two checks were weaker than their names | Fixed in part. The CI step now checks that the demo loaded; the settings test is still a text match |
| A19 | low | Where hard links fail, two processes could end with different keys | Fixed |
| A20 | low | Demo removal deleted files inside its transaction | Fixed |
| B1 | high | Deleting a document or a folder above it took evidence out of sealed packages | Fixed |
| B2 | medium | A draft package could be withdrawn | Fixed |
| B3 | medium | Any edit to a never-reviewed document reset its review date | Fixed |
| B4 | medium | A dismissed notification never returned | Fixed |
| B5 | medium | A spreadsheet with sheets addressed from the package root previewed as empty | Fixed |
| B6 | medium | A title with a dot in it had no preview | Fixed |
| B7 | medium | A questionnaire the vendor submitted counted as assurance before anyone read it | Left as it was at 0.9.5ol, where `assurance` counted such questionnaires apart as `unread`. Fixed in 0.9.5om |
| B8 | medium | Export and seal do all their file work inside the request | Fixed in part. Evidence already compressed is stored, not deflated again; the work is still done in the request |
| B9 | medium | A matrix file naming a control twice saved the second line over the first | Fixed |
| B10 | low | The matrix export ignored the screen's framework and the layout's own | Fixed |
| B11 | medium | Listing package controls ran a query per evidence row | Fixed |
| B12 | low | The notification feed ran a count per vendor, series and open review | Fixed in part. Vendors and series are grouped; the open review count remains |
| B13 | low | A bridge letter with no end date did not close the gap | Fixed |
| B14 | low | The bundle README's "Not tested" count read one conclusion only | Fixed |
| B15 | low | Three malformed files gave 500 from the preview | Fixed |
| B16 | low | A response or a conclusion saved the whole row from a copy read before the lock | Fixed |
| B17 | low | From a command, a webhook was sent by a thread the process did not wait for | Fixed |
| B18 | low | "Meeting cadence behind" fired on 1 January for every series | Fixed |
| B19 | low | A PATCH of one assessment date was not checked against the other | Fixed |
| B20 | low | Scan fields were editable in the admin on versions and templates, and a version could be deleted there | Fixed |
| B21 | low | Key rotation registered a key for workspaces that never sealed | Fixed |
| B22 | low | Two tests could not fail for what they name | Fixed |
| B23 | low | The matrix import took row 1 as the headings and matched short hints inside words | Fixed |
| C1 | high | The vendor edit form survived a change of vendor and saved onto the other one | Fixed |
| C2 | medium | Two date fields saved on every change, so a typed year saved the year 2 | Fixed |
| C3 | medium | A tab did not notice another tab changing workspace or account | Fixed |
| C4 | medium | A file chosen for one meeting series was attached under another | Fixed |
| C5 | medium | A reload after a slow save used the selection the save began with | Fixed |
| C6 | medium | "Load more" on the audit log repeated entries | Fixed |
| C7 | medium | Moments were shown as the server's calendar day outside the Vendors page | Fixed |
| C8 | medium | Every PDF page was kept drawn at full resolution | Fixed (memory not measured) |
| C9 | low | "Compute digest" could label another document | Fixed |
| C10 | low | Closing the viewer early leaked the file's object URL | Fixed |
| C11 | low | Unsaved vendor work was dropped on a tab or vendor switch | Fixed in part. The matrix asks first; questionnaire answers typed on the organisation's side do not |
| C12 | low | A decision clicked straight after typing a note was ignored | Fixed in part at 0.9.5ol (the access review). A control's status and owner selects, which waited out a save, were fixed in 0.9.5om |
| C13 | low | Ctrl+K opened search over a dialog and one Escape closed both | Fixed |
| C14 | low | The Jira form kept the typed address after a save | Fixed |
| C15 | low | Hovering an invalid field lost its error border (0.9.5ok) | Fixed |
| C16 | low | Five browser tests could not fail or hid errors | Fixed in part. Three tightened; the error watch still covers one page per test, and motion is still reduced in every spec |
| C17 | low | Selecting a risk scrolled smoothly whatever the motion setting | Fixed |
| C18 | low | Each row action reloaded the whole user list, and most lists do not say when they are cut short | Fixed in part. The row is refreshed in place; the cut-short notice is still on two screens only |

Five existing tests asserted the behaviour a fix changed, and were changed
with it: two in `audit/tests_review_095oc.py` (a padded body is now counted,
not listed), one each in `compliance/tests.py` and `attestations/tests.py` (a
hidden document is now a 400, not a 403) and one in
`notifications/tests_channels.py` (a dismissal is stored with its
occurrence).

## 0.9.5om review: release review of 0.9.5ol, closed in 0.9.5om

Release review of core 0.9.5ol (6f7b8b2) and of Pro and Enterprise 1.9.9a,
dated 2026-12-27, closed in 0.9.5om and 1.9.9b. It reported ten findings, R1
to R10, rated P1 (hold the rollout), P2 and P3, and named three known items
to keep in view: B7, U11 and Q20. It read the source, checked the release's
CI run, ran targeted tests and eight diagnostic examples on SQLite; R4 was
run in Chromium and R9 and R10 were traced in source.

All ten findings were reproduced before they were fixed. Each backend fix in
the core that changes behaviour has a test, in the app's
`tests_review_095om*.py`; the lock changes also have two-connection tests
that run on PostgreSQL. Fixes in Pro and Enterprise are recorded in that
product's changelog.

| ID | Sev | Finding | Status at 0.9.5om |
|---|---|---|---|
| R1 | P1 | A deletion in progress could take a pinned document out of a package sealed at the same moment | Fixed. Sealing, deletes, moves, the Django admin and demo removal share one lock order (`attestations/locking.py`); Pro 1.9.9b moves its own writers to it. A package that already lost a pin is not repaired |
| R2 | P1 | Renaming a SCIM group of equal rank left an obsolete role assigned (Enterprise) | Fixed in 1.9.9b. 0.9.5om also makes user edits decide from the current record, which provisioning relies on. A role left wrong earlier is corrected when its group next changes |
| R3 | P2 | A draft questionnaire answer saved from a second tab erased an earlier edit (Pro and Enterprise) | Fixed in 1.9.9b |
| R4 | P2 | A partly typed date was saved as a deliberate clear | Fixed. The date fields send only a whole date or a full clear; `e2e/tests/date-input.spec.js` and `date-input-layout.spec.js` run in Chromium and Firefox. Pro's screens in 1.9.9b |
| R5 | P2 | Withdrawn audit requests counted as open work (Enterprise) | Fixed. One rule for a request that is still work (`attestations/actionable.py`), used by the core's counts and, in 1.9.9b, by the portfolio, queue and business units |
| R6 | P2 | Queue limits could hide overdue tests and undated requests (Enterprise) | Fixed in 1.9.9b |
| R7 | P2 | Forty dismissals could leave a falsely empty feed | Fixed. Dismissed notices are left out before the feed is cut |
| R8 | P2 | Dismissing an old notice suppressed a newer occurrence | Fixed. A notice and its dismissal carry an id for the occurrence |
| R9 | P2 | The client portfolio could show readiness moving the wrong way (Enterprise) | Fixed in 1.9.9b |
| R10 | P3 | A comparison across a gap in history was labelled a one-month change | Fixed. The two months are sent and named (`analytics/snapshots.py`, `e2e/tests/readiness-change.spec.js`) |
| B7 | medium | A questionnaire the vendor submitted counted as assurance before anyone read it (0.9.5ol review) | Fixed. Only a reviewed answer is assurance (`vendors/models.py`, `vendors/tests_review_095om_assurance.py`); 1.9.9b applies the same rule |
| U11 | low | The Conformy panel add-on's connection form could lose what was typed | Fixed in the Conformy panel add-on 1.0.4, released with Pro 1.9.9b |
| Q20 | low | A scanner CSV with one very long cell was refused whole (Pro and Enterprise) | Fixed in 1.9.9b |

The release review also asked for an explicit decision on one disclosure it
had seen recorded before: a sealed manifest keeps its predecessor's name and
id even for a reader who cannot open it. It is kept; see "Deferred and
accepted".

### The code review that followed

The whole product was then reviewed again by area, and what was found was
fixed before release. The core areas:

| Area | What was found | Status at 0.9.5om |
|---|---|---|
| Accounts, configuration, audit, integrations, calendar, analytics, compliance | Saves of whole records undoing other changes; demo accounts keeping sessions across a revival; two query paths without the workspace filter; key rotation overwriting a newer secret; audit entries that could abort a transaction; server errors on unusual input; the Django admin's user and role pages, which took no administrator lock and did not apply the last-administrator rule | Fixed, apart from the items listed under "Deferred and accepted" |
| Audit packages, documents, notifications, vendors, governance | Saves of whole records undoing a new version, a quarantine or a move; issue, attach and auditor writes racing a withdrawal or an accept; access review completion acting on decisions other than those shown | Fixed |
| Web application | Saves finishing after the person had moved on; fields that disabled each other while saving; focus lost after a delete; stale pages after a workspace switch | Fixed |

Pro and Enterprise were reviewed in the same round; their fixes are listed in
that product's changelog.

---

## Deferred and accepted

Every finding that is not fixed, and every decision the reviews name as
leaving something as it is. Status is at 0.9.5ma.

### From the 0.2.0 review

**S-17, `GET /users/` readable by every signed-in user (accepted).** Owner
and assignee pickers need the list. Status today: still true for internal
roles, limited to the person's own workspace since 0.9.0. An external auditor
is refused the route (default `NotExternalAuditor`; `users` is on the denied
list in `accounts/tests_auditor_surface.py`), so the exposure is staff
usernames and emails to staff.

**S-18, the MFA challenge confirms the password first (accepted).** A
two-step login lets someone with a password learn that it is right without
the second factor. Status today: unchanged. The `login` (8/min) and `mfa`
(10/min) throttles bound it, a failed second factor is audited as
`login_failed` ("invalid second factor"), and since 0.9.5h M-1 no token is
stored until the factor passes.

**Not changed, deliberately (section 3 of the 0.2.0 review).** Status today,
each:

- JWTs stay in `localStorage`. No longer true: cookie transport is the
  default since 0.6.1 (`HttpOnly`, `SameSite=Lax`, CSRF on unsafe methods);
  `AUTH_TRANSPORT=header` restores `localStorage`. `SECURITY.md` states the
  size of the gain.
- No field encryption for TOTP secrets or the Jira token. No longer true:
  both are `EncryptedCharField` (AES-256-GCM, rotatable ring), as are the two
  webhook columns since 0.9.5b.
- No SSO or WebAuthn ("roadmap"). No longer true: OpenID Connect, SAML 2.0
  and passkeys are implemented.
- Control objective text is a paraphrase, because of the standards'
  copyright. Unchanged; the README says so.

**Residual risks and recommendations (section 5 of the 0.2.0 review).** An
external penetration test before hosting regulated data, TLS and HSTS only
once TLS is terminated, removing demo accounts, backups with a restore
rehearsal. These are operator actions, not code changes. Nothing in the
repository records an external penetration test.

### From the 0.9.0 review

**H-14, no account lockout.** The finding had two parts: the throttle key and
the absence of a lockout behind it. The key was fixed in 0.9.1; a lockout was
not added. Login (8/min), MFA (10/min), refresh (30/min) and anonymous
(30/min) limits are per client address and, with Redis, shared across
workers; a distributed guess is bounded only per address. Status: open by
omission, not tracked as a separate finding in the review.

**H-16, release by upload retained.** The finding said a new version
"silently releases" a quarantined document. The fix stopped quarantined bytes
being archived as a downloadable version; it kept the release, on the reasoning
that a new file is a new scan subject. `new_version` clears quarantine after
`scan_or_raise`, which scans only when `CLAMAV_ENABLED` is on. With scanning
off (the default), an editor of the folder who uploads a new version clears a
quarantine that an earlier scan set. Status: unchanged, and not recorded
elsewhere as a decision.

**The five contested findings.** One of three verifiers disagreed, and the
review left them unfixed on that evidence. Status today:

- SAML `Destination` and `Recipient` validated against an ACS URL taken from
  the request's `Host` header (Low). Both attributes are now required
  (0.9.5 S-6). The ACS still comes from the request unless `SAML_ACS_URL` is
  pinned, so `ALLOWED_HOSTS` is the backstop; with `DJANGO_ALLOWED_HOSTS=*`,
  off DEBUG and SSO on, boot refuses unless `SAML_ACS_URL` and
  `OIDC_REDIRECT_URI` are pinned. Residual: with a listed `ALLOWED_HOSTS`,
  pinning is optional.
- `verify.py` treated a stripped signature as a passing "unsigned" verdict
  (Medium). Fixed in 0.9.5: an unsigned bundle exits 3, and
  `--allow-unsigned` accepts it on purpose
  (`attestations/tests_release_095.py`, `UnsignedBundleTests`).
- Reminders and alerts were not scoped per workspace (High). Fixed for
  reminders in 0.9.4 (L-1, `compliance_inbox`). The fallback to the
  installation-wide `COMPLIANCE_TEAM_EMAIL` remains for a workspace with no
  address of its own, and is the whole answer for a single organisation.
- Editing a document's review date through PATCH never cleared
  `reminders_sent` (Medium). Fixed in 0.9.5: `DocumentViewSet.perform_update`
  clears it when `next_review_date` changes.
- An upgrade re-seeded the control library into the `default` workspace only
  (Medium). Fixed in 0.9.5: the container entrypoint runs `seed_frameworks
  --with-folders --all-workspaces`. Outside the container the operator has to
  run the same command.

**Auditor reads of the audit log and access reviews (product decision).** An
issued external auditor can read the audit trail (emails, last sign-ins,
capabilities, client addresses) and every access-review snapshot without a
live package grant, and folder grants to the Auditor role outlive the
engagement. The 0.9.0 review calls the first two deliberate, because they are
audit artefacts produced to be inspected; the 0.9.5f review argues it and the
0.9.5h and 0.9.5i reviews leave it unchanged. Status: unchanged
(`ALLOWED` in `accounts/tests_auditor_surface.py`; `CanViewAuditLog` admits
`is_auditor`). A client who wants an auditor confined to one engagement's trail
should issue the package and withhold the account.

### From the 0.9.5 review

**S-4, malware scanning not on by default (declined).** Fail-closed scanning
is strictly better, but on by default a first `docker compose up` would pull
a container and a virus-definition database, and every upload would answer
503 until `freshclam` finished. The class of file that motivated it is now
refused outright. Status: unchanged (compose sets `CLAMAV_ENABLED` from
`${CONFORMITI_SCANNING:-false}`); scanning is a `--profile scanning` opt-in
and fails closed when on. Files are typed and size-capped but not scanned by
default.

**S-9, `demo_accounts` stays on the unauthenticated health payload
(declined).** The field puts the "remove the demo accounts" warning on the
sign-in page, the one screen the person who can act on it is looking at, and
hiding it would remove the warning and leave the accounts. With the seed off
by default there is nothing to disclose unless the operator asked for the
demo. Status: unchanged (`config/health.py`).

**S-5, no boot-time check for `PUBLIC_URL` (declined).** An installation
upgrading from 0.9.5 has no `PUBLIC_URL`, and refusing to start would turn a
questionnaire problem into an outage. Status: unchanged; the send is refused
with a message naming `PUBLIC_URL` (`public_base`).

**S-6, `SAML_ACS_URL` and `OIDC_REDIRECT_URI` not mandatory (narrowed).**
Making them mandatory would break every working SSO installation on upgrade
to close a gap `ALLOWED_HOSTS` already closes. Status: unchanged; the boot
guard covers the `*` case only (see the contested SAML item above).

### From the 0.9.5f review

**L-2, published-keys route narrowed, not closed.** An organisation that has
published a key still answers differently from one that has not, which is
what publishing a key means. Closing it would mean authenticating the
endpoint, and an auditor could then not verify a bundle without an account on
the server it came from, which is the property the scheme exists for. Status:
unchanged (`SigningKeysView`).

**Auditor reads of access reviews and the audit trail.** See the 0.9.0 item
above. The 0.9.5f review records it again as a product decision left as a
decision, so the next reviewer finds it argued rather than missed.

### From the 0.9.5h review

**L-8, a passkey cannot be used as proof when changing a factor
(deferred).** `reauthenticated` accepts a password, an authenticator code or
a backup code. An account provisioned through single sign-on whose only factor
is a passkey, with backup codes spent, cannot add or remove a factor without
an administrator's MFA reset. A passkey proof is a two-step ceremony with
stored challenge state, origin and clone detection, the same machinery as
signing in; accepting an assertion in the reauth body without it would be a
new way around the check. Enrolling a first passkey issues backup codes, and
those satisfy the check. Status: unchanged (`accounts/reauth.py` has no
passkey path). The test `test_enrolling_a_first_passkey_issues_backup_codes`
(class `DeferredTests`) holds the assumption the deferral rests on; it
passes.

**SAML replay bound by `InResponseTo` and the one-time flow cookie.** The
0.9.5h review restates this residual with the published-keys one. Status:
unchanged; assertion ids are also accepted once from a shared table
(`_refuse_replay` in `accounts/saml.py`).

### From the 0.9.5i review

Confirmed and not reopened by that review, status today:

- The Django admin registers `Role` without a `clean()`, so an auditor role
  with capabilities can still be stored there. `User._cap` means storing it
  grants nothing. Unchanged (`admin.site.register(Role)` in
  `accounts/admin.py`); the test
  `test_a_role_saved_outside_the_api_still_grants_nothing` (class
  `RoleCapabilityCapTests`) holds it.
- `2002::/16` (6to4) and `2001:0::/32` (Teredo) still read as public in the
  outbound guard: the caller is an operator typing a Jira base URL. Unchanged
  (not in `config/outbound.py`).
- `/api/health/` creates the signing key on first call. Unchanged
  (`signing_state` calls `current_key_info(create=True)`); workers no longer
  reach it and the fingerprint is already published.
- L-8 of the fifth review remains deferred, for the reason above.

### From the 0.9.5oc review

- OPS-05, the application half: the compose stack no longer publishes the API
  port, so nothing reaches gunicorn except through nginx, which appends the
  peer address. Trusting proxy addresses in the application itself (a list of
  trusted proxies) waits for a rehearsal of the whole compose stack.
- ROB-09: an access token minted in the same second as a password change, a
  reset or an MFA reset stays valid until it expires, because
  `sessions_valid_from` and the token's `iat` are whole seconds. SECURITY.md
  lists it under the residual risks; a session claim that every change bumps
  is the planned fix.
- SEA-01, kept strict on purpose: after an honest key rotation, `verify.py`
  asks for both keys on `--trust`, because the key that signed the file list
  travels inside the bundle. The failure names both keys and the command.

### From the 0.9.5oj review

- F1, the part left as it is: an auditor issued only this year's package
  still reads the name and id of the package it was rolled forward from.
  The sealed manifest names its predecessor (manifest version 4,
  `package.prior`) and that auditor downloads it, so withholding the two
  fields from the API alone would hide nothing. Keeping the predecessor from
  such a reader needs a manifest that carries its digest without its name, a
  new manifest version that changes what management signs; it waits for a
  decision of its own.

### From the 0.9.5ol review

- A16, left as it is: an access review lists the accounts of its workspace,
  and an administrator who works across workspaces can act in it without
  being one of them. Listing them means rows a reviewer cannot decide on (a
  "revoke" there would switch off a platform administrator), which is a
  change to the review's model and screen, not a correction. Until then the
  review is evidence of the workspace's own accounts.
- A12, the part left as it is: a boolean setting given as an empty value
  (`BEHIND_TLS=`) reads as off whatever its default. Reading it as unset
  would turn the HTTPS redirect on for an installation that has that line
  and serves plain HTTP, at an upgrade. `.env.example` leaves no boolean
  blank.
- B8, the part left as it is: sealing and exporting still do their work
  inside the request. Evidence that is already compressed is no longer
  deflated again, which was most of the time; a package of several
  gigabytes can still pass the 90 second limit. Moving both to the worker
  changes the API (the answer would no longer be the file) and waits for a
  decision.
- A15 and B12, the parts left as they are: two counts per access review row
  and one per open review in the feed. They grow with the number of reviews,
  not of controls or people.
- A18, the part left as it is:
  `test_session_authentication_is_not_a_production_default` still reads the
  settings file as text.
- C11, C16 and C18, the parts left as they are: answers typed into a
  questionnaire on the organisation's side are still dropped by a tab
  switch; the browser suite's error watch covers the page each test opens
  and not a second one, and every spec runs with motion reduced; a list cut
  short at 2,500 rows says so on two screens only. C12's part was fixed in
  0.9.5om.
- B7, closed in 0.9.5om: only a reviewed answer counts as vendor assurance.
- B18, decided while fixing: a meeting is expected once its period has
  passed, counted in days, so a quarterly meeting is first behind in April
  and a yearly one only on the year's last day.
- C7, decided while fixing: a moment is shown as the reader's calendar day
  everywhere, the rule the Vendors page already followed. The audit log's
  date and time stay as the server wrote them, as before.

### From the 0.9.5om review

- The predecessor's name and id in a sealed manifest (0.9.5oj review, F1)
  are still shown to a reader of the successor. Changing that needs a new
  manifest version.
- A delete of a control or framework can fail once if a write that refers to
  it commits at that moment. Nothing is lost and deleting again works.
- An unreachable scanner is one notice for the whole installation, and a
  dismissed digest does not return for a member that joins it with an older
  date.
- A demo access review made before 0.9.5om, whose accounts were deleted
  first, is kept and reported by `remove_demo_data`; delete it by hand.
- The Django admin's category row is still saved whole; the control rows on
  that page are not.
- The Django admin's role page, a superuser's tool, still lets a superuser
  change a built-in role's capabilities and delete a role that accounts still
  hold, which the API refuses. It refuses either only where it would leave no
  active administrator.

---

## Re-verifying

Backend, from `backend/` with the repository's virtualenv (see `TESTING.md`):

```
python manage.py test accounts.tests_review_095 accounts.tests_review_095f
python manage.py test accounts.tests_review_095h accounts.tests_review_095i
python manage.py test accounts.tests_review_open accounts.tests_auditor_surface
python manage.py test attestations.tests_review_fixes attestations.tests_review_open
python manage.py test config.tests_outbound accounts.tests_saml accounts.tests_tenancy
```

The test modules that lock each review:

| Review | Modules |
|---|---|
| 0.2.0 | `documents/tests.py` (`FolderIntegrityTests`, `DocumentLifecycleTests`), `accounts/tests.py` (`LoginTests`, `TokenLifecycleTests`), `audit/tests.py`, `notifications/tests.py`, `tools/validate.py` |
| 0.9.0 | `accounts/tests_review_open.py`, `attestations/tests_review_open.py`, `attestations/tests_review_fixes.py`, `accounts/tests_tenancy.py`, `accounts/tests_admin_login.py`, `accounts/tests_auditor_surface.py`, `attestations/tests_pbc.py`, `attestations/tests_signing.py`, `documents/tests_monitor.py`, `accounts/tests_demo.py` |
| 0.9.5 | `accounts/tests_review_095.py`, `config/tests_outbound.py`, `accounts/tests_saml.py`, `documents/tests.py`, `vendors/tests_questionnaire.py`, `attestations/tests_release_095.py`, `e2e/tests/settings.spec.js`, the compose job in `.github/workflows/ci.yml` |
| 0.9.5f | `accounts/tests_review_095f.py`, `accounts/tests_auditor_surface.py`, `documents/tests.py`, `accounts/tests_saml.py`, `attestations/tests_release_095.py`, `tools/validate.py`, both workflows |
| 0.9.5h | `accounts/tests_review_095h.py`, `attestations/tests_pbc.py`, `attestations/tests_review_fixes.py`, `documents/tests.py`, `vendors/tests_questionnaire.py` |
| 0.9.5i | `accounts/tests_review_095i.py`, `tools/validate.py` (backup script rule) |
| 0.9.5oc | each app's `tests_review_095oc*.py`, `attestations/tests_seals_095oc.py`, `compliance/tests_responsibility_095oc.py`, `accounts/tests_saml.py`, `calendar_app/tests.py`, `e2e/tests/` (account-lookup, auth-client, auth-session, calendar-span, risk-link, tab-title), `tools/validate.py` (pinned actions, worker and beat secrets), the compose job in `.github/workflows/ci.yml` |
| 0.9.5oj | `attestations/tests.py` (`DisclosureBoundaryTests`), `attestations/tests_rollforward.py`, `vendors/tests_questionnaire.py` (`LateWriteTests`) |
| 0.9.5ol | each app's `tests_review_095ol.py` (accounts, attestations, audit, config, documents, governance, notifications, vendors), `e2e/tests/vendors.spec.js` (the vendor edit form), `e2e/tests/settings.spec.js`, `e2e/tests/shell.spec.js` |
| 0.9.5om | each app's `tests_review_095om*.py` (accounts, analytics, attestations, audit, calendar_app, compliance, config, documents, governance, integrations, notifications, vendors), and in `e2e/tests/`: access-review-complete, control-detail-saves, date-input, date-input-layout, dialog-focus, folder-delete-refused, meetings-stale-screens, notification-bell, notification-detail, packages-stale-screens, readiness-change, risks-stale-screens, trend-wording, users-roles-pages, vendor-awaiting-review, vendor-stale-screens, workspace-back-cache |

Rows that no test in the tree locks, for a reader who wants to add one: 0.9.0
H-6 and H-14 (a rotating `X-Forwarded-For` against a throttle), H-8
(cross-workspace SSO), H-17 (export with a quarantined file), M-6 and M-8
(spreadsheet ceilings), M-9 (a formula in a vendor heading), L-6 (health error
text); 0.9.5h L-4 (a Jira host change). The whole gate is `./install.sh --test`
or `install.ps1 -Test`; the browser suite and the compose job run in CI.
