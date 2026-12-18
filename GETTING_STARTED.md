# Getting started: install, verify, exercise every function

One walkthrough from an empty machine to having touched every feature.
Budget 30 to 45 minutes. Deeper references: [INSTALL.md](INSTALL.md),
[USER_GUIDE.md](USER_GUIDE.md), [TESTING.md](TESTING.md), [SECURITY.md](SECURITY.md).

Legend: Parts A, D and E run in a terminal, and Parts B and C in the browser.
**✓** marks what you should see.

---

## Part A: Install (5 min)

**Docker (recommended):**

```bash
git clone https://github.com/dboudreau00/Conformiti.git
cd Conformiti
git checkout "$(git tag --list 'v*' --sort=-v:refname | head -n1)"   # the newest release
./install.sh --docker --demo
# Windows: git checkout (git tag --list 'v*' --sort=-v:refname | Select-Object -First 1)
#          powershell -ExecutionPolicy Bypass -File .\install.ps1 -Docker -Demo
```

`main` is the development line; installs follow release tags, and the third
line checks out the newest one.

✓ The script builds the images, waits for `/api/health/` to say `ok`, and
prints `App http://localhost:8080` and the demo password. The password is
generated on first boot and logged once by the backend, where the script
reads it: `docker compose logs backend | grep "Sign in as"` (PowerShell:
`docker compose logs backend | Select-String "Sign in as"`). Note it then:
recreating the backend container, which `docker compose up` does after any
change to `.env`, starts a log without it. When the log no longer has it,
the banner says so and gives
`docker compose exec backend python manage.py changepassword admin`.

`--demo` (`-Demo`) loads the demo data this tour walks through. Without it
(and without `--no-demo`), a first install run from a terminal asks whether to
load the sample workspace, and Enter means yes; a script, a pipe or `--yes`
is never asked.
It lands in `.env` as `SEED_DEMO_DATA=true`, which is what the stack reads;
with a `.env` already in place the script rewrites a line that disagrees,
and says so. It is off by default, because a real installation should not
carry five shared accounts, and says so on its own sign-in page while it does. For a
deployment you intend to keep, leave it out and create your administrator with
`docker compose exec backend python manage.py createsuperuser`, or put
`DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_PASSWORD` and
`DJANGO_SUPERUSER_EMAIL` in `.env` before the first boot. Either way the
password must pass the password policy: at least `PASSWORD_MIN_LENGTH`
characters (12 by default), not a common password, not all digits, and not
too close to the username or email. The policy has no bypass:
`createsuperuser` says why a password fails and asks for another, and on the
`.env` route no account is created and the backend log says why.

**Windows:** the `powershell -ExecutionPolicy Bypass -File` form runs the
script where the default policy would refuse it (*running scripts is
disabled on this system*), and changes no setting
([INSTALL.md](INSTALL.md), the scripted variant, explains why).
`install.sh` stops in Git Bash and Cygwin, so use `install.ps1` from
PowerShell, or `install.sh` in a WSL terminal. Clone into a plain local
folder such as `C:\conformiti`, not Desktop or Documents, which OneDrive
syncs by default. Windows is supported for development and evaluation; run
production on a Linux host.

**Local dev (no Docker):** `./install.sh --demo` (Windows:
`powershell -ExecutionPolicy Bypass -File .\install.ps1 -Demo`),
then open **http://localhost:5173**. The demo password is in the installer's
closing *Setup complete* banner (and on the seeding step's line starting
`Sign in as`).

**Verify the build is wired:** `./install.sh --test` (Windows:
`powershell -ExecutionPolicy Bypass -File .\install.ps1 -Test`)
✓ the validator ends with `PASS` and `0 error(s)`, the backend suite prints
`Ran N tests` and `OK`, and the frontend build prints `✓ built`. Allow about
fifteen minutes; the backend suite is most of it.

## Part B: Sign in (1 min)

In the browser, sign in as `mia`, using the demo password from Part A. The sign-in page
mentions the demo accounts only while they exist. ✓ The Dashboard loads. One
bar runs across the top: the Compliance tabs (Dashboard, Analytics, Controls,
Documents) with a live badge on Controls (controls in progress), and a
**Governance** menu that holds the ten governance pages and shows its own badges
(open access reviews, open risks) when you open it. Search, **Appearance**,
the notification bell and your account menu are on the right; Settings and
Sign out are in the account menu.

Press **Ctrl K** (**Cmd K** on a Mac) and type `CC6.1`. ✓ The palette lists
that control under *Controls*; type `owen` instead and it lists the person.
**Enter** opens the page that holds the result, **Esc** closes the palette.

Demo accounts, all sharing that one password: `admin` (superuser) · `mia` (Compliance
Manager) · `owen` (Control Owner) · `aria` (Auditor) · `val` (Viewer).

## Part C: Every function

Dashboard, Analytics, Controls and Documents are tabs in the top bar. Risks,
User audit, Meetings, Champion groups, Jira, Users and the Audit log are in
the **Governance** menu.

### 1 · Dashboard
✓ "Readiness score" out of 100 (the mean score of the applicable controls:
implementation, an owner, evidence and its freshness, a test, less open
risks), a trend line of that score
with one point per month and each month's figure under its name (the demo
back-fills five months; an installation without it shows *No history yet*
until a second month has a score) and a bar of readiness bands (Ready, Nearly there,
At risk, Not ready). ✓ Beside it the **lead schedule**: a row for each of
the three frameworks with its controls by status, *Evidence* and
*Readiness* (that framework's own score), and a **Total** row whose
*Readiness* is the headline score. ✓ Under it **Needs attention**:
Reviews overdue, Risk posture, Evidence coverage and Documents. ✓ Then
the **coverage atlas**: 217 squares in three groups, one per framework.
Point at a square, or Tab into the atlas and use the arrow keys: every
control that answers the same crosswalk theme lights up in all three groups
and the rest dim. Press **Enter** to pin it and read its place card (status,
readiness score, *Also answers*, **Open control**); **Esc** lets go. ✓ The
compliance calendar with Review/Audit/Task/Other filters; click a day to
list its items. ✓ "Reviews coming up" with **Mark reviewed** (managers/owners
only). ✓ **Coverage atlas**, **Calendar** and **Review queue** beside the page
title bring those panels into view.

### 2 · Theme packs
Top bar → **Appearance** → try **Conformiti** (the default), **Conformiti
Light**, **Audit Ledger**, **Nimbus**, **Ledger Dark**, **Obsidian**, then pick
an accent. ✓ Every surface, chart and badge
recolours instantly and the choice survives a reload. Account menu → Settings
→ Appearance also offers a custom accent colour. Back on **Conformiti**, switch
**Neon effects** off at the foot of the menu: ✓ the glow and the moving edge
light stop, and stay off after a reload.

### 3 · Analytics
✓ Share implemented, overall and by framework (SOC 2, ISO 27001, PCI DSS), control and document
status donuts, the six-month review load, ownership coverage, most-overdue
documents.

### 4 · Controls
Filter by framework and status, search `CC6.1`, expand the row. ✓ Objective,
status and owner selects (managers), evidence with **Remove** (it asks first) only where
you have edit rights, an **Attach evidence** form. Attach the "Access Control
Policy" to `CC6.2` → ✓ the evidence count bumps. **Export CSV** downloads the
register.

### 5 · Documents
Expand *SOC 2 → CC6 → CC6.1* with the keyboard (arrow keys, Enter). Upload a
file (name, cadence Quarterly, any small PDF, image or text file) ✓ it appears
with a review badge.
**Rename**, **Version** (v2), **Reviewed** (date moves out), **Map** (link a
control). **Manage access** → grant the *Viewer* role or the user `val` view on
this folder. Create a subfolder; delete it (framework folders cannot be deleted).

### 6 · Role-based access
Sign out (account menu, top right); sign in as `val`. ✓ Only granted folders appear, no upload form, no
"Mark reviewed", no risk creation. Try `/api/folders/` in the browser → only
those folders. `val` still reads the program-wide records (risks, vendors,
controls, meetings, the user directory) through the API: the Viewer role
narrows documents, not the rest of the program. Sign back in as `mia`.

### 7 · Risks
✓ `Live 3 · Overdue 1 · High or critical 2 · Closed 1`. Open a row → change
status, owner, plan; add a note. **Import CSV/XLSX** with
`docs/sample-risk-import.csv` → ✓ *4 created*; import again → ✓ *4 skipped*.
**Export CSV**.

### 8 · User audit (as `admin`)
**Create review** → ✓ one row per account. Record decisions, **Export CSV**
(open it: a name like `=1+1` is stored as text), **Complete review** (refused
while rows are pending). Sign in as `aria` → ✓ read-only: no create/complete,
decisions shown as badges.

### 9 · Meetings · Groups · Jira (as `admin`)
Meetings: ✓ Security Steering Committee on track, Risk Review behind; record
minutes → the series meter moves. Groups: add a champion. Jira: configure
with a real Atlassian site if you have one; otherwise ✓ a clear "not
configured" state.

### 10 · Users (as `admin`)
Create `tess` (Viewer, password of 12+ characters; `short` is rejected), change
her role, set a password, deactivate, delete. ✓ You cannot deactivate or delete
yourself or strip the last administrator.

### 11 · Two-factor auth
Settings → Security → **Enable two-factor**: add the key to an authenticator,
confirm the code, download the backup codes. Sign out and in → ✓ a code is
required; a backup code works once. As `admin`, Governance → Users → **Reset two-factor**.

### 12 · Notifications
The bell shows what *you* own or are responsible for (overdue documents and
risks for `owen`; org-wide digests for `mia`; nothing for `val`). Opening marks
read; × dismisses.

### 13 · Audit log (as `admin` or `aria`)
✓ Your sign-ins, the failed sign-in you tried earlier, every change above with
the fields it touched, and the IP. Filters and search work; the page has no
edit or delete anywhere (the API returns 405).

## Part D: Email reminders (terminal)

```bash
docker compose exec backend python manage.py send_review_reminders --dry-run   # Docker
cd backend && ../.venv/bin/python manage.py send_review_reminders --dry-run     # local
```

✓ `Documents would be notified: N`. Drop `--dry-run` to send (the default
`console` provider prints the emails to the backend log); run again → `0`
(deduplicated). In Docker the `beat` service schedules this daily at
`REVIEW_SCAN_HOUR` and the worker runs it. Real mail: set
`EMAIL_PROVIDER=smtp|mailbox|ses` in `.env` and run `docker compose up -d`,
which recreates the containers with it. To test the transport on its own,
`manage.py test_mailbox --to you@example.com` sends a sample review reminder
through whichever provider is configured (with `mailbox` it checks the
account's sign-in first).

## Part E: Before real users (terminal)

1. `.env`: `DJANGO_ALLOWED_HOSTS` (your public host name(s); the Docker
   stack adds its own internal names itself), the two origin variables,
   `PUBLIC_URL`, `BEHIND_TLS=true` and `NUM_PROXIES=2` behind a TLS
   terminator, `SECURE_HSTS_SECONDS=31536000` once TLS works end to end (HSTS
   is off unless it is set), a real `EMAIL_PROVIDER`, a strong
   `POSTGRES_PASSWORD` and a `REDIS_PASSWORD` (letters and digits; Redis holds
   the job queue and the rate-limit counters and has no password by default).
   The database was created on first boot with the default password
   (`compliance`), and `POSTGRES_PASSWORD` only applies to a new database
   volume, so change it in the database first, then in `.env`, then recreate:
   `docker compose exec db psql -U compliance -c "ALTER USER compliance PASSWORD 'something-long'"`
   and `docker compose up -d` ([INSTALL.md](INSTALL.md), *Going to production*).
   On the published images, give that `up` the same `-f` files you started
   with, or it rebuilds the stack from source ([INSTALL.md](INSTALL.md),
   *Without a build*).
2. `docker compose exec backend python manage.py createsuperuser`, with a
   password that passes the policy from Part A.
3. `docker compose exec backend python manage.py remove_demo_data`. It
   refuses until the administrator from step 2 exists. The retirement holds
   across restarts even while `.env` still says
   `SEED_DEMO_DATA=true` (the backend logs `Demo data not seeded` instead);
   set it to `false` anyway, so `.env` says what the installation does.
4. `curl -s https://grc.example.com/api/health/` (your public address, through
   the TLS terminator) → `"demo_accounts":false`. Once `BEHIND_TLS=true` is
   set, plain `http://localhost:8080` answers with a redirect and no body.
5. Put `scripts/backup.sh` on cron and copy its output off the machine.
   `scripts/restore.sh <directory>` brings an installation back, here or
   elsewhere; CI runs both on every push. On the published images, set
   `COMPOSE_FILE` and `CONFORMITI_VERSION` (the backup's release) in `.env`
   first: the script takes no `-f` files, so without them the restore
   rebuilds the stack from source or runs `latest`
   ([INSTALL.md](INSTALL.md), *Without a build*).
6. If the installation will hold evidence you did not create, turn on malware
   scanning: `CONFORMITI_SCANNING=true` in `.env` and
   `docker compose --profile scanning up -d`. It is off by default, and
   without it uploads get only the file-type checks (extension, macros, legacy
   Office). With it on, an upload is refused while the scanner cannot be
   reached ([INSTALL.md](INSTALL.md), *Optional: scan uploaded evidence for
   malware*).

Residual risks to weigh: [SECURITY.md](SECURITY.md#residual-risks-to-weigh-for-production).
