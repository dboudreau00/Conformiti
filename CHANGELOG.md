# Changelog

All notable changes to Conformiti are documented here.

**0.9.5 is the last version number.** It is the feature-complete release of
this edition, so every release after it is a revision letter on it: 0.9.5b,
then c, d and so on. Releases up to and including 0.9.5 followed
[semantic versioning](https://semver.org/); from 0.9.5b the number is fixed
and only the letter moves. Each revision is maintenance, and the entry below
says what changed and what to expect on upgrade.

---

## [0.9.5om], 2026-12-30

What an outside release review of 0.9.5ol and a full code review after it found, closed (REVIEWS.md, 0.9.5om review). No migration. Conformiti Pro and Enterprise installations move to 1.9.9b together with this core.

**On upgrade.**
- No migration.
- Rebuild (`docker compose up -d --build`) or pull the new images. The README's Upgrading section has the full sequence.
- Conformiti Pro and Enterprise: upgrade to 1.9.9b in the same change window. 1.9.9a on this core scores a vendor awaiting review 25 points lower than one with nothing on file, still emails a vendor whose answers wait for review when it also holds a lapsed or expiring report, and counts those answers as current in the board report.
- Vendors: ratings can rise. Record an outcome on each questionnaire awaiting review, or remove a stale one.
- Notifications: calendar events, high risks, expiring reports, vendors without assurance, onboarding notices for critical and high vendors, lapsed bridge letters, answers awaiting an auditor and every digest come back once, and ones you had read show as unread.
- If documents or folders were deleted while packages were being sealed, open those packages and check the integrity result. This release does not repair a package that has already lost a pin; restore the file from a backup.
- An API client that completes access reviews must now send `decisions`.

**Security.**
- A document or folder deleted while an audit package was being sealed could leave the sealed package without a pinned file. Sealing and every delete now wait for each other: if the seal commits first the delete is refused, and if the delete commits first the seal is refused until the missing evidence is unpinned.
- Changing a user or a role while another change to it was in progress could undo that change: switch a deactivated account back on, restore a role or capability just removed, bring back a password just reset, or remove the last administrator. This covered the Users page, the API, a person's own profile and the Django admin's user, role and password pages. Each now decides from the record as it is and writes only what it changes.
- The Django admin's user and role pages now follow the same last-administrator rule as the API: saving, deleting or bulk-deleting a user, and unticking user management on a role, making it an auditor role or deleting it, can no longer leave a workspace without an active administrator, including by moving the last administrator to an auditor role. The admin shows an error message and saves nothing.
- Retiring a demo account left its sessions working again after `bootstrap_demo --force` revived it. Retiring now ends them, and a revived account gets a new password.
- Two internal ways of reading or bulk-updating organisation records did not apply the workspace filter. Both do now.
- On the Django admin's Jira page, moving the address to another host now clears the saved token and turns the connection off.

**Fixed.**
- A date with a part removed or typed only in part was saved as a cleared date, and Firefox emptied such a field when the focus moved. It is never sent now. Fields that save on their own keep what was typed with the reason, Escape puts the saved date back, forms do not submit until the date is whole, and a date the server refuses shows the saved one again.
- Dismissed notifications took places in the bell, so with 40 dismissed the next alert never showed. They are left out before the list is cut, and opening the bell marks read only what it showed.
- Dismissing a notice on an old screen could hide the newer one that had replaced it. The stale dismissal is refused and the bell reloads.
- A dismissed notice returns when it next applies with a new date or state. Digests stay dismissed while they only shrink, and one dismissed in a workspace is unaffected in another. The tray shows each notice's whole detail.
- A request on a withdrawn audit package was still counted as open or overdue and listed among your own. It keeps its status as history and is no longer work.
- The readiness trend called any change "this month". It names the months compared when they are not last month and this month, says "Unchanged" for zero, and no longer measures a month with no applicable controls.
- Editing a document, folder, folder grant, form template, meeting series or minutes, champion group or member, risk, vendor, assessment, control, framework, calendar event, responsibility entry, workspace or the Jira settings could undo a change saved in between, such as a new version, a quarantine, a move or a completion. Only what the request changes is written, and a field sent back as it was read is no change.
- A save of a record deleted meanwhile says it was not found, and a save that could not be committed answers a conflict instead of reporting success.
- A move or delete into a folder that was being deleted, two folder moves that would pass the depth limit together, and a move that would close a loop are refused.
- Issuing a package while it was being withdrawn, attaching to an auditor request while it was being accepted, and an auditor's conclusions and samples on a package being withdrawn could each land after the other change. Revoking a grant twice keeps the first revocation.
- Changing a package while a framework, category or control it names was being removed could answer a server error and leave a half-written package.
- A failed audit or webhook entry could roll back the change it recorded on PostgreSQL.
- `rotate_field_keys` could overwrite a secret saved while it ran with the old one.
- `remove_demo_data` keeps sample documents that your own sealed or withdrawn packages hold, and says how many. It removes the demo's access review even after the demo accounts are deleted, and keeps and reports what it cannot show is the demo's.
- Replacing a meeting minutes file clears the quarantine the old file earned. A pin made without a note no longer seals the word "None".
- A notice or email told a vendor owner who is not a framework manager to record an outcome or resend. It now says who can.
- Server errors on an oversized id in a list filter, unusual values from Jira, a non-text document name or questionnaire address, and deeply nested JSON are now plain answers.
- On SQLite, a delete or move waits for a busy database instead of failing at once.
- A save that finished after you had moved on could show the earlier vendor, meeting series, package or risk under the new one's name, or take you back to it. Editing a vendor sends only the fields you changed.
- On the risk and control pages, moving to another field while one saves no longer loses the click or the text, and saves happen in the order made.
- After a delete in a confirmation dialog the focus moves to the next item. A folder delete the server refuses keeps the dialog open and says why. Roles past the first 50 can be assigned. After switching workspace, Back shows the page for the new workspace.
- The framework list, sign-out and starting an access review use far fewer database queries.

**Changed.**
- Only a reviewed answer counts as vendor assurance. A questionnaire with no recorded outcome, returned through the vendor's link or filed by hand, counts neither as current nor as expired, whatever its date. A vendor with nothing reviewed on file reads *Awaiting review* and is rated as one with no assurance, so its risk rating can rise.
- The vendor's Assurance tab lists every questionnaire awaiting review, with its answers and the three outcomes.
- A vendor's *Last reviewed* date is set only by *Mark reviewed*.
- A critical or high vendor whose only assessment is unreviewed answers raises "No current assurance", and a questionnaire filed with no result raises its own review notice.
- Completing an access review is refused if a decision changed since the page was loaded. Nothing is revoked, and the page shows the decisions on record.

**API.**
- `POST /api/access-reviews/{id}/complete/` requires `decisions`: each row's id and the decision shown (`keep`, `modify`, `revoke` or `pending`). Without it the answer is 400. A decision that has changed answers 409 `decisions_changed` with the rows.
- Each item of `GET /api/notifications/` has an `id` naming its occurrence. `POST /api/notifications/dismiss/` takes `{"id"}` and answers 404 for a notice that has moved on. The old `{"key"}` is read as an id. `POST /api/notifications/mark-read/` takes optional `ids` and answers the number still unread.
- A vendor's `assurance.posture` may be `awaiting_review`; `unread` counts the answers waiting, which no longer count as `current` or `expired`. The vendor summary has the new posture and leaves those answers out of `assessments_expiring_60d`. `vendors.csv` gains a last column, *Awaiting review*. `last_reviewed` is ignored on create and update.
- `DELETE` of a document or folder answers 409 when a seal that holds its evidence commits during the delete.
- An edit answers 404 for a record deleted meanwhile and 409 `conflict` when it cannot be committed.
- Auditor request writes on a sealed package wait for a withdrawal in progress and are then refused. Package writes naming a removed framework, category or control answer 409. The comparison with a predecessor is refused before it is built when the caller cannot read the predecessor.
- The request summary gains `closed`, for open and returned lines on a withdrawn package; `?mine=1` leaves those lines out.
- The readiness summary gains `delta_from`, `delta_to`, `score_delta_from`, `score_delta_to` and `current_month`.
- A lone surrogate in a JSON body is removed instead of refused, and a body nested more than 100 levels deep answers 400 `bad_body`.
- A list filter with a fraction or an impossible id gives an empty page. The bulk evidence link refuses a control id that is not a whole number. The framework list sorts by `name`, `key` or `version` only.

## [0.9.5ol], 2026-12-24

What a source review of 0.9.5ok found, closed (REVIEWS.md, 0.9.5ol review): four reviewers read the whole product and reported 76 defects, two of them high. 65 are fixed, nine fixed in part and two left as they are, each with the reasoning in REVIEWS.md. One migration.

**On upgrade.**
- One migration (governance 0005): meeting minutes gain the malware scanner's state. It adds four columns and changes no stored data.
- A notification dismissed before this release comes back once if it is of a kind that recurs (a review that is overdue, a report that lapsed, the scanner being unreachable). From here a dismissal lasts until the notice next applies.
- Rebuild (`docker compose up -d --build`) or pull the new images. The README's Upgrading section has the full sequence.

**Security.**
- Creating a folder accepted an owner from someone with only edit access on the parent. The owner of a folder manages it, so that person could name themselves owner of a new subfolder, move a document into it and delete it. Naming an owner on create now takes manage access, as changing one does.
- A document that a sealed or withdrawn audit package holds as evidence could be deleted, alone or with a folder above it. The package kept its row and lost the file: its verification failed from then on and its export reported the evidence missing. The delete is now refused (HTTP 409) while a sealed or withdrawn package holds the document. A draft's evidence can still be deleted.
- Changing a password on the Django admin's own "Change password" page, or with `manage.py changepassword`, ended no session and wrote no audit entry. Both now end the account's sessions and record the change, as every other way of setting a password does.
- `POST /api/users/change_password/` checked the current password with no limit on attempts. It now shares the ten-a-minute limit of the routes that take the password as proof.
- A workspace administrator could set the password, reset the two-factor and delete the account of a staff account that signs in to the Django admin. Those need an administrator who works across workspaces, as a superuser's account does.
- An administrator could set their own password, or remove their own two-factor, through the user-management routes, which ask for no proof. Both are refused there and stay in Settings, which asks first. The Users page no longer offers them on your own row.
- The audit entry of a write listed whatever names the request carried: names the record does not take were written as "set", and a run of them pushed the real fields off the end. The entry now names the fields the record took and counts the rest.
- A failed single sign-on could write text of the caller's choosing to the audit trail (the provider's error description, or a SAML status message). Only a standard error code is recorded now. A vendor's draft saves on the public questionnaire write one entry an hour at most.
- Files attached to meeting minutes were never re-scanned and their download skipped the quarantine check. They are swept with documents, versions and templates now, and a quarantined one is refused.
- An id the caller may not see answered differently from one that does not exist: on list filters (`?folder=`, `?parent=`, `?document=`, `?package=`), when linking evidence to a control, when pointing a calendar event or a package at a document, and when naming a package's predecessor. Each now answers as for a missing id.
- A Teams notification did not escape Markdown, so a name typed into the public questionnaire or an auditor's request could plant a link in the channel. Slack was already escaped.
- The Django admin showed each workspace's Slack and Teams webhook URL in clear. The two fields are gone from that form.
- An auditor could clear the assignee of a request they raised, taking it off the person working it. Who answers a request is now the organisation's to change.
- An auditor named on a request kept hearing about it, in the feed and by email, after their grant was revoked or ran out.
- More file types that Windows runs on a double click are refused on upload (among them `.xll`, `.ppam`, `.wsf`, `.lnk`, `.reg`, `.iso`), and an Office file whose macro part was renamed is refused by what the package declares.
- The address a person returns to after single sign-on accepted a tab or a line break, which a browser's own parser drops. It is refused now.

**Fixed.**
- The vendor edit form stayed open when another vendor was chosen, holding the first vendor's details under the second one's name: saving wrote them onto the wrong vendor. Each vendor now gets its own form.
- "Last tested" on a control and "Due date" on a risk saved on every change, so typing a year by hand saved the year 2 on the way to 2026. Both save when the field is left or Enter is pressed.
- A file chosen for one meeting series was attached to minutes recorded under another.
- A save that finished after the person had moved on reloaded the earlier selection: a slow upload put one folder's documents under another folder's name, and Packages, Vendors, Meetings and the responsibility matrix pulled the selection back.
- A tab did not notice another tab switching workspace or signing in as someone else, and went on showing one while saving as the other. It starts over.
- "Load more" on the audit log repeated entries written since the first page was read.
- Dates of moments (when a package was sealed, when a grant ends, a last sign-in) showed the server's day, which for a reader west of it is tomorrow. They show the reader's day, as the Vendors page already did.
- A long PDF kept every page drawn at full resolution, which for a hundred pages is gigabytes. Pages off screen now release their pixels.
- "Compute digest" could show one document's digest under another opened meanwhile, and closing the viewer early kept the file in memory.
- Leaving the vendor matrix with unsaved changes dropped them without a word. It asks first.
- A decision clicked straight after typing a note on an access review was ignored.
- Ctrl+K opened search over an open dialog, and one Escape then closed both.
- The Jira settings form stayed "unsaved" after a save when the address was pasted with a trailing space.
- Hovering a field marked invalid lost its red border (0.9.5ok).
- Any edit to a document that had never been reviewed pushed its review date out a whole cadence and cleared its reminders. The date moves only when the cadence or the last review does.
- A draft audit package could be withdrawn through the API, leaving a permanent row with no manifest.
- A dismissed notification never came back, so "scanner unreachable" or next year's "review overdue" stayed silent for that person. A dismissal is of one occurrence.
- The preview of a spreadsheet whose sheets are addressed from the package root came back empty, a file titled with a dot ("Access Policy v1.2") had no preview, and three malformed files gave a server error.
- A matrix file that named one control on two lines was saved with the second line over the first. The import names the control and the save refuses it. A file that opens with a title above its headings is read, and a column called "Evidence required" is no longer taken for the control column.
- The matrix export ignored the framework chosen on screen, and "their layout" mixed in other frameworks' statements.
- A bridge letter filed with no end date did not close the gap it was written for.
- "Meeting cadence behind" fired on 1 January for every series. A meeting is expected once its period has passed.
- A management response and an auditor's conclusion saved at the same moment could erase one another.
- From a cron job, the daily Slack or Teams summary was sent by a thread the process did not wait for. It waits now.
- The bundle README's "Not tested" count left out controls tested for design and not for operation.
- Rotating the signing key published a key for workspaces that had sealed nothing, which told an anonymous caller which workspaces exist.
- The installers could offer the sample workspace to an installation whose database was kept (`docker compose down`, then the installer with no `.env`): pressing Enter put five shared accounts into it. They look for the database volume now.
- A workspace named like an existing one, a refresh for a deleted account, a code sent as a number, and an unreadable risk import each gave a server error. Each is a plain refusal.
- Signing out answered 401 and cleared nothing when the session cookie was present but no longer accepted.
- Re-linking a single sign-on identity stored with a trailing slash added a second record, so `--allow-privileged` reported success and sign-in went on refusing.
- `SEED_DEMO_DATA=True` (or `Yes`, `ON`) was read as off, and `install.ps1 -Reset` reported a clean slate when a locked file had stopped the delete.
- The session rows single sign-on creates were never pruned.

**API.**
- `DELETE /api/documents/{id}/` and `DELETE /api/folders/{id}/` answer 409 while a sealed or withdrawn package holds a document involved.
- A filter on a relation (`?folder=`, `?parent=`, `?document=`, `?package=`, `?control=` and the like) takes any number: an id that does not exist gives an empty page, not 400.
- Linking evidence, pinning a package document, and a calendar event's `document` answer 400 for a document the caller cannot see, where some answered 403.
- `POST /api/folders/` with `owner` needs manage access on the parent.
- A vendor's `assurance` carries `unread`: questionnaires submitted and not yet reviewed. They still count as current assurance.
- The matrix parse summary carries `header_row` and `repeated`; `PUT /api/vendors/{id}/matrix/` refuses a control named twice.
- `PATCH /api/users/{id}/` with `password`, and `reset_mfa`, are refused on the caller's own account.

**Operations.**
- `restore.sh` no longer recreates a container whose settings changed before it has recorded what was running.
- Evidence already compressed (PDF, images, Office files) is stored in the bundle as it is, which is most of what a large export spent its time on.
- The user list costs the same number of queries for thirty people as for five.
- `NUM_PROXIES` left blank or mistyped stops the start with a sentence, not a traceback.
- CI's image boot step now checks that the demo data loaded, which its name claimed.

## [0.9.5ok], 2026-12-18

A rework of the dashboard and the interface around it, and a switch for the Conformiti packs' glow. Frontend only: no migration, and no API change.

**On upgrade.**
- No migration, and no stored data changes.
- Rebuild (`docker compose up -d --build`) or pull the new images. The README's Upgrading section has the full sequence.
- The glow stays on: a browser that has not touched the new switch keeps the look it had.

**Added.**
- **Neon effects**, a switch at the foot of the Appearance menu with Conformiti or Conformiti Light. Turned off, the glow, the moving edge light and the bright end of each meter give way to a still edge. It is on by default and remembered per browser, as the theme is. The four flat packs do not offer it.
- Beside the Dashboard's title, **Coverage atlas**, **Calendar** and **Review queue** bring those panels into view (not on a phone-sized screen).
- *Evidence coverage* under Needs attention links to the Controls page, as its three neighbours link to theirs.

**Changed.**
- Each framework's *Readiness* in the lead schedule sits in a tinted pill, so the column reads apart from the counts. The total row is set off by a firmer rule and a shaded band instead of a double underline, and the progress lines are thinner.
- Needs attention gives each cell an icon beside its name.
- The readiness trend marks every month with a dot, not only the latest, and its month labels are a size larger.
- The readiness score is smaller at its largest (84 pixels, was 104) and the readiness card is wider.
- Page titles are a little smaller (32 pixels, was 36) with less space around them, and panel headings a little larger.
- Buttons are set in ordinary case: medium and large buttons dropped their small capitals, and their text is a size larger.
- The current tab has a tinted background as well as its underline, and inactive tabs are a shade stronger.
- On a wide screen the search field has squared corners and its shortcut sits in a small key outline.
- Text fields show a stronger border on hover and a softer, wider focus ring.

## [0.9.5oj], 2026-12-06

What an engineering review of 0.9.5oi found in the audit packages and the vendor questionnaire, closed (REVIEWS.md, 0.9.5oj review): restricted document names in the skipped-evidence notice, a year-over-year count that lost exceptions, a predecessor link an auditor could not open, and two questionnaire transitions that could record contradicting outcomes. No migration.

**On upgrade.**
- No migration, and no stored data changes.
- Rebuild (`docker compose up -d --build`) or pull the new images. The README's Upgrading section has the full sequence.

**Security.**
- Adding controls to a package, or rolling a package forward, named each linked document it skipped because the person assembling could not see its folder. A manager with narrow folder access could read restricted document names that way, and a name alone can identify a personnel matter or an incident. The skipped list now gives the control and the reason only, and the notice on the Packages page counts the documents and names their controls.

**Fixed.**
- Year over year counted last year's exceptions only on controls kept this year, so dropping the one control that had an exception made the card read "None last year". Every prior control counts now, and the card says how many of those exceptions sit on dropped controls: leaving scope shows neither that an exception was fixed nor that it still stands. A dropped control that had an exception carries the "exception last year" badge in the detail.
- An auditor issued only this year's package saw "Rolled forward from" as a link, and a Year over year panel, for a package they were not issued, and both were refused when used. The predecessor's name still shows, as the sealed manifest names it, but as plain text, and the comparison appears only to someone who can open both packages.
- A draft save on the vendor questionnaire checked that the link was open, then wrote. A save that passed the check before the vendor submitted could land after it, leaving the invitation with an older draft and a later save time than the answers filed. The save now rereads the invitation under the row lock submission takes, and is refused once the link is closed.
- Revoking a questionnaire link checked for a submission on an earlier read. A submission landing in between left the invitation with both a submission and a revocation time, and a withdrawal in the audit trail for answers that were filed. Revocation now decides under the same row lock, is refused once the vendor has submitted, and records a withdrawal only when it withdrew the link.

**API.**
- `skipped` in the responses of `POST /api/evidence-packages/{id}/add_controls/` and `POST /api/evidence-packages/{id}/roll_forward/` lists `{control, reason}` for each skipped document. The `document` field is gone.
- A package carries `prior_package_readable`: whether the caller can open its predecessor, and so its comparison.
- In `GET /api/evidence-packages/{id}/diff/`, `totals.prior_exceptions` counts every prior control with an exception, `totals.prior_exceptions_dropped` counts those on controls dropped this year, and each `controls.removed` entry carries `prior_exception`.

## [0.9.5oi], 2026-11-28

Dependency updates, Django 5.2.19 among them, and the roadmap and validation documents brought up to date. No migration.

**On upgrade.**
- No migration, and no stored data changes.
- Rebuild (`docker compose up -d --build`) or pull the new images to take the updated dependencies. The README's Upgrading section has the full sequence.

**Dependencies.** Django 5.2.19, boto3 1.44.11, Celery 5.7.0, redis-py 8.2.0, psycopg 3.3.9, gunicorn 27.0.1 and signxml 5.3.1 in the backend; axios 1.21.1, framer-motion 14.14, lucide-react 1.79, React Router 7.18.7, tailwind-merge 3.7.1, Vite's React plugin 6.3.0, Autoprefixer 10.7.0, PostCSS 8.5.33 and Vite 8.3.8 in the front end; Playwright 1.65.1 for the browser tests; docker/login-action 4.7.0 in the publishing workflow. The browser tests ignore a read the page cancelled by navigating away, which Playwright 1.65 now reports as a failed request; an aborted write still fails them. No setting or step changes.

**Documentation.**
- ROADMAP.md lists the revisions through this one, where it stopped at 0.9.5mf.
- VALIDATION.md names the six theme packs the validator checks, not four.

## [0.9.5oh], 2026-11-18

The interface takes the Conformiti theme: the product is lit from behind, its panels are translucent over that light, and the accent glows where it marks progress or the current place. No migration.

**On upgrade.**
- No migration, and no stored data changes.
- **Conformiti** (dark) is the new default theme pack, with **Conformiti Light** beside it. A pack chosen before stays chosen: Audit Ledger, Nimbus, Ledger Dark and Obsidian are still offered and still flat.
- The typefaces are Nunito Sans and JetBrains Mono, bundled with the app in `frontend/src/styles/fonts` with their OFL-1.1 licences. The installation serves them itself: nothing is fetched from a third party, and the shipped CSP (`font-src 'self'`) is unchanged.

**Fixed.**
- The dashboard's readiness trend could plot a different figure from the score above it: while fewer than two months had stored a score it drew the share of applicable controls marked implemented, with nothing on screen to say so, and the demo's five back-filled months had no score. The trend now plots the card's own figure from the months that recorded it, shows *No history yet* until there are two, and prints each month's figure under its name. The demo back-fills its months with a score; a history saved before scores were stored starts at its first month with one.

**Changed.**
- Two theme packs, Conformiti and Conformiti Light. Soft light in the accent colour comes in from the edges of the window behind translucent panels. The readiness card, the selected audit package and the sign-in card have a lit edge with light running round it; progress lines glow where they are filled and grow in when a page opens; the current tab's underline glows. In Conformiti Light the status colours and the default accent are the design's, moved toward the ink only as far as 4.5:1 as small text on their own wash needs.
- Page headings, panel titles, buttons and badges take the new type. Page and dialog buttons are set in small capitals; small labels are in sentence case rather than mono capitals; a control's status badge carries its status mark (solid, half filled, outline, hatched) instead of a dot.
- The top bar is 64 pixels tall, and its search, Appearance, notification and account buttons are round.
- The dashboard puts Needs attention above the coverage atlas, gives each framework in the lead schedule a progress line (implemented, then in progress, of applicable), and heads the schedule's evidence column "Evidence".
- A selected audit package shows its state as a seal beside its name (a lock while it is a draft, a shield once sealed, struck through once withdrawn), with its actions under it.
- With the system's reduce-motion setting on, the light stops moving and framer-motion animations keep their fades and drop their movement.

## [0.9.5og], 2026-11-13

The first boot and the Settings page point to the next step, and outbound requests survive a host with no IPv6 route. No migration.

**On upgrade.**
- No migration, and no stored data changes.
- `install.sh` and `install.ps1`, on a first install run from a terminal with neither `--demo` nor `--no-demo` (`-Demo` / `-NoDemo`), now ask "Load the sample workspace so you can look around first? [Y/n]" and act as the flag would. A script, a pipe, `--yes` / `-Yes`, `--setup-only`, `--test`, `--reset` and an installation that already exists are not asked and behave as before.

**Fixed.**
- An outbound request (a webhook, Jira, OIDC discovery) to a name whose first answer is an IPv6 address failed with "Network is unreachable" on a host with no IPv6 route, although its IPv4 address would have connected. The connection now tries the addresses the check validated, in order, without resolving the name again, and TLS is still verified against the host name. If none connects, the last error is raised.

**Changed.**
- The sign-in screen on a server with no account that can sign in now gives the commands: `docker compose exec backend python manage.py createsuperuser`, or `SEED_DEMO_DATA=true` in `.env` and `docker compose up -d` for the sample workspace, and `manage.py createsuperuser` in `backend/` without Docker.
- Settings, About: an Edition row ("Core", or the Pro or Enterprise edition when it is installed) and a link to conformiti.app. Without Pro, "Upgrade to Pro" links to conformiti.app/pricing in About and under the Settings list.

## [0.9.5of], 2026-11-09

A second consistency pass over the screens and the API's refusals: what a failed load, a refused request and an irreversible action look like. No migration.

**On upgrade.**
- No migration, and no stored data changes.
- A date a template writes (the review reminder, the auditor request reminder, the bridge letter and the Django admin) reads `2026-11-09`, as every other date the server writes does. It read "Nov. 9, 2026" before.
- A request refused because of the caller's role says who can do it ("Only administrators can do that.") in place of the framework's stock sentence. The status is still 403 and the text is still in `detail`.

**Fixed.**
- Settings: an account with a passkey and no authenticator app could not turn on two-factor, because the password field was not shown.
- A session the server ended sent you to the sign-in screen without a word, and signing in again opened the dashboard. The sign-in screen now says the session ended and returns you to the page you were on.
- With cookie sign-in, an API that did not answer on first load showed the sign-in form to a person who was still signed in. It now says the account could not be loaded and offers Try again.
- Deactivating a user acted on one click. It asks first, and setting a person's password now says that their sessions are signed out.
- Risks: a new risk, a mitigation plan or a progress note that was typed and not saved was dropped without a question; a failed read of the summary set every count to zero; a risk with more than 50 progress notes showed 50.
- Vendors: sending a questionnaire reported success when the email could not be sent, and Discard changes on the matrix acted on one click.
- The public questionnaire page kept a form that could never be sent when its link was revoked, expired or submitted elsewhere while it was open. It now shows the closed page.
- A failed load of a pick list (controls, people, vendors, auditors, documents), of the Jira screens and of the champion list looked like an empty list. Each says it failed and offers Try again.
- The Responsibility matrix could show the earlier framework's rows after a quick switch.
- Tab could leave a dialog whose last control was a segmented control or a menu.

**Changed.**
- A refusal names the rule it applies ("Only framework managers can change an audit package.") where it said only that you cannot.
- The new user form shows each refusal under its own field.
- The audit trail shows an entry's time as the other screens show dates ("09 Nov 2026 20:02", the server's clock).
- Champion groups, Responsibility matrix, Risk register and Users no longer repeat the page title as a panel title.

---

## [0.9.5oe], 2026-11-08

A user-experience and consistency pass over every screen and message, and a safer installer on Windows. Three migrations, none of which change data.

**On upgrade.**
- Three migrations change only the labels a choice shows: `governance 0004`, `vendors 0005` and `calendar_app 0004`.
- Audit log entries for ordinary writes now read as a short sentence ("created vendor 12, set name and tier") in place of the raw request. Entries already in the log keep their text.
- A change to a completed access review is refused with `detail`, as every other refusal is. Two routes answered with `non_field_errors` before.
- A sign-in refused by the security check on the request's origin carries a `code`: `csrf_origin`, `csrf_referer` or `csrf_failed`.

**Fixed.**
- `install.sh` run from Git Bash, MSYS or Cygwin on Windows deleted a working `.venv` and told you to install a package. It now stops first and points to `install.ps1` or WSL.
- Turning off two-factor, removing a passkey, removing a chat channel, regenerating backup codes and revoking a questionnaire link acted on one click. Each asks first and says what it does, and the password is asked inside the dialog.
- A failed load looked like an empty list or a row of zeros on the risk heatmap, an access review's rows, and the roles and champion lists. It now says it failed and offers Try again, and a review cannot be completed until its rows have loaded.
- Error messages could show a raw server page, a throttle sentence, an HTTP status or an environment variable name. They now say what happened and what to do.
- Marking a document reviewed from the review queue or the calendar now asks first.

**Changed.**
- One word for each thing across the screens, the API's refusals, the emails and the guides: workspace for the tenant, vendor, document (with evidence as its role on a control), two-factor and audit package, and one verb for each action (Add, Create, Save changes, Remove, Delete, Revoke, Try again).
- The Controls register is a table that keyboards and screen readers can navigate, and an access review's rows are a table with a header for each column.
- Dashboard and Analytics no longer give two different figures the same name: the Dashboard says "Readiness score" and Analytics says "Share implemented".
- The navigation group named Workspace is now Compliance, and the default single sign-on button reads "Sign in with SSO" (`OIDC_LABEL` still overrides it).
- Explanatory captions and hints are gone from the screens. What stays is the consequence of an action, an error, or an empty state that says what to do.
- The installers warn when the checkout is in a synced folder (OneDrive, Dropbox, iCloud or Google Drive), say where to get a Python or Node that is new enough, and the quick-start lines run in PowerShell 5.1.

---

## [0.9.5od], 2026-11-06

A fix to folder ownership, and one spelling of "program" throughout. No migration.

**On upgrade.**
- Under 0.9.5oc, someone who managed a folder only through a grant became the owner of each subfolder they made
  in it, and kept that access after the grant was revoked. A subfolder made that way keeps the owner it was given
  until an administrator changes it.

**Fixed.**
- Making a subfolder in a folder you manage through a grant made you its owner, so your access to it outlived the
  grant, and an access review, which lists grants, did not show it. Only the parent's owner becomes the owner of
  what they make in it now.

**Changed.**
- "Program" throughout, in place of the British spelling: the guides, the demo data, the Viewer role's
  description and the SOC 2 CC7.4 summary, which a restart re-seeds. `tools/validate.py` has a twenty-first check
  that keeps it that way.

**Dependencies.** Django 5.2.18, Django REST framework 3.18.3, boto3 1.43.123 and signxml 5.2.0 in the backend; axios 1.21, framer-motion 14.9, lucide-react 1.66, pdf.js 6.5.438, React Router 7.18.5, Autoprefixer 10.6.2, PostCSS 8.5.32, Vite 8.3.5 and Vite's React plugin 6.2.1 in the front end. python-dateutil stays on 2.x, now capped below 3, because botocore requires it, and the backend image stays on Python 3.14, the newest Django 5.2 supports. No setting or step changes.

---

## [0.9.5oc], 2026-11-05

What a review of 0.9.5ob found, closed (REVIEWS.md, 0.9.5oc review, lists all seventy findings), and two dependency changes that keep the build and the published images working. One migration.

**On upgrade.**
- One migration, `documents 0005`: archived document versions and form templates get scan fields of their own. The ones already stored read as not scanned until the next sweep; with the scanner on, run `manage.py scan_evidence --all` once to scan them (INSTALL.md, Watching the malware scanner).
- Owning a folder no longer opens its subfolders: ownership covers that folder only, as the access checks already computed. Someone who read a subfolder's documents only by owning its parent needs a grant on the subfolder.
- `DELETE` and `PUT` on `/api/frameworks/{key}/` answer 405, and a framework's key can no longer be changed over the API; no screen used either.
- `verify.py` in an exported package fails when the file list was signed by a different key than the manifest, and takes `--trust` with a fingerprint or a key file to accept only the keys the organisation gave you. After an honest key rotation, trust both keys.
- A workspace slug that another workspace has signed packages under cannot be given to a second workspace.
- Docker: the worker and the scheduler no longer receive the first administrator's password, the demo password or the single sign-on client secret, and the scheduler no longer holds the mail and S3 credentials. The stack no longer publishes the API port; INSTALL.md, Debugging the API, gives the override that does.

**Dependencies.**
- The backend asks for `celery[redis]` instead of `celery`. kombu 5.7.0 (2026-11-03) moved `packaging` into its redis extra while its Redis transport still imports it, so an image built without it could start neither the worker nor the scheduler, behind a backend that still answered `/api/health/`. CI now waits for both to report healthy.
- `follow-redirects` 1.16.2 in the front end's lockfile, for an advisory against 1.16.1. Only the build tools use it.

**Fixed.**

*Sign-in and sessions*
- Reloading the app after the 60-minute access cookie had lapsed showed the sign-in page while the 7-day refresh cookie was still good. The app renews the session first now, through `/api/auth/token/renew/`, which answers a quiet no for a visitor, a dead token, and an account deleted or switched off since.
- Signing out with an expired access token left the refresh token usable. It is revoked now, and the sign-out is in the audit log.
- A wrong password typed on the sign-in page of one tab signed out or re-targeted the session in another. A refused sign-in changes nothing now.
- One tab's failed token refresh, or a connection dropped during it, signed every tab out and dropped a superuser's chosen workspace. Both are tolerated now.
- Single sign-on kept the previous superuser's chosen workspace in the same browser. It is cleared once the sign-in is accepted.
- A single sign-on assertion could be posted a second time during the clock skew after it expired. The replay record lasts the skew longer now.
- Two passkey sign-ins sent together with the same signature counter could both succeed. The second marks the key as possibly cloned now.
- A superuser who also had the Django admin open in the same browser was signed out of the app on switching workspace. Switching works now.
- When the account lookup failed after sign-in, the dashboard waited for ever. It says so and offers Try again.

*Accounts and workspaces*
- Two administrators demoting or deactivating each other at the same moment could leave a workspace with no administrator, and completing an access review could deactivate its last one. Both take the same lock and check now; the review lists that account as skipped.
- The Django admin could archive the Default workspace, change its slug, or give a workspace a slug another one has signed packages under. It refuses all three on the form now.
- Seeding the demo into a second workspace left some demo accounts behind when a demo username belonged to another workspace. It stops with a clear message now and leaves nothing.
- `remove_demo_data` deleted real records that shared a demo name or had no creator, and the readiness history of an installation that never loaded the demo. It removes only the rows the demo seeded (recorded as they are seeded) or that a demo account made, and deletes nothing where the demo never was. A demo seeded by an older release, which kept no records, is still retired by its names and missing creators, also after this release has refreshed it.
- The workspace list in Settings showed the first 50 workspaces however many existed, and an empty list when it could not be read. It follows the pages now, and a failed read says so.
- The audit trail left out the changed fields of a request whose body was large or had many fields. It names them now, whatever parameters the content type carries, lists role and active-status changes first and counts the names it cannot fit.

*Folders and documents*
- Owning a folder showed you documents in its subfolders that you could not open (see On upgrade). Folders you create inside one you manage are yours.
- A folder path named a parent folder you have no access to, in the document and folder lists, the evidence pickers, a control's evidence list and the dashboard's overdue documents. Each path stops at the first folder you cannot see now.
- The malware re-scan checked only each document's current file. It also checks archived versions and form templates now, and a flagged one is refused wherever it is served: its own download, a sealed package's pinned evidence and export, and an attachment on the auditor's request list.
- A re-scan that overlapped an upload stamped the old verdict on the new file, or released a file another scan had just flagged. A verdict is written only for the file that was scanned now.
- A spreadsheet cell reference of hundreds of thousands of letters kept an API thread busy for minutes when the file was previewed. A reference longer than three letters is out of range now, and the rest of the sheet shows.
- A folder chain could be made deeper than the access checks can walk, and the folder list then answered 500 for everyone. Creating or moving a folder past 32 levels is refused, and an existing deeper chain is shown by the folder's own name.
- Two uploads of a new version at once failed with a server error, and marking a document reviewed overwrote a rename made at the same moment. The second upload answers 409 now, and marking reviewed saves only its own fields.
- The document viewer let keyboard focus leave it while open. It keeps focus inside now.

*Evidence packages and signatures*
- `verify.py` reported "Both signatures verify" for a bundle whose file list was re-signed with a forger's key, and followed symbolic links (a link to /dev/zero hung it). It fails on both now (see On upgrade).
- Reusing a workspace slug handed the new workspace the signing key of the one that used it before, and a key registered to one workspace could be taken over by another. Neither is possible now.
- A withdrawn evidence package still took a management response, raised a finding as a risk, and let its request list be answered, accepted, returned, withdrawn or detached. It takes none of those now, and two requests raising the same finding no longer make two risks.
- A package could not be issued again to the same auditor after a revoke or an expiry ("must make a unique set"). Issuing it again restores the grant, or extends a live one, and the revoke confirmation says so.
- The public signing-keys list showed the key of an organisation that had not sealed anything. It answers like an unknown one now.
- An auditor reading a sealed package saw the name and status of a draft rolled forward from it. It is hidden now.
- Attaching a document to a request list line looked like an empty library when the document list failed to load. It says so and offers Try again now.

*The programme*
- Deleting a framework over the API took the seeded library and its evidence links with it, and renaming its key made the next boot seed a second copy (see On upgrade).
- Two overlapping edits to an access review row could undo a decision the other had just recorded. The slower one reads the row again under its lock now.
- Importing risks assigned an owner at random when two people shared a full name, read a date such as 05/06/2026 one way without saying so, stored replacement characters for an Excel Windows CSV, and two imports of the same register at once made duplicate risks. The row is left unassigned with a warning, the ambiguous date is warned about, a Windows CSV is read as one (said once for the file), and the second import waits for the first.
- Spreadsheet imports read the first sheet file by its name instead of the workbook's first sheet. They follow the workbook now.
- Two requests at once could give one control two Accountable parties. The second waits and is refused now.
- A control id of `true` or `12.9` in a vendor responsibility matrix was read as control 1 or 12. Only a whole number names a control now.
- The calendar showed a multi-day event only in the month it starts, accepted an end date before the start, and its feed had no window. Events show in every month they run through, a reversed span is refused, and the feed is bounded (a window past the ends of the calendar is a 400, not a 500).
- Saving a questionnaire draft from the vendor's link was not recorded in the audit log, and attaching an assessment report told hidden document ids from missing ones. The draft is recorded now, and a hidden id is answered like a missing one.
- Last tested on a control could not be set to today when the browser's day differed from the UTC day, and vendor invite, submission and onboarding dates and a new questionnaire's default title used the UTC day. All of them use the reader's own day now.
- Downloading backup codes or the risk import template failed in Firefox. Both work now.

*Scheduled work*
- The morning scans acted on a row as they had read it after it changed: a document marked reviewed during the scan was marked expired, a moved review date got the old date's reminders, a request answered or given a new date was chased, and a bridge letter was asked for after one was filed. Each claim compares what it read now.
- With a time zone other than UTC, review dates, overdue flags, vendor review dates, the bell's ages and CSV exports used the UTC day for a few hours around midnight. They use the local day now.
- A weekly digest missed on Monday was skipped for the whole week. It goes out on the next run now.
- Annual and biennial vendor review dates drifted a day earlier across 29 February. They land on the anniversary now.
- The dashboard's upcoming reviews and the folder access list cost a query per row. Both load in a fixed number of queries now, and a reviews list at its 500-row limit says "500+ open".

*Installation and operations*
- `./install.sh --reset` checked that the folder it would delete was inside the checkout with a text comparison, so a path that stepped out with `..` passed. It resolves the path first, links included, and refuses anything outside the checkout or holding a line break; `install.ps1 -Reset` refuses a path through a link or a junction, which Windows PowerShell 5.1 deletes through.
- `scripts/restore.sh` emptied the database before it knew the dump would load and emptied each volume before unpacking it, so a failed restore left a broken installation. It unpacks first, loads the database in one transaction, swaps the volumes only after that commits, and starts the stack again if the run fails before then.
- The scheduler's healthcheck only checked that its process existed. It opens a connection to the broker as well now.
- The boot message that the malware scanner is on but not answering appeared only when the setting was exactly `true`. `yes`, `1`, `on` and any capitals are read as the application reads them now.
- The workflow that publishes the container images ran third-party actions by movable tag. Every action is pinned to a full commit SHA now, and the validator checks it.
- The risk import's lock on PostgreSQL made every other write in the workspace wait for the import. It no longer does.

---

## [0.9.5ob], 2026-10-30

A tidy of the code and the defects it turned up. No migration and no stored data changed.

**On upgrade.** Nothing to do.

**Changed.** Comments and docstrings across the code are cut to the reasons a maintainer needs, long lines are wrapped, and a few large functions (the notification feed, the analytics summary, the evidence read actions) are split into private helpers with the same behaviour. The built stylesheet is 232 bytes smaller: two utility rules existed only because a comment used the word.

**Fixed.**
- A POST to the single sign-on redeem endpoint with no ticket in the browser session wrote a permanent failed-sign-in row each time, so an anonymous caller could grow the audit trail without limit. That refusal is no longer recorded; a wrong ticket in a real sign-in still is.
- A package the caller cannot read is answered like one that does not exist (a 400) when raising an auditor request line or issuing a grant; the first answered 403, which told a signed-in user which package ids exist.
- Editing a line on the auditor's request list saves from the row under its lock, so a concurrent accept, return or withdraw is no longer written back over.
- Adding controls to a package reads the controls already in it under the package lock, so two concurrent adds no longer end in a 500.
- `remove_demo_data` deleted any audit row from the three demo addresses whose detail began with a lowercase letter, real ones included. It now matches the nine rows the seeder writes.
- A new access review and its list of accounts are saved together, so a failure part-way no longer leaves an open review with no rows.
- The last-administrator guard no longer counts an account on an auditor role as an administrator who remains.
- Answered with a clear error instead of a 500: a Jira reply that is not a JSON object, a form body sent to token refresh in cookie mode, a list or object given as a `responsibility` in the vendor matrix, an audit-log `?days=` too large for a date, and an identity-provider endpoint that redirects.
- The end-to-end suite pins `POSTGRES_DB` empty, so it can never seed a developer's own database.

---
## [0.9.5oa], 2026-10-28

What a second review of the 0.9.5o changes found, closed. No migration and no stored data changed.

**On upgrade.** Nothing to do.

**Fixed.**
- A Slack notification's fallback text, the line the notification itself shows, was not escaped like the message, so a name typed into the vendor questionnaire or an auditor's returned note could still mention the whole channel or show a disguised link there. It is escaped the same way now.
- A folder hidden from the caller was still told apart from one that does not exist when a document was edited into it, when a folder was made or moved under it, and when a grant was made on it or moved to it: a 403 for the one and a 400 for the other. Each is now the same 400.
- The control of a line on the auditor's request list, and the document and the request of an attachment to one, accepted any row in the workspace, and the answer for a row the caller could not read confirmed that it existed. Each now takes only what the caller can read, and anything else is the same 400 as an id that does not exist.
- Moving a document with `true` or a fraction as the folder moved it into folder 1, or into the folder the fraction rounds down to. Only a whole number names a folder.
- The sign-in page opened with an error code that is the name of something every JavaScript object has (`?sso_error=__proto__`) was blank instead of showing the refusal.
- The audit trail read the fields of a form or an upload before the view had decided anything, so the body of every such request was parsed, refused and anonymous ones included. It reads them after the view now, and only for an entry it writes.
- On Windows, a worker creating a key file while another was still releasing its claim stopped with "access denied" instead of waiting its turn.

---

## [0.9.5o], 2026-10-24

What a review of the API found, closed. No migration and no stored data changed.

**On upgrade.** Nothing to do. An account that single sign-on can no longer link by its address because it is already linked to a different identity at the same provider (the sign-in page says so) is re-linked with `manage.py link_oidc_identity`.

**Dependencies.** React and React DOM 19.3.1, framer-motion 14.3, lucide-react 1.59, @vitejs/plugin-react 6.1.2, PostCSS 8.5.31 and Vite 8.3.4 in the front end, and Playwright 1.64 for the browser tests. No setting or stored data changed.

**Changed.**
- Every button that loads something again after it failed says Try again; five said Retry.

**Fixed.**
- A sample item could be moved to a control in another package by changing `package_control` on PATCH: the destination was checked when an item was listed, not when it was changed, so an auditor's own selection could land in a draft they cannot read, and a sealed-in item could leave its sealed package. A sample now stays on the control it was listed on, as pinned evidence already did.
- A document attached to a request on the auditor's list served the document as it stands now, not the version the attachment recorded. The attachment routes serve that version, or report the file as no longer available, as pinned evidence does.
- A name typed into the vendor questionnaire reached a Slack channel as mrkdwn, so `<!channel>` mentioned everyone. Text in Slack notifications is now escaped the way Slack specifies.
- A JSON body that is not an object (a list, a string, a number) answered 500 on the endpoints that read named fields, the public questionnaire and the sign-in ticket among them. Every endpoint now answers 400.
- Single sign-on no longer links an account by its address when the account is already linked to a different identity at the same provider: a recycled mailbox, or a second provider account asserting the same address, does not get in. A provider that really changed someone's identity is re-linked with `link_oidc_identity`. A SAML NameID in the transient format, new at every sign-in, is no longer used as the identity; the asserted address stands in for it.
- A single sign-on refusal nobody attempted (single sign-on not configured, or a callback with no sign-in in progress in that browser) no longer writes a row to the audit trail. Anyone could produce one by opening the URL, thousands a day from one address.
- A document's owner with only view access to its folder could move it to another folder by editing it. Moving now takes edit on both folders, by editing or by Move alike.
- A folder or a package control that is hidden from the caller is answered as one that does not exist, on upload, move and editing a document, and on listing a sample or pinning evidence. A 403 there confirmed that something the caller cannot see exists.
- An archived document version with an id that is not a number answered 500; it answers 400.

---

## [0.9.5n], 2026-10-21

The shield follows the theme, and a sign-in is no longer undone by a clock that steps back. No migration and no stored data changed.

**On upgrade.** Nothing to do.

**Changed.**
- The shield and the wordmark follow the accent you choose, the packs and a custom colour alike, in the top bar and on the sign-in page. The tab icon is the shield in that colour, and the browser's bar on a phone takes the theme's background instead of staying dark. On the dark packs the wordmark now meets the contrast threshold it missed.
- Every page names itself in the tab ("Controls · Conformiti"), so the tab, the history and a bookmark can tell pages apart.
- About is a single column, so a long value no longer breaks its label over three lines. An auditor is no longer told that no frameworks are loaded; the panel leaves the library out for them. The author's page is credited in small print at the foot.

**Fixed.**
- On a machine whose clock steps back (a virtual machine after a sleep or a time sync, seen on Docker under WSL), one sign-in in a few dozen was followed by a return to the sign-in page. A token is now read with 30 seconds of leeway (`JWT_LEEWAY_SECONDS`).
- Three accessibility misses. The bell's unread count is the same number on screen and in its name, and readable on the dark packs. The auditor's table of users scrolls from the keyboard on a phone. Small text in the accent (a badge, an active chip, on a selected row) holds 4.5:1 in every pack and in a custom colour: where an accent would fall short (Violet and Ember on some packs, a mid-tone custom colour) the text, and only the text, takes a shade toward the pack's ink. A custom colour's button label is white or dark, whichever reads better on it.

---

## [0.9.5mh], 2026-10-21

The screens say less. No migration and no stored data changed.

**On upgrade.** Nothing to do.

**Screens.** The caption under each page title, the captions in the Governance
menu and the explanatory paragraphs at the top of panels are gone; the guides
keep the explanations. Empty states are one line with the action that fixes
them, and every confirmation still says what will happen. One rule stays on
screen, behind an information button beside a sealed package's digest: give
the auditor the digest, or your key fingerprint, through another channel.

**Fixed.**
- On a phone, Audit packages, the vendor matrix, the public questionnaire and
  Settings no longer scroll sideways, and the vendor matrix's buttons fit.
- Closing the document viewer returns keyboard focus to what opened it.
- The responsibility matrix shows an assignment's result under its form.
- The control pickers no longer wait forever in a workspace with no controls.
- A viewer's questionnaire answer buttons are disabled instead of doing
  nothing, and User audit no longer asks the server for what a person may
  not see.
- Attaching a document to a request no longer offers one already attached.
- Error messages name a field in words, not by its key.

**Dependencies.** The front end's lockfile moves `follow-redirects`, which
axios depends on and the built interface does not include, from 1.16.0 to
1.16.1. It fixes two advisories (GHSA-q3jh-wrc6-jgq8 and GHSA-8r9p-f939-6h3c)
that `npm audit` reports as high.

## [0.9.5mg], 2026-10-20

The crosswalk behind the dashboard's coverage atlas is completed, and the seed
that runs at every start no longer undoes links it did not make. No migration
and no stored data changed.

**On upgrade.** Nothing to do. The next start adds 34 links to the shared
themes, and a control that another library has linked into a shared theme is
left where it is from now on.

**Seeding.** `seed_frameworks`, which the container runs at every start, set
each shared theme to whatever `crosswalk.json` listed, matching control ids
alone. A control of any other library that had been linked into a theme was
dropped at the next start, and a clause number that libraries share (6.2 is a
PCI DSS requirement and a clause of most other standards) pulled in a control
from the wrong one. It now reads each list against the library it is named
for, adds what the file lists, and takes out only controls of its own three
libraries that the file no longer lists.

**Crosswalk.** Thirty-three controls that sat in no theme are placed in the
nearest of the twenty: three SOC 2 criteria (C1.2, PI1.1, PI1.5), eleven
ISO 27001 controls (A.5.11, A.6.2, A.6.5, A.6.6, A.7.3, A.7.4, A.7.6, A.7.9,
A.8.4, A.8.17, A.8.34) and nineteen PCI DSS requirements (the "processes"
requirements such as 1.1 and 4.1, key management, log protection and time
synchronisation among them). The shipped set is a starter set: 109 of the 217
controls now share a theme with another control of the three libraries (76
before), and the rest have no theme among them yet. The table in
`tools/build_seed_data.py` is the source of the file and carries the same
links.

---

## [0.9.5mf], 2026-10-13

A review of the core, its installers and its interface. Two writers can no
longer both change a sealed package, signing keys rotate for every workspace,
the installers refuse what would only fail later, and every screen was opened
on every theme pack at phone, tablet and desktop widths and fixed where it
fell short. No migration and no stored data changed.

**On upgrade.** `manage.py rotate_signing_key` now rotates the key of every
workspace (see Signing below), so the fingerprint it prints is the one to give
your auditors. `./install.sh --reset` and `-Reset` now ask you to type `reset`
and refuse to run without a terminal unless you add `--yes` (`-Yes` on
Windows), so a script that called either needs the flag. `scripts/restore.sh`
asks for `yes` on a terminal and goes straight on in a script, as before. If
you are coming from before 0.9.5me: an installation that has a strong key and
never set `DJANGO_DEBUG` behaves as production, so `BEHIND_TLS` defaults on
(plain HTTP is redirected to HTTPS and cookies are secure), `EMAIL_PROVIDER`
defaults to `ses` and the browsable API is off. If you serve plain HTTP on
purpose, set `DJANGO_DEBUG=false` and `BEHIND_TLS=false` before upgrading.

**Sealed packages under concurrency.** Saving a package's details, deleting a
draft, withdrawing, changing a control's snapshot fields and every sample and
evidence edit now re-read the package under a row lock before they check it is
still open. A save that raced a seal on PostgreSQL could write the draft state
and an empty manifest over a sealed package while the audit trail and the chat
message still said it was sealed. Adding controls with an id that is not a
number, or rolling forward with an engagement that is not text, answers 400
where it answered 500.

**Signing.** `manage.py rotate_signing_key`, run from a command line, rotates
the key of every workspace, retires each workspace's previous one and prints
the fingerprint its packages now carry; it used to read the installation key,
which signs nothing sealed in a workspace, so the fingerprint handed to
auditors was never the one on their bundles. Control characters in anything
`verify.py` prints from a bundle are written as escapes, so a forged package
name cannot hide the lines after it. Verifying a package re-hashes every
pinned file, so it is rate limited like exporting (`THROTTLE_PACKAGE_VERIFY`,
60 a minute).

**Key files.** The field-encryption key file is created whole and linked into
place, as the secret key already was (it was overwritten by whichever worker
wrote last), and an empty file is filled by one process while the others wait
for it.

**Evidence requests.** The organisation can accept or return only a line it
transcribed for the auditor, and an action locks the request row alone, so a
seal that is hashing files does not hold every request action behind it.

**Access reviews.** A change or a delete that read the review while it was
open can no longer reopen it or remove it once it has been completed.

**Uploads.** The macro check finds an archive whatever bytes come before it, as
Office does, and judges an OpenDocument file by its name as well as by its
members, so an `.odt` with a `Basic/` folder and no `mimetype` entry is
refused. In an archive that only looks like a package, a macro part is matched
by whole path segments, so a PDF in a folder called "Excel macros" is no longer
refused as a macro file.

**Spreadsheets.** The risk register and vendor importers refuse a sheet with
more tags than a document needs before a tree is built from it, as the preview
does, so a small file of empty rows cannot cost hundreds of megabytes.

**Outbound addresses.** A Jira answer cut short or too deeply nested to read is
reported as Jira being unreachable. Behind an HTTPS proxy, a host written as a
single number or in hexadecimal (`2130706433`, `0x7f.1`, `127.1`) is refused as
its canonical form is, and a proxy address that carries a username and password
is no longer refused as though it were the destination.

**Scheduled work.** The cron commands `send_review_reminders` and
`record_readiness`, which installations without Celery use, carry on past a
workspace that fails, name it, and exit with an error once the rest have run;
the first posts the daily summary as the task does.

**Single sign-on.** The sign-in page says when the address is already in use by
another account, where it said the identity provider declined.

**Settings.** On the workspace channels, a workspace answer that arrives late no
longer empties the webhook or reminder box a person has started to fill, and
Save stays disabled until the workspace has loaded, where it used to do
nothing.

**Stale replies.** Choosing another page while the vendor list was still loading
no longer sends you back to Vendors: the page used to rewrite the address after
you had already moved on.

**Email.** Amazon SES is asked once, with five seconds to connect and fifteen to
answer, where boto3's defaults are a minute for each and up to five attempts. A
mail service that does not answer holds the request that sends for seconds, not
minutes, and a slow answer is never sent twice.

**Installers.** `scripts/restore.sh` reads all four archives before it drops
anything and asks for `yes` (`--yes` for a script); `scripts/backup.sh` writes
to temporary names and moves them in when all four are whole. Both installers
refuse a Docker `.env` run locally, a checkout path with brackets or one too
long for Windows, and two mode flags at once; `install.sh` also tries
`python3.14`, accepts `--port=N`, bypasses a proxy to check `localhost` and
names the failing step. `--reset` names the database and uploads it will
delete, refuses paths outside the checkout and asks you to type `reset`
(`--yes` or `-Yes` answers for a script). The Docker banner says where the data
lives and that the setup is a trial. PREREQUISITES.md covers proxies, offline
installs, synced folders and long paths.

**Interface.** Muted and faint text meet contrast on every theme pack, scroll
regions take keyboard focus, the account button, Mark reviewed and the vendor
links say what they do, and a table's header cells sit above their
screen-reader text. Attaching or unlinking evidence on a control refreshes the
score in its row as well as in the breakdown. A button's label now stays on one
line: New package, New series, Add request, Edit group and Delete group had
wrapped inside their one-line boxes and shown half a word at some widths, and
on a phone Delete group ran past the edge of the screen, the matrix's Export
past the edge of its card and, with some fonts, the request list's Add request.
A new browser spec checks every control on every page at 390, 1024 and 1440
pixels for both.

**Every screen, walked.** Each page was opened on every theme pack at phone,
tablet and desktop widths and read with an accessibility checker, and each
job was done end to end. What that found is fixed. The status colours on the
two light packs are a shade deeper, so a badge and the red overdue date in
the risk register read at 4.5:1 on their own wash and on a selected row; the
danger colour on the dark packs is a shade lighter for the same reason, and
the count on a drawn framework chip in the coverage atlas is no longer faded. An
external auditor who types or bookmarks an address the menu never offers
them, such as the control register, now sees one plain notice and a button to
their packages, where the page used to ask the server, be refused, and show
the refusal twice under a Try again that could not succeed. On a phone the
control register scrolls sideways instead of squeezing its columns to a
word each, and the heatmap's legend wraps instead of running off the card.
Choosing a file for an upload fills in the document's name from the file's,
when none was typed. The vendor tag in the responsibility matrix, the
folder tree's chevrons, a chip's remove button and the information tips are
large enough to tap. Every bubble on the risk heatmap is named with its risk,
every day on the compliance calendar says its date and how many items it
holds, the "more" button of a segmented control sits outside its tab list,
and each control's samples table is labelled with its framework as well as
its reference, so two frameworks' 12.1 are told apart.

## [0.9.5me], 2026-10-09

Plainer wording throughout, a clearer confirmation before something is
deleted, a spreadsheet reader that decodes Excel's character escapes, macro
scanning that reaches OpenDocument and renamed archives, a safer default
for `DJANGO_DEBUG`, a tighter hand on who may change a risk, signing that no
longer fails silently, chat messages that are retried and never announce a
rolled-back change, and a wider guard on outbound addresses. No migration
and no stored data changed.

**On upgrade.** When `DJANGO_DEBUG` is not set anywhere, the application
now starts with debug off, where it used to start with it on. The Docker
stack and `.env.example` already say what they mean, so they behave as
before. A bare-metal installation that never set the variable and never
set a strong `DJANGO_SECRET_KEY` now refuses to start and says why: set a
real key (or `DJANGO_SECRET_KEY_FILE`), or set `DJANGO_DEBUG=true` for local
development only. The owner of a risk can now change only its status,
mitigation plan, due date and Jira key; its title, rating, treatment, owner
and control need a framework manager, and the Risks page greys those
fields out for an owner who is not one. A signing key file that exists but
is empty now stops signing with an error that says so (the health check and
Settings show it), where it used to be read as "no key" and left every new
package unsigned without a word. Restore the file from a backup, or delete
it to have a new key generated.

**Dialogs.** The main button of a dialog that deletes, removes, withdraws or
returns something, or records an exception, is now a solid red button, so it
reads as the main action beside Cancel; the pale red button stays for the
Delete and Remove buttons on the pages themselves. Its text is white on the two
light theme packs and a dark ink on the two dark ones, where white was hard to
read. While a dialog's request is running its button keeps its label and shows
a spinner, where it used to change to "Working…", and the Cancel button waits
with it. Tab now reaches the Close button: Shift+Tab from the first field lands
on it, and Tab from the last button wraps round to it. A dialog still opens on
its first field or its safest button, never on Close.

**Spreadsheets.** An .xlsx file is read the way Excel meant it. Text Excel
stores as `_x000D_` (a carriage return inside a cell) or as any other
`_xHHHH_` escape is decoded, `_x005F_x0041_` reads as the literal text
`_x0041_`, and a pair of escapes for the two halves of a surrogate pair reads
as one character. This holds for the risk register and vendor matrix imports
and for the spreadsheet preview of a stored document. Text that only looks like
an escape, such as `_x12_`, is left alone, and so are a NUL and a lone half of
a surrogate pair, which cannot be stored.

**Safer defaults.** With `DJANGO_DEBUG` unset the application starts with
debug off, so a bare-metal run with no `.env` cannot come up with the
development signing key. Local development opts in with
`DJANGO_DEBUG=true`, which `.env.example` and both installers already do.
`.env.example`, the README and SECURITY.md say so, and a test holds it. A
`DJANGO_SECRET_KEY_FILE` that holds some text but fewer than 32 characters
is no longer overwritten with a new key (which would have signed everyone
out and left encrypted secrets unreadable): the application refuses to
start and says so. A file that is empty is still filled. A new key is
written whole and linked into place, so workers that boot together agree
on one key. `READINESS_BANDS`, `REVIEW_ALERT_LEAD_DAYS` and
`REVIEW_SCAN_HOUR` name themselves when they hold anything but
whole numbers, or an hour outside 0 to 23.

**Uploads.** The macro check now also looks inside OpenDocument files
(`.odt`, `.ods`, `.odp` and the rest), which keep macros in `Basic/` and
`Scripts/` folders, and it looks at any file that is a zip whatever it is
called, so a macro document renamed to `.zip` or `.dat` is refused too.
An ordinary archive that happens to hold a folder called `scripts` is left
alone.

**Access reviews.** Completing a review is one transaction under a row
lock. Two clicks, or two reviewers, can no longer both apply the
revocations, and a failure half way no longer leaves some accounts revoked
on a review that still reads as open. A decision can no longer be saved on
a review that is completed, or between the check and the revocations.

**Risks.** The owner of a risk was allowed through to every field, so an
owner could hand the risk to someone else, lower its rating or change its
treatment. The API now refuses those changes with the name of the field,
unless the person is a framework manager. Sending a field back unchanged,
as a form does, is not a change.

**Single sign-on.** An identity provider that sends `email_verified` as the
string "true" (AWS Cognito does) is accepted as verified; "false" and
anything else still is not. With linking by email off, provisioning an
account on an address another account already uses is refused with a
message, rather than creating a second account that makes the next
email-linked sign-in ambiguous. The entries the `link_oidc_identity`
command writes to the audit trail now belong to the account's workspace,
so that workspace's administrators can see who linked a sign-in.

**Evidence requests.** Accepting, returning, withdrawing and providing an
answer each run in one transaction under a row lock, so an accept racing a
withdraw cannot both pass the status check. Detaching the last document of
an answer that has no note puts the request back to open, since that is not
an answer. An auditor's access count rises by one in the database, so two
reads at once both count.

**Spreadsheets and documents.** A part that declares a DOCTYPE, and with it
any entity, is refused in an imported spreadsheet and in the document
preview before anything is expanded, using the standard library only.

**Backup codes.** Migration `accounts` 0006 can now be reversed: the codes go
back to the person's authenticator, and a person with none (a passkey-only
account) loses them, as the old schema could not hold them. A test runs it
both ways.

**Stale replies.** A slow answer for a folder or a vendor you have already
moved off no longer replaces the access list or the detail now on screen,
and two requests that fail at once no longer clear each other's token
refresh.

**Chat messages.** A Slack or Teams message is sent when the change that
raised it has been saved, so an event inside a request that then rolls back
is never announced, and a failure that may pass (a connection error, a
timeout, a 5xx, a 429 or a 408) is tried once more after two seconds. Each
delivery is still one row in the delivery log, and a second failure says
"after one retry". Refusals and other 4xx answers are not retried, and a
message posted synchronously is still one attempt.

**Outbound addresses.** The check on where the server may connect now looks
through 6to4 (`2002::/16`) and NAT64 (`64:ff9b::/96`) addresses to the IPv4
address inside, as it already did for IPv4-mapped ones, and refuses Teredo
(`2001::/32`) outright, so none of them reaches a private address by being
wrapped in IPv6. Jira answers are read up to 5 MB, and a timeout while the
answer is being read is reported as Jira being unreachable.

**Evidence bundles.** Every file in an exported bundle extracts as an
ordinary readable file; before, `unzip` on Linux and macOS created them with
no permissions and the auditor's first `sha256sum -c` failed. `trail.csv`
holds up to 50,000 entries, oldest first, where it held 5,000, and when a
package has more the README says how many it holds of how many, instead of
cutting quietly. A bundle whose `verify.py` cannot be read now fails to
export, where it used to leave the script out while the README sent the
reader to it.

**Scheduled work.** One workspace failing no longer stops the rest: the
morning scans and the daily readiness snapshot log the failure and go on.
A digest or bridge-letter reminder is claimed before it is sent, so two runs
at once cannot both send it, and the claim is handed back when the send
fails, so the next run tries again. A person whose digest cannot be built no
longer stops everyone else's. The notice that a stored file was
quarantined, raised by the sweep that rescans files, is posted from the
file's own workspace, so on a shared installation it reaches that
workspace's chat channels or none, and never names the file to a channel
that belongs to another organisation.

**Vendors.** An assessment can no longer be moved to another vendor, which
would have put one vendor's report on another's file, and the register's CSV
export asks for its counts in the one query instead of two per vendor. After
a base-URL change that switches the Jira integration off, the page says so.
The control picker ranks every match before it cuts the list, so the
reference typed in full is not crowded out by looser ones.

**Signing.** The signing key registry finds a key by the whole public key,
where it used to find it by the 16-character id, which stays as the label
people compare; a different key that shares an id is refused instead of
reusing the other key's row. A key file is created whole and linked into
place, so a second worker never reads half of it. The standalone verifier
refuses "negative zero", which RFC 8032 does not allow as a point encoding.
A bundle's two signatures may still come from different keys, as they do
after a rotation; the verifier prints both.

**Year over year.** Pinned evidence with one name and no live document is
paired row by row, identical content first, so the added, removed and
changed counts no longer come out low. A prior exception stays open while
either conclusion still notes one.

**Controls.** Attaching documents to a control in bulk refuses anything that
is not a whole number and more than 500 at a time, with a message, where a
bad value used to reach the query and fail with a server error; a numeric
string counts as the same document. The document list a control offers says
when it was cut at 500 (`documents_truncated`), the register's CSV export
holds the rows the search box shows, and the readiness breakdown on an
open control refreshes after a change that moves its score.

**Settings and vendors.** The licence row under *Settings › About* is now
called Core licence, so it cannot be mistaken for the licence page of an
add-on. When an add-on that scores the vendor register is installed, the
register panel offers a quiet Portfolio view link to it; a standard
installation shows nothing new. When the notification channels or the
current workspace cannot be read, the Account page says so with a Try
again link, where it used to say Slack and Teams were not configured; a
digest choice that fails to save returns to what is saved.

**Changed.** Code comments and docstrings say why the code is the way it is
instead of retelling earlier fixes, and keep every review finding they cite.
Documents, interface hints, email templates and test messages drop filler,
dashes and emoji; GETTING_STARTED names its terminal and browser steps in
words. Eight model and view docstrings that sat after the first statement now
sit where Python reads them. Unused imports are removed, and the roadmap lists
the maintenance revisions up to 0.9.5md.

**CI audit.** The front-end job now fails on high-severity advisories in the
dependencies the built app ships (`npm audit --omit=dev`) and reports the
build tools' advisories without failing. GHSA-vfj7-8cjw-p6xm, in `braces`, has
no fixed release and reaches this project only through Tailwind's build-time
file watcher and glob matching, which read nothing but this repository.

**Dependencies.** React and React DOM 19.3, framer-motion 14, pdf.js 6.4,
Vite 8.3, lucide-react 1.51, React Router 7.18.4, tailwind-merge 3.7,
autoprefixer 10.6 and PostCSS 8.5.28 in the front end, and Playwright 1.63 for
the browser tests. The backend raises its
minimums to Django REST framework 3.18.1, django-filter 26.2, boto3 1.43.108,
psycopg 3.3.6, python-dotenv 1.2.4, cryptography 50.0.2, PyJWT 2.15.1 and
lxml 6.1.3. No setting or stored data changed.

## [0.9.5md], 2026-10-02

A top bar in place of the sidebar, and a dashboard that reads as a schedule
and a map of the programme. No stored data, permission or setting changed.

**On upgrade.** No migration and no new setting. One new read-only endpoint,
`GET /api/controls/atlas/`, answers whoever may read the control register, in
their own workspace, and refuses an external auditor as the register does. Each
entry of `frameworks` in `GET /api/analytics/summary/` gains `id`,
`with_evidence`, `score` (the framework's own readiness score, null when
nothing in it is applicable) and `bands` (`ready`, `nearly`, `at_risk`,
`not_started`); every field that was there keeps its name and meaning. Scripts
that drive the interface will find the page title as the `<h1>` inside
`<main>` instead of in the bar, the Governance pages behind the Governance
menu, and Settings and Sign out in the account menu.

### Added

- **A lead schedule on the dashboard.** One row per framework: its controls
  and how many are not applicable, then applicable, implemented, in progress
  and not started controls, evidence linked, and readiness. A framework's
  readiness is its own score out of 100, the mean score of its applicable
  controls, not the share implemented. The total row quotes the programme's
  own figures instead of adding rounded rows, so its evidence figure matches
  the evidence coverage card and its readiness matches the headline score.
- **A coverage atlas on the dashboard.** Every control is one square, grouped
  by framework and drawn in register order, filled by status (never by colour
  alone: implemented solid, in progress half filled, not started an empty
  outline, not applicable hatched). Point at a square, or move to it with the
  arrow keys, and every control that answers the same crosswalk theme, in any
  framework, lights up while the rest dim. Select one to pin it and open its
  place card: status, readiness score and band, the controls it also answers
  (six listed, then a count) and a link to the control. Escape lets go. The
  field is one Tab stop. Above 600 controls it draws the four largest
  frameworks and offers a chip for each of the others.
- **Search from anywhere.** **Ctrl K** (**Cmd K** on a Mac) or the search
  field in the bar opens a palette over controls, documents and people. It asks
  only the list endpoints the pages already use, so it shows nothing your role
  may not list: an auditor is offered documents only.
- **Skip to content**, the first Tab stop on every page.

### Changed

- **One top bar replaces the sidebar.** The Workspace tabs (Dashboard,
  Analytics, Controls with its badge, Documents) sit in the bar beside a
  **Governance** menu that opens the ten governance pages, two columns with an
  icon, a live count where there is one and a line each. On one of those pages
  the bar names it. On the right: search, an **Appearance** menu (the four
  theme packs with a swatch and a line each, and the four accents, where the
  bar had loose accent dots), the demo and version label, the notification bell
  and the account menu with Settings and Sign out. The page's title and caption
  open the page instead of sitting in the bar. Under 768 pixels the tabs fold
  into a **Menu** button that lists every section. Every menu shares one
  keyboard model: arrow keys, Escape to close, focus handed back to its
  button. A left side menu appears only when the navigation holds sections
  beyond Workspace, Governance and Account; a standard installation has none.
- **The dashboard is rearranged.** The readiness panel sits beside the lead
  schedule, the atlas runs the full width below them, then Needs attention
  (reviews overdue, risk posture, evidence coverage and documents) and the
  compliance calendar beside the reviews coming up. Every figure the old
  dashboard showed is still on it: the Frameworks card became the schedule and
  the Documents card became a cell of Needs attention. A panel that cannot load
  says so and offers a retry, and a refused or slow atlas leaves the rest of
  the page standing.
- **The Settings section list stays in view** while a long section scrolls,
  where before it scrolled away with the page and left the column empty.

### Fixed

- **The dashboard summary scored the whole programme twice per request.**
  Recording the day's snapshot measured again what the summary had just
  computed. It now reuses the first pass, and a day that already has its
  snapshot is not measured at all. Each framework's counts and the evidence
  figure are one grouped query apiece rather than a query per framework, so
  the cost no longer grows with the number of frameworks installed.
- **The dashboard asked for more than it showed.** It read the whole
  `/api/frameworks/` list (the costliest request on the page, a few hundred
  queries) and a page of `/api/documents/` only for a framework count and a
  document total the summary already carries. Besides the calendar's own feed
  it now asks for the summary, the upcoming reviews and the atlas, which is one
  response in a fixed number of queries however many controls there are (about
  30 KiB for the three shipped libraries).

## [0.9.5mc], 2026-10-01

The rest of what the 0.9.5ma documentation audit found. Eight places where
the code still fell short of the documents are fixed, each with a test that
fails on 0.9.5mb, which closes every product defect the audit reported.

**On upgrade.** No migration. The Django admin no longer adds documents,
document versions or form templates, takes no file on any form, and shows
evidence packages, their rows, pins and grants read-only, as it now shows a
completed access review. An account moved out of the Auditor role stops
reading the packages issued to it at once. A `DEMO_PASSWORD` that does not
meet the password policy is refused when the demo accounts would be created:
the backend log says why and the stack starts without the demo. Demo
accounts that already exist are not affected.

### Fixed

- **A new version of a pinned document reached the auditor through a sealed
  package.** The package's reads and previews served the document's current
  file, so after the seal the auditor opened bytes the package never sealed
  while it still showed the sealed digest; only `/verify/` and the export
  said so. The package now serves the file it pinned: the document's own
  while it is current, then the archived version that kept it, and it
  refuses rather than serve anything else. The export carries the sealed
  bytes, and `/verify/` on a sealed package asks whether it can still
  produce them. Before the seal a new version is still drift that asks for a
  refresh.
- **Demoting an auditor left every package issued to them readable.**
  Conclusions stopped at once but reads went on until the grant expired,
  although SECURITY.md said demotion closes the grant. A grant bypasses
  folder permissions, and it now holds only for an active account in an
  auditor role. The test that asserted the old behaviour asserts this one.
- **The Django admin stored uploads unchecked.** Documents, versions, form
  templates and meeting minutes took a file there with none of the API's
  size, type, macro and malware checks, and the admin could clear a
  document's quarantine. It now takes no file and leaves the scanner's
  verdict alone; files arrive through the API.
- **The Django admin edited sealed packages.** Auditor conclusions, pinned
  digests and grants were all editable there, although the API refuses them
  to anyone at the assessed organisation. The admin shows them read-only.
- **A completed access review could be renamed or deleted.** Its rows were
  locked on completion, but the review itself answered PATCH and DELETE, and
  deleting it took every row. Both are refused once it is completed, in the
  API and in the Django admin.
- **Taking user management off a custom role could leave no
  administrator.** The last-administrator guard covered user edits only.
  Role edits now refuse a change that would leave the workspace without an
  active administrator.
- **`DEMO_PASSWORD` was not held to the password policy**, although it is the
  password of the demo superuser. A chosen one must meet it and is checked
  before any demo account is created; a generated one is sized from
  `PASSWORD_MIN_LENGTH`.
- **A single sign-on link made by hand never matched a provider whose issuer
  ends in `/`**, such as Entra ID's SAML entity id: `link_oidc_identity`
  stored the issuer without it, and sign-in looked it up as the provider
  spells it. It failed closed, so the account could not sign in through SSO.
  Both spellings are now one issuer, and one identity linked to two
  accounts is refused.

### Changed

- The built-in Viewer role's description says what the role does (reads the
  programme-wide records and the folders granted to it, adds notes to risks
  and edits the risks it owns) instead of "Read-only access to granted
  folders".
- The two-factor setup hint for an account with no password says to leave
  the password empty, which is what works; it suggested a backup code the
  account cannot have yet.
- `docs/ARCHITECTURE.md` described the audit trail as blind to the Django
  admin, which stopped being true in 0.9.5mb.
- The Audit log page says read-only rather than immutable, as the documents
  have since 0.9.5mb, and that it covers the Django admin too.

## [0.9.5mb], 2026-09-30

A security release from an audit that held every document to the code before
a partner's security review. Eleven places where the code fell short of what
the documents promised are fixed, each with a test that fails on 0.9.5ma, and
the documents now say what the product does.

**On upgrade.** No migration. Sealing and exporting an evidence package are
limited to `THROTTLE_PACKAGE_WORK` (6 a minute) per account, a limit that was
documented but never applied. The Django admin shows the audit trail
read-only and no longer deletes a workspace. On an installation serving
several organisations, the `signing` block of `/api/health/` names no key and
says `per_workspace`. Audit entries now record the client's address as
`NUM_PROXIES` says: set it as INSTALL.md describes if a TLS terminator sits in
front of the shipped nginx.

### Fixed

- **An authenticator secret the encryption key could not read accepted a code
  anyone could compute.** The unreadable secret read as an empty key, and the
  codes of an empty key are public, so an account whose ring had been lost or
  mistyped kept a second factor in name only. Every code is now refused while
  the secret cannot be read; backup codes still work.
- **With `BEHIND_TLS=true`, the Docker stack never finished starting.** The
  image's healthcheck calls `/api/health/` over plain HTTP inside the
  container, and the TLS redirect answered it with a 301, so the backend was
  never healthy and the worker, beat and nginx never started. The health
  endpoint now answers plain HTTP; everything else still redirects.
- **The Django admin could delete audit entries**, one at a time or with
  "Delete selected", and delete a workspace, which takes its trail with it.
  The trail is read-only there, as in the API, and a workspace is archived,
  not deleted.
- **A password set on the Django admin's password page ended no session and
  left no trace.** The hook meant to do both sat in a method that page never
  calls. It now revokes every session of the account, refuses its earlier
  access tokens and writes the event.
- **The package-work rate limit was never applied.** Sealing and exporting
  hash every pinned file, and `THROTTLE_PACKAGE_WORK` was meant to bound them,
  but the throttle read its scope from an attribute the view never set, which
  lets every request through. It now applies, per account, to both.
- **The audit trail recorded the proxy, not the client, behind a TLS
  terminator.** It took the last `X-Forwarded-For` entry whatever
  `NUM_PROXIES` said, so with a terminator in front of the shipped nginx every
  entry carried the terminator's address. It now finds the client exactly as
  the rate limits do.
- **Turning the authenticator app on or off, and regenerating backup codes,
  wrote nothing to the trail**, although adding and removing a passkey did.
  Each is now recorded.
- **A sign-in refused by the rate limit never reached the trail**, because
  the refusal comes before the code that records every other attempt. It is
  now recorded once per client a minute, so a flood of refusals is not a
  flood of writes.
- **Sign-ins to the Django admin, and what was saved there, were not in the
  trail.** Both are now, with the same fields as the API's entries (the field
  names of a saved form, never its values).
- **Settings › About and `/api/health/` showed a fingerprint no package
  carried.** Each workspace signs with a key derived for it, and both showed
  the installation's root key, which signs nothing; the Packages screen told
  operators to hand that fingerprint to auditors. About now shows the key of
  your workspace (`/api/signing-keys/current/`), and health names the key when
  the installation serves one organisation.

### Documentation

- Every document was held to the code: 262 corrections across the README,
  SECURITY.md, INSTALL.md, `.env.example`, the architecture and executive
  summary, the roadmap, the user guides and the test and contributing guides.
  They state limits plainly where the code has them (what the audit trail and
  the Django admin cover, what a backup holds, which settings the Docker stack
  ignores), and no longer promise per-workspace single sign-on.
- The six review records are one document, [REVIEWS.md](REVIEWS.md), with
  every finding's status at this release re-checked against the code.
  SECURITY.md lists every review and what kind it was.

## [0.9.5ma], 2026-09-29

Two fixes from an independent review of 0.9.5m.

**On upgrade.** One migration, `accounts` 0014, which changes one email
address on an installation from before 0.9.5l (the first item below).

### Fixed

- **An administrator made before 0.9.5l with the default address could be
  retired as demo data.** The entrypoint's old fallback address was
  `admin@example.com`, and the account belonged to no workspace until
  migration 0013 filed it in one, which is where the demo checks look: a
  superuser `admin` with an `@example.com` address counts as the demo
  administrator. The boot banner then advised `remove_demo_data`, which
  deactivates that account, takes the owner off its controls and deletes the
  readiness history from before today. Migration 0014 gives a superuser with
  a demo account's username (`admin` in practice), that address and no first
  or last name the address `createsuperuser` now falls back to,
  `admin@localhost`. The seeded demo administrator, who has a name, and every
  other account are left alone.
- **The sign-in page said "This installation has no accounts yet" whenever
  no account could sign in**, including when accounts exist and every one is
  deactivated. It now says no account can sign in, and offers creating an
  administrator or reactivating one on the server.

## [0.9.5m], 2026-09-24

The control register in the standard's own order, and two small things an
independent check of the published 0.9.5l found.

**On upgrade.** One migration: `compliance` 0008 gives every control a place
in its category and fills it in for the controls you already have, from the
framework files this release ships. Controls those files do not list come
after them, in the order they were created. `seed_frameworks` puts the places
back on every run, which the Docker entrypoint already does at each start.
Without `?ordering=`, `GET /api/controls/` follows the places.

### Fixed

- **The control register listed A.5.10 before A.5.2.** Controls sorted by
  their identifier as text, so ISO 27001 read A.5.1, A.5.10 ... A.5.19, A.5.2
  and PCI DSS read 12.1, 12.10, 12.2, while the folder tree beside them already
  read A.5.2 before A.5.10. Each control now keeps its place in its
  framework's file, the way categories already did, and the register, a
  framework's control list, the controls CSV, the evidence-link picker, the
  responsibility matrix and a vendor's shared-responsibility matrix follow it.
  A control added with no place goes last in its category.
- **`scripts/restore.sh` still printed a Compose status line for every
  container it stopped or started.** The 0.9.5l notes said it printed only its
  own progress, which was true of PostgreSQL's output and not of Compose's.
  It now asks Compose for quiet progress where Compose supports it, and errors
  still print. CI fails the restore if a container status line gets through.

### Changed

- The published images' documentation label points at `INSTALL.md` as of the
  commit the image was built from, not at the latest one, so `docker inspect`
  on an older image leads to the instructions for that image.

## [0.9.5l], 2026-09-23

A clean-install test of 0.9.5k, run three times: the core installed from
nothing the ways the README offers (Docker built from source, the published
images, both install scripts on Linux and on Windows, and by hand on bare
metal), each step taken as a stranger would take it from the documents alone.
Every defect reported was checked by a second reader and fixed, and each fix
was read again by someone other than its author. Each run confirmed the fixes
from the one before it, and between them they found what is below.

**On upgrade.** Two migrations: `accounts` 0013 repairs administrators that
`createsuperuser` left without a workspace, and `compliance` 0007 changes only
a label. Docker Compose 2.24.0 or newer is now required by the installers,
which the compose file already needed for its optional `.env`. A superuser's
password must pass the password policy, with no bypass, and a refused
`DJANGO_SUPERUSER_PASSWORD` now says so in the backend log. On Docker,
`DJANGO_ALLOWED_HOSTS` now adds to the stack's own names (`localhost`,
`127.0.0.1`, `backend`) instead of replacing them, so list only your public
host names. `GET /api/folders/` lists folders in clause order unless
`?ordering=` is given, and the paginated lists of controls, risks, vendors,
folder permissions and evidence packages have a fixed order. `test_mailbox`
sends through any `EMAIL_PROVIDER` and needs `--to` for all but `mailbox`.
The local development ports have their own variables, `CONFORMITI_DEV_PORT`
and `CONFORMITI_DEV_API_PORT`, so a Docker port setting no longer moves them.
With `DJANGO_DEBUG` off the backend now warns at start when `CACHE_URL` is
unset (the rate limits are then counted per process), and warns about
`NUM_PROXIES` only while it is unset.

### Fixed

- **`install.ps1` stopped on every run** since 0.9.5b: PowerShell names are
  case-insensitive, so a local `$demo` was the `-Demo` switch and assigning a
  string to it threw. Its helper for native commands also passed no arguments
  to npm when npm resolved to `npm.ps1`, which it does on a standard Node for
  Windows install. CI now runs the script on Windows PowerShell 5.1 and
  PowerShell 7, and `install.sh` on Linux.
- **An administrator made with `createsuperuser` could not use the Django
  admin.** The account had no workspace, so sign-in was accepted and `/admin/`
  sent it straight back. `createsuperuser` now files the account in the first
  active workspace, and migration 0013 moves the ones older releases made.
- **A refused `DJANGO_SUPERUSER_*` account was logged as "already exists"**,
  so an operator whose password failed the policy had no administrator and no
  reason. The entrypoint logs Django's reason, says when only one of the pair
  is set, and the boot banner says when no administrator exists yet. Its
  fallback address for that account is `admin@localhost`, not the demo
  administrator's; an `admin` an earlier release made with the old fallback
  counts as a demo account until its address is changed.
- **The sign-in page answered every refusal with "Incorrect username or
  password"**, including an address missing from `CSRF_TRUSTED_ORIGINS`. It
  names the real cause now, and on an installation with no accounts it says
  how to create the first administrator. `/api/health/` reports
  `first_admin_needed`.
- **The installers ignored `--demo`, `--no-demo` and `--port` on a second
  run**, because an existing `.env` won. They now rewrite the setting, move the
  local origins to the new port, and print each change. The Docker banner said
  the demo password "was printed above" when it was only in the container
  log; it reads the log and prints it. `install.sh --demo` on a retired demo
  said "unchanged" and now says the demo is retired. Both scripts read `.env`
  the way Compose does (quotes, comments, the last line wins), check Node
  against the frontend's own engines field (20.19+ or 22.12+), use `npm ci`
  when a lockfile exists, and refuse Compose older than 2.24.0 before they
  start. Windows PowerShell 5.1 no longer turns a native command's warning
  into an error.
- **Downloads carried the document's name with no extension**, so a PDF named
  "Access policy" saved as a file nothing would open. The download adds the
  stored file's extension (a `.tar.gz` stays whole), its content type, and a
  UTF-8 filename for names outside ASCII.
- **People with no first or last name showed as nobody.** That is every
  account `createsuperuser` makes. Controls, evidence links, risks, meetings,
  access reviews, vendors, the calendar, the dashboard, the controls CSV and
  the notification emails ("Hi ,") now fall back to the username.
- **Folders sorted A.5.10 before A.5.2.** The tree and the folder list use
  clause order.
- `bootstrap_demo --force` on a retired workspace left later
  `SEED_DEMO_DATA=true` boots doing nothing; the revival is recorded, so they
  refresh the demo again. `remove_demo_data` records each retirement in the
  audit log.
- `generate_folder_tree` wrote Windows line endings on Windows, so a fresh
  install there showed `compliance-data` as modified. The Django admin said
  "Control categorys". The development server's file watcher logged every
  file it polled when `LOG_LEVEL=DEBUG`.
- `frontend/package-lock.json` carried an old version number; the validator
  now checks it with the others.
- **On Docker, setting `DJANGO_ALLOWED_HOSTS` to your own host name kept the
  stack from starting.** The backend's health check calls `127.0.0.1:8000`,
  which the setting then refused, so the backend never turned healthy and
  nothing that waits for it started. The compose file now adds the stack's own
  names to yours, and CI runs the stack with a custom host name.
- **Some paginated lists had no order.** Django drops a model's default
  ordering on aggregated queries, so on PostgreSQL the controls, risks,
  vendors, folder permissions and evidence packages could repeat or skip rows
  from one page to the next. Each has a fixed order ending in its id, and the
  test suite now fails on any unordered paginated list.
- **Downloads came back as empty files behind anything but nginx.** With
  `DJANGO_DEBUG` off the backend hands stored files to nginx, and IIS, Caddy
  or waitress alone passed the empty hand-off to the browser, which saved a
  0-byte file. The browser now refuses it and says to set
  `MEDIA_INTERNAL=false`. Every download and export button reports a failure
  (several did nothing), and a refused download shows the server's reason.
- **Ctrl-C on `./install.sh` re-entered its own trap until bash crashed**,
  printing thousands of lines; it now stops the servers once and exits 0. A
  `.venv` left without pip (Debian or Ubuntu without `python3-venv`) is
  rebuilt on the next run instead of failing at every run. CI presses Ctrl-C
  and rebuilds such a `.venv` on every push.
- **The demo advice sent people to a command that refuses.** The boot banner,
  the seed output, both installers and the sign-in page said to run
  `remove_demo_data`, which refuses until an administrator of your own exists;
  they now say to create one first.
- The installers' Docker `.env` held a generated `CONFORMITI_SECRET_KEY` under
  a comment saying to leave it unset; new ones leave it unset, so the key lives
  in the secrets volume as the README says (an existing `.env` is untouched).
  The Docker banner asks you to create the first account only when none
  exists, and says to note the demo password at once, since recreating the
  backend starts a new log. `install.ps1` prints its commands in the
  execution-policy form, and both installers warn about Python above 3.14 as
  untested.
- `scripts/restore.sh` printed about sixty PostgreSQL notices and a result
  table for every sequence it set; it prints only its own progress, and says
  so when `.env` is missing. `scripts/backup.sh` on a machine without the
  Docker stack points to the bare-metal backup section. The `NUM_PROXIES`
  warning's advice was wrong for a single proxy. Local development logged a
  traceback for every 404 under `DJANGO_DEBUG`, and the test run printed
  tracebacks, warnings and seed output for things it does on purpose; a
  passing run is now quiet.
- **Retiring the demo left the demo's control programme behind.** After
  `remove_demo_data`, the register still claimed 62 controls implemented and
  87 owned by deactivated demo accounts. Retiring now clears the demo owners
  and puts back to Not started every status the seed set, except one you have
  changed since, removes the demo's readiness history, and says what it reset.
  Its report reads in the right tense for a real run and a dry run.
- **The interactive `createsuperuser` offered to bypass the password policy**
  and then refused the account, discarding what had been typed. It now says
  the policy has no bypass and asks for another password.
- **On Windows, the printed command to start the web app failed**: `npm run
  dev` resolves to a script the default execution policy refuses. The
  installer prints `npm.cmd run dev`. `-Test` and `-Reset` keep front-end
  packages that already match the lockfile, and refuse to reinstall them
  under a running dev server instead of leaving them half deleted.
- The installers add a moved dev web port to a `.env` they have just created,
  turn off the build attestation that made every Docker re-run recreate the
  containers, and label the banner's re-run as a rebuild, pointing upgrades at
  the README. Redis no longer leaves an anonymous volume behind on every
  `docker compose down`. An `OPTIONS` request no longer returns each view's
  internal description. The sign-in page gives the local and the Docker way to
  create the first administrator, Settings calls a superuser a superuser, the
  version reads `v0.9.5l` in lower case, and "SOC 2" stays on one line. Emails
  say "1 day" and "1 item needs", not "1 day(s)" and "1 item need".

### Changed

- **Docker publishes the API on `127.0.0.1:${CONFORMITI_API_PORT:-8000}`**, so
  a machine already using 8000 can move it. The default is unchanged.
  `DJANGO_SUPERUSER_USERNAME`, `_PASSWORD` and `_EMAIL` reach the backend from
  `.env`. `.env.example` leaves the Celery broker unset, which on Docker means
  the stack's own Redis and on bare metal a local one.
- The install documents were walked end to end and corrected where they
  disagreed with the product: the README's "Sixty-second install" is "Quick
  install" (the old link still lands); the Windows execution policy is
  explained where `install.ps1` first appears; the database settings are the
  `POSTGRES_*` variables the core reads, not `DATABASE_URL`; bare metal gains
  the PostgreSQL and broker steps it was missing; a published-images install
  is told how to keep using the images on every later command, restore
  included (with `CONFORMITI_VERSION` pinned to the backup's release, or the
  restored database is migrated forward to `latest`); production on Windows is
  stated as unsupported (Windows is for development and evaluation); test
  counts that went stale each release are gone.
- The second walk added what bare metal was missing: a "Backups on bare
  metal" section (the database, media, the evidence tree, the signing key and
  the field-encryption key), `CACHE_URL`, `BEHIND_TLS`, `NUM_PROXIES`,
  `MEDIA_INTERNAL` and `DJANGO_FIELD_ENCRYPTION_KEY_FILE` in the `.env` list,
  a service user with a home directory for npm, and the nginx template's
  edits (host name, the distribution's default site, TLS, the file aliases).
  It also added the published images' nginx override, the corrected "Moving
  the ports", and git, curl and `python3-venv` in the prerequisites, with
  Python 3.11 to 3.14 stated the same way everywhere.
- A third walk tightened the rest: `chmod 600 .env` on bare metal (it holds
  the secret key and the database password); a version pin moved in `.env`,
  not on the command line, when upgrading from the published images;
  installs and upgrades follow release tags; the route to PostgreSQL 16 and a
  current Node on Debian and Ubuntu; `generate_folder_tree` in the bare-metal
  steps; the health endpoint's real fields.
- Every Markdown file is free of em and en dashes, the release notes above
  included, and the validator now checks the documentation and the email
  templates for them.

## [0.9.5k], 2026-09-22

A code review of 0.9.5j and 0.9.5ja: twenty-six reviewers, each finding put to
a second reader told to refute it. 161 were reported, six were refuted, and
this fixes the rest, with each fix read again by someone other than the person
who made it. Several of the defects were introduced by 0.9.5j itself.

**On upgrade.** No migration and no new configuration. Three API behaviours
tighten: a meeting series' required-per-year must be a whole number from 1 to
52; deleting a package grant that is already revoked is refused instead of
overwriting the original revocation; and the calendar's list and detail
routes withhold a linked document the reader cannot open, as its feed does.
`PASSWORD_MIN_LENGTH` now reaches the screens that advertise it.

### Fixed

- **Six notification emails signed off with a stray comma**, the side effect
  of 0.9.5j's dash sweep, and the vendor questionnaire invite told its
  recipient the link was "personal to this request , please do not forward
  it". Every email, HTML and plain text, reads as written now, and a test
  renders them all.
- **A vendor matrix cell holding only a dash stopped importing as not
  applicable.** The same sweep rewrote a character the importer recognises in
  spreadsheet cells, not a message. It is back, written as an escape so no
  future sweep can reach it, with a test.
- **The document table did not fit a 1366 by 768 screen**, although 0.9.5j
  said it did; it does now, with its row actions inside the panel. Those
  actions are a real menu that works from the keyboard. The folder list, the
  search and the counters say when they failed to load instead of reading as
  empty or zero, and Mark reviewed states exactly what it will change and
  stays open with the reason when it is refused.
- **Completing an access review deactivates the accounts marked Revoke and
  ends their sessions**, and its confirmation now says so. It no longer counts
  your own row, which is always skipped. What was deactivated and what was
  skipped is shown afterwards instead of being discarded.
- **Switching audit packages quickly could show the previous package's
  grants and controls.** The revoke dialog promised that issuing access again
  would restore it, which the API refuses; it now says what does. The
  add-controls picker stopped fetching every framework on each page render.
- **Error panels said "the request did not come back" when the server had
  answered**, so a refusal read as a lost request that a retry would fix. The
  panel now takes the server's reason, and the documents page, the control
  register and the audit trail pass it.
- **The password minimum was hard-coded as 12 on every screen**, while the
  server enforced whatever `PASSWORD_MIN_LENGTH` said. The setting is exposed
  and the account, users and new-user screens use it.
- Pressing Register on the vendor register a second time closed the form and
  threw away what had been typed; the button now opens the form and nothing
  else. Compact sidebar labels overlapped their neighbours instead of
  truncating. A dialog snatched focus back whenever its page re-rendered, and
  never focused a field that arrived after it opened. The document viewer
  did the first too, and a failed download there was silent.
- Smaller: meeting series descriptions can be edited; removing a board you are
  not viewing leaves your view alone; the calendar only offers Mark reviewed
  and a document link on review entries that name a document; analytics ranks a
  framework with nothing applicable last instead of as 0%; long names no
  longer spill over their neighbours on the calendar and analytics; the audit
  trail's failed load offers a retry rather than "Show all time"; a champion
  group's rename and a membership edit show the saved value at once.

### Changed

- **CI fails on an undeclared name in the frontend.** Vite builds an
  undeclared identifier as a global, so a handler passing a setter that does
  not exist builds, deploys and throws on the first click. `tools/jscheck.mjs`
  parses every source file with the parser Vite already ships and checks
  every name resolves.
- The laptop-width browser test measures the tables themselves. The old one
  checked that the page did not scroll sideways, which was already true
  before the fix, so it passed on the broken code. Several other tests
  asserted less than their names promised and now assert it.
- The README and the install guide pointed operators at 0.9.5i images; they
  name 0.9.5j, the newest release with published images.

### Corrections to the 0.9.5j notes

- Five screens gained the shared error panel in 0.9.5j, not nine: audit
  packages, the request list, vendors, the responsibility matrix and
  documents. The dashboard and the calendar gained a retry. The control
  register and analytics already had both.
- Of the "eight irreversible actions that took one click", deleting a meeting
  minute was new rather than newly confirmed, and marking a document reviewed
  on the Documents page, which did gain a confirmation, was left out. The
  dashboard's review queue and the calendar still mark a document reviewed in
  one click.
- "No API change" was not quite true: each row of a Jira board's issues now
  carries a `url`, the issue's link built from the configured site address,
  so anyone who can read the board sees that address.
- The document table's fit and the documents counters' dash, both claimed,
  arrived in this release rather than in 0.9.5j.

## [0.9.5ja], 2026-09-20

### Changed

- The vendor register's button says "Register". The panel above it is already
  called "Vendor register", so the noun was on screen twice and the button
  wrapped onto two lines in the column it sits in. Its accessible name keeps
  the full phrase, which is what a screen reader announces.

## [0.9.5j], 2026-09-20

A user-experience release. Three read-only analysts walked every screen the way
a person uses one, arrival, list, primary action, form, destructive action, and
what follows success or failure, and returned 172 findings. The best of them
shipped in 0.9.5d. This closes the sixty-nine that were still open against the
core's own screens. Nothing to do on upgrade: no migration, no configuration
change, no API change.

### Fixed

- **A screen that could not load its data said there was none.** Nine screens
  turned a failed request into an empty state, so a request list that did not
  arrive read as "Nothing requested yet", a responsibility matrix that failed
  read as "No controls match", and a vendor whose detail failed showed a
  spinner for ever. All nine now say what could not be loaded and offer to
  try again, and the summary counters beside them show a dash rather than a
  confident zero. Six of them do it through the shared `LoadError` panel:
  the control register, audit packages, the request list, vendors, the
  responsibility matrix and documents. The dashboard, the analytics and the
  compliance calendar keep their own panels, because each sits inside a
  surrounding frame that has to stay drawn.
- **Irreversible actions that asked nothing now ask.** Completing an access
  review freezes an attestation for good and took one click; revoking a live
  auditor grant cut somebody off mid-fieldwork with no dialog, while Withdraw
  beside it asked for a reason. Those two, plus removing a control from a
  draft package, removing a champion from a group, deleting a meeting minute,
  removing a party from a control, removing a Jira board and submitting a
  vendor questionnaire, all pass through the product's own confirmation dialog
  now. The questionnaire's says how many questions are still blank.
- **A click outside a dialog discarded what had been typed into it.** That is
  the one failure the text dialog exists to prevent, so it no longer closes on
  an overlay click. The plain dialog still does, because a dialog with nothing
  typed in it has nothing to lose.
- **Three screens were unusable at laptop width.** At 1366 by 768 the access
  review's decision and justification columns, the two a reviewer uses on every
  row, sat past the right edge; so did the document table and the vendor
  responsibility matrix. All three fit now.
- **Buttons that led nowhere.** The dashboard's "Resolve now" promised to
  resolve overdue reviews and opened a folder picker that has no notion of
  them; it points at the review queue on the same page. The risk register's
  footer promised a delete no screen offered. A compliance calendar entry named
  a document and would not open it. "No controls match" offered no way to clear
  the filter that caused it.
- **Records that could not be corrected.** A meeting series, a champion group
  and a group membership could be created and never edited, so a typo was
  permanent. All three are editable, and a meeting minute can be deleted with
  the consequence spelled out. Attestations and sealed packages stay immutable:
  those are evidence.

### Changed

- **Sidebar labels match the pages they open.** Responsibility is
  "Responsibility matrix", Groups is "Champion groups", and the page that the
  menu calls Settings no longer calls itself Account.
- **The sidebar folds.** A long sidebar ran past the height of a laptop
  screen, so sections collapse and remember it, and the section holding the
  current page is always open. The compact navigation labels its icons.
- **The dashboard, the analytics and the calendar can be retried** after a
  failure, instead of needing a full browser reload.
- Analytics sorts frameworks worst first and pages them, rather than listing
  twenty-five at full height. The audit trail's empty state describes the
  filter you applied rather than the unfiltered case. A control's evidence
  picker is a filterable list rather than a native multi-select with a
  control-click hint. The passkey removal explains what the password field is
  for instead of hiding it in a tooltip. The sign-in page says what to do about
  a forgotten password.
- **Thirty-five messages a person can read carried an em dash**, and none do
  now: the standalone verifier an auditor runs against a sealed bundle, the
  daily digest subject, six email templates, the malware-scanner alert, and a
  scattering of API refusals. Found with the parser rather than with grep,
  because one of them was written as an escape and no byte search would have
  seen it. Comments and docstrings are a separate sweep and are untouched.
- A click outside a confirmation on the champion groups page reported success
  when the removal had failed, and a refused deletion showed the raw HTTP
  message instead of a sentence. The sidebar section holding the page you are
  on no longer offers a collapse control that cannot do anything, and "Clear
  filters" on the control register clears the framework as well.

## [0.9.5i], 2026-09-19

A sixth review, three findings, two of them defects in fixes 0.9.5h shipped
the same day. All three are fixed here with a test apiece. Nothing to do on
upgrade: no migration, no configuration. Details in
[REVIEWS.md](REVIEWS.md).

### Fixed

- **Filtering a list by a person said whether that person exists.** 0.9.5h
  stopped an external auditor naming an account when raising a request and
  left the filter on the same collection open: a foreign-key filter validates
  the id, so one that belongs to somebody answered 200 and one that belongs to
  nobody answered 400. The document register and the audit trail took a
  person's id the same way, and the trail is readable by an issued auditor
  with no live grant. All three filter on the number now, so an id nobody
  holds returns an empty page exactly as a person with no rows does. Filtering
  by a real id is unchanged. The auditor-surface suite walks every readable
  collection and refuses a filter that validates a person, the way it already
  walks the action routes.
- **The backup could not set the mode it reported.** The archives are written
  by a container running as root, so on Linux they land `root:root 644` and
  the `chmod` 0.9.5h added ran afterwards as the operator and failed. `|| true`
  hid that, and the script printed "mode 600" regardless. The mode is set
  inside the container that writes the file now, and the directory `chmod` no
  longer hides its own failure. The static validator refuses a backup script
  that does either.
- **A questionnaire link that is not open returns its state and nothing
  else.** 0.9.5h removed the vendor's name, the sender and the private
  message, and left the timestamps, so a dead link still said when the vendor
  filed. The changelog sentence claimed otherwise; the code now matches it.

## [0.9.5h], 2026-09-18

A security release, closing a fifth independent review. It found fourteen
things; thirteen are fixed here with a test apiece and one is deferred with
its reasoning written down. Details, including the two places where the
reviewer's suggested fix would have reintroduced an older defect, are in
[REVIEWS.md](REVIEWS.md). One behaviour change is worth knowing about
before you upgrade, and it is the third item below.

### Fixed

- **Signing in minted a refresh token before the second factor.** The login
  serializer authenticated and issued in one call, so a correct password with
  no code left a 7-day refresh token in the database, and moved `last_login`,
  for a session no factor had authorised. The browser never received it: a
  database dump, a read replica and the Django admin did, and unlike the TOTP
  secret stored beside it a signed token needs no key to use. Tokens are now
  issued after the factor is accepted, and nothing is written on a challenge
  or a wrong code.
- **An issued auditor could read the staff directory one name at a time.**
  `/api/users/` refuses them, but the assignee field on a request-list line
  accepted any account in the workspace and answered with that person's name,
  so sequential ids returned the directory. An auditor now names nobody: they
  raise the request, and the organisation routes it, which is how a request
  list works anyway. An unknown id and a real one are refused identically.
- **An auditor role could also hold capabilities, and they took effect.** The
  shipped Auditor role is read-only and locked, but a custom one could be
  given `view-all` or the folders capability beside it, and the capability
  checks in folder and package access run before the auditor cap. Such an
  account could be issued an engagement and then read every folder and every
  package on the installation, drafts included, with no grant at all. A
  capability now confers nothing on an auditor, wherever it is read from.
  **This changes behaviour for anyone who did that deliberately**: the flags
  are left exactly as configured, nothing is migrated or stripped, but they no
  longer grant anything, and the combination is refused on new roles. If you
  were using the auditor role to give staff access, those people need an
  ordinary role.
- **A client could tell the server it was on https when it was not.** The
  proxy header was trusted whenever `DEBUG` was off, which includes the
  shipped stack, where nginx serves plain HTTP. Nothing was stolen, because
  cookie flags follow `BEHIND_TLS`, but absolute URLs came out as https, which
  is not the address an OIDC redirect or a SAML ACS was registered at. It is
  trusted now only when `BEHIND_TLS` says a terminator exists.
- **The production checklist put every visitor in one rate-limit bucket.**
  Step 2 says to terminate TLS in front of nginx and never mentioned
  `NUM_PROXIES`, so after following it the throttles keyed on the
  terminator's address: one unauthenticated caller could spend the
  installation's login budget for everybody. It is in the checklist and in
  `.env.example` now, and the stack warns at boot if `BEHIND_TLS` is on and
  it is still 1.
- **Two more addresses the outbound guard let through.** `fec0::/10` is
  deprecated site-local unicast that Python reports as global, so every rule
  missed it; and a URL naming a literal address was not checked at all when an
  HTTP proxy was configured, because a proxy resolves names and the check was
  skipped wholesale. The Jira base URL is the caller that matters: it takes
  any public host, and whoever can manage users can set it.
- **Signing out was the one cookie endpoint with no CSRF check.** 0.9.5f put
  the check on the three that set the auth cookies and missed the one that
  clears them, which is the endpoint whose whole purpose is the case where the
  access cookie is gone, so the check inside cookie authentication never runs.
  The effect was a forced sign-out, not a takeover.
- **A sealed package published its recipient list.** The grant collection
  filters a recipient to their own row on purpose; the package payload
  returned every live grant with names and expiry, so two audit firms issued
  the same package saw each other's people. An auditor sees their own row now.
- **Changing the Jira host kept the saved token and sent it there.** An empty
  token field means "keep the saved one", which is right for the same host and
  wrong for a new one: a second administrator could point the integration at
  themselves and collect the credential. Moving the host now clears the token
  and disables the integration until a new one is supplied.
- **An external auditor could edit a document they owned.** Folder writes are
  capped at view for an auditor; document writes took the owner short-circuit
  first. Ownership no longer overrides the cap.
- **A dead questionnaire link still named everyone on it.** Draft answers were
  cleared when a link expired, was revoked or was submitted; the vendor's
  name, the organisation's name, the sender, the address it went to and the
  private message were still returned to whoever held the URL. A link that is
  not open says only that.
- **The CSV guard read past its own rule.** A cell starting with whitespace
  and then `=` was not prefixed, and a spreadsheet ignores that whitespace.
  The value itself is still stored exactly as written: an export is evidence.
- **The backup wrote the key ring world-readable.** `secrets.tgz` holds the
  signing key, the field-encryption ring and the package-signing key, and the
  archive was created 644 by a container running as root. The script now sets
  a umask and the files to 600 in a 700 directory.

### Deferred

- **A passkey cannot yet be used as proof to change a factor.** Re-authenticating
  takes a password, an authenticator code or a backup code, which an account
  with only a passkey and no spent codes does not have. Accepting an assertion
  here properly means a two-step ceremony with stored challenge state, origin
  and clone detection, the same machine as signing in; anything less would be
  a new way around the check rather than a fix for it. Enrolling a first
  passkey issues backup codes, and an administrator's MFA reset remains the
  recovery path. REVIEWS.md carries the reasoning.

## [0.9.5g], 2026-09-18

One fix, in the image rather than in the application: a `docker run` of the
0.9.5f image answered every request with a redirect to https. Nothing to do on
upgrade, and nothing changes for an installation started with `docker compose`,
which was never affected.

### Fixed

- **The published image redirected plain HTTP to https and nothing answered
  there.** `BEHIND_TLS` defaults to "not DEBUG", so 0.9.5f pinning `DEBUG` off
  in the image turned `SECURE_SSL_REDIRECT` on with it, and a container run on
  its own became a 301 to a port with nothing behind it. The compose file this
  image is built for sets `BEHIND_TLS=false`, because it serves plain HTTP on
  the LAN until an operator puts TLS in front of it; the image now defaults the
  same way, for the same reason. Set `BEHIND_TLS=true` once TLS is terminated
  ahead of it, exactly as INSTALL.md's production section already says.
- **A redirect is no longer mistaken for a working server.** `curl -f` fails on
  a 4xx or a 5xx and succeeds on a 3xx, so the container's own healthcheck and
  every boot check in both workflows accepted that 301 and called it healthy.
  All of them now require a 200.

The `0.9.5f` images on the registry predate this and redirect on plain HTTP.
They run correctly under compose, which sets the variable; use `0.9.5g` or
`latest` for anything else.

## [0.9.5f], 2026-09-18

A security release, closing a fourth independent review. It found fourteen
things; all fourteen were real, and all fourteen are fixed here with a test
apiece. Details, including what was deliberately not done, are in
[REVIEWS.md](REVIEWS.md).

Four changes are visible before you read the list. Turning on the authenticator
app now asks for your password, as adding a passkey already did. Your email
address is an administrator's field: the account page shows it and no longer
edits it. Legacy Office files (`.doc`, `.xls`, `.ppt`, `.rtf`) are refused as
evidence, as the macro-enabled formats have been since 0.9.5b. And in cookie
mode, an API client that signs in must fetch `/api/auth/config/` first, which
is what hands it the CSRF token the login endpoint now requires; the interface
already did this.

### Fixed

- **A hijacked session could make the attacker's authenticator the one your
  account needs.** Enrolling an app took nothing but a live session, while
  adding a passkey has asked for the password since 0.9.5. So a stolen cookie
  could enrol its own authenticator, collect the backup codes it returns, and
  leave the real owner needing the attacker's phone to sign in. Setup,
  verification, disabling and backup-code regeneration all ask for the same
  proof now: the password, or a code from a factor you already hold.
- **An account with no password could not remove a factor.** The other side of
  the same code: removal insisted on `check_password`, which is always false
  for an account provisioned through an identity provider, so the owner of a
  passkey their authenticator had flagged as cloned could not take it off. A
  backup code proves the same thing and is now accepted.
- **A self-edited email address decided who single sign-on linked to.** With
  `OIDC_LINK_BY_EMAIL` on, which is the default, a provider binds its subject
  to whichever local account holds the address it asserts. Any signed-in
  account, the issued external auditor included, could set its own address to
  a colleague's, and that colleague's first sign-on would land in it. Email is
  no longer a self-service field, and two accounts in one workspace can no
  longer share an address, which is what made a provider give up with
  `ambiguous_email`.
- **The published image booted with `DEBUG` on.** The code's default is on,
  because the code's usual caller is a developer running `manage.py
  runserver`. Compose and both installers set it explicitly, so the images
  0.9.5e started publishing were the one caller that reached that default: a
  `docker run` came up with the browsable API, session authentication on every
  route, and `MEDIA_ROOT` served around the X-Accel check. The image pins it
  off, CI boots the image and fails if the banner or the browsable API says
  otherwise, and the validator refuses a Dockerfile that does not pin it.
- **An issued auditor could read the Jira backlog.** `permission_classes` on
  an `@action` replaces the viewset's pair rather than adding to it, so the
  issues proxy dropped the check that refuses an external auditor and served
  any board id with the stored API token. The auditor-surface suite now walks
  every action as well as every collection, and two self-service routes are
  named as deliberate exceptions.
- **Legacy Office is refused as evidence.** 0.9.5b blocked the macro-enabled
  OOXML names and looked inside the zip for a VBA project. A `.doc` is not a
  zip: it is an OLE2 compound file whose macros live in a stream, so none of
  that reached it. The signature decides now, not the extension, so the same
  file renamed to `.dat` is refused too; a packaged OLE object inside a
  `.docx` goes with it, while an embedded worksheet still uploads.
- **The cross-workspace username check never left the workspace.** A tenant
  queryset carries `workspace_id = ActiveWorkspace()`, which resolves when the
  query runs, so one built before entering `unscoped()` compared the column to
  NULL and matched nothing. A name taken in another organisation therefore
  passed the check, hit the database's global constraint, and returned a 500,
  which is the disclosure the check was added in 0.9.4 to remove.
- **A password reset now ends the session, not just its ability to renew.**
  Blacklisting reaches refresh tokens, so the access token in the hijacked tab
  kept answering for up to an hour after the reset meant to end it. Each
  account carries the moment its sessions were ended, and an access token
  issued before it is refused. This applies to the three recovery paths: you
  changing your own password, an administrator setting one, and an MFA reset.
  The Django admin's own password form does it too, which it never did.
  Signing out is unchanged: it revokes every refresh token, as it has since
  0.6.1, and does not reach across and close the session on your other
  device.
- **Signing in was not CSRF-protected in cookie mode.** The check runs inside
  cookie authentication, so it only ever guarded a request that already had a
  session, and the two endpoints that *set* the cookies have none by
  definition. A cross-site form post could therefore sign a visitor's browser
  into the attacker's account, and on this product the next thing they upload
  is evidence. Login, refresh and SSO redemption check it themselves now.
- **A SAML bearer confirmation must carry `NotOnOrAfter`.** 0.9.5b made
  `Destination` and `Recipient` required and left this one honoured when
  present, so an assertion that omitted it fell back to the `Conditions`
  window, or to an hour. Once the replay row is pruned, the same assertion
  posts again.
- **The published-keys route no longer lists organisations that have left.**
  An installation with one active workspace and any number of archived ones
  took the single-tenant path, where the answer was every key on the server
  with its workspace slug attached. A slug nobody recognises now answers
  exactly as an organisation that exists and has never signed anything.
- **The boot banner told the truth.** Its own defaults read `DJANGO_DEBUG` and
  `SEED_DEMO_DATA` as on while the code it described defaulted them off, so a
  plain `docker run` announced demo accounts with a published password that
  were never seeded.
- **`docker build` on a developer's machine cannot bake their keys into an
  image.** `.dockerignore` excluded the database and the virtualenv, not the
  field-encryption ring or the package-signing key the local installer leaves
  in that directory. 0.9.5e started publishing that image.
- **nginx no longer overwrites the scheme an outer proxy reported.**
  `X-Forwarded-Proto $scheme` is always `http` inside this container, so a TLS
  terminator in front of it was contradicted: `BEHIND_TLS=true` issued Secure
  cookies while the request looked insecure, and `SECURE_SSL_REDIRECT` could
  redirect to a URL that arrived back the same way.
- **An IPv4-mapped address is checked as the address it is.**
  `::ffff:100.64.0.1` is `100.64.0.1` in IPv6 clothing, and every rule in the
  outbound check missed it, including the carrier-grade NAT range that hosting
  providers put tenant networks in.
- **The OpenID Connect client goes through the outbound guard**, like every
  other server-side request since 0.9.5b. The issuer is the operator's own
  setting; the token and userinfo endpoints are the provider's answer, so a
  provider that is hostile or interfered with chose where this process
  connected next.
- **The installers write `.env` as mode 600.** It holds a signing key and two
  service passwords, and it was written with whatever the umask allowed.

## [0.9.5e], 2026-09-18

The stack is published as container images. Doing so found that the backend
image could not start on its own, which is fixed here. Nothing to do on
upgrade: no migration, no configuration.

### Fixed

- **The backend image exited after applying its migrations** when it was run
  without `SEED_DEMO_DATA` in its environment. The entrypoint runs under
  `set -u`, and the branch that says the demo dataset is being skipped read
  the variable bare, so the one path that reaches it, an image started with
  nothing set, was fatal. Nothing in this repository could reach it: the
  compose file sets the variable explicitly, both installers write it, and
  the image test in CI passed it, so the failure needed a plain `docker run`
  to appear. CI now boots the image twice, once with an empty environment.

### Distribution

- **The stack is published as container images**, so an installation no longer
  has to build one: `ghcr.io/dboudreau00/conformiti-backend` and
  `ghcr.io/dboudreau00/conformiti-frontend`, for `linux/amd64` and
  `linux/arm64`, tagged with the version, the commit, and `latest` for the
  newest release. `docker-compose.ghcr.yml` runs them in place of the four
  services that would otherwise be built, changing nothing else about the
  stack. Building from source stays the default path and is still what the
  README opens with. The images are built from the same two Dockerfiles by
  `.github/workflows/packages.yml`, which pulls what it pushed and boots it
  before the run may pass, and the version an image reports on
  `/api/health/` is read out of the source at build time.

## [0.9.5d], 2026-09-18

A user-experience release. The screens were laid out when a workspace held
three control libraries; an installation can now hold twenty-five and a few
thousand controls, and several of them did not survive the difference.
Nothing to do on upgrade: no migration, no configuration.

### Fixed

- **The "Test every (days)" field could not be typed into.** It was a
  controlled input whose change handler did nothing, so React restored the
  previous value after every keystroke and the interval stayed API-only. It
  now accepts a value, refuses one outside 1 to 3650 with a reason, and saves
  on blur.
- **A workspace with no folders had no way to make one.** The Documents page
  told every reader to run a management command, while the upload button was
  disabled and the subfolder form needed a folder that did not exist. Anyone
  who can manage folders now creates the first one on the page; everyone else
  is told who can.
- **Issuing an audit package to an auditor dead-ended** when no account held
  the Auditor role: an empty picker and a button that never enabled. The form
  now says what is missing and where to fix it, and distinguishes that from a
  list that failed to load.
- **The document list 500'd on SQLite** once a page of documents carried more
  than about a thousand control links (0.9.5c fixed the query; this release
  carries it).

### Changed

- **Long lists have a ceiling.** The control register and the responsibility
  matrix render a hundred rows with "Show 100 more" rather than mounting
  every one of a few thousand, and the framework filter on the Controls page
  collapses to five with "+N more". The dashboard's framework card and the
  About page's framework list show eight with "Show all".
- **Framework names come from the library, not a hard-coded list of three.**
  The responsibility matrix and the vendor matrix showed twenty-two of
  twenty-five frameworks as raw keys such as `nist_csf_2`, on a screen that
  is shared with the vendor. Their framework filters are now a select rather
  than a strip of twenty-five chips.
- **Finding a control is a search, not a scroll.** The three places that
  offered a native dropdown of every control (linking a document, assigning a
  responsibility, relating a risk) take a reference or a few words instead.
- **Every destructive action asks in the product's own dialog.** Deleting a
  user or a folder, resetting two-factor, archiving a workspace, withdrawing
  a request and removing a vendor's report used the browser's prompt, which
  cannot be worded carefully and is dismissed by one keystroke.
- **A failed load says so.** The control register showed "No frameworks
  available, seed a framework" when the request had simply failed; it now
  reports the failure and offers to try again.
- **A panel header renders the controls it is given.** Buttons and badges
  passed to a header inherited its caption typography and came out in a
  letter-spaced monospace face.
- **The workspace name appears only when it means something**: on an
  installation with more than one workspace, or while a superuser is viewing
  another organisation's. A single workspace called Default read as an empty
  section under the logo.
- **The product is called Conformiti.** The sign-in page and the sidebar
  carried a "SOC 2 · ISO 27001 · PCI" tagline from when those were the only
  three libraries, and the dashboard and controls captions said the same.
- The release validator no longer misreads a string that follows `return`,
  which made a balanced file look unbalanced.

## [0.9.5c], 2026-09-17

A maintenance release with one fix. Nothing to do on upgrade beyond pulling
the image or the checkout; there is no migration.

### Fixed

- **The document list answered 500 on SQLite once the content grew.** The
  list prefetched each document's control links and then, in further
  queries, the control, category and framework behind every link. On SQLite
  Django expands that forward-key prefetch into one OR clause per related
  row, and SQLite refuses an expression deeper than 1000, so a page of
  policies mapped into many libraries (thousands of links on an installation
  with many frameworks loaded) failed for exactly the installations with the
  most content.
  PostgreSQL ran the same query in one very wide statement. The links are
  now prefetched with their control, category and framework joined in: one
  query on every backend, and a regression test with 1,200 links on one
  document.

## [0.9.5b], 2026-09-15

A security release, closing a third independent review. It found nine things;
all nine were real, and all nine are fixed here with a test apiece. Details,
including what was deliberately not done, are in
[REVIEWS.md](REVIEWS.md).

Two changes need a word before you upgrade. Chat webhook URLs are no longer
returned by the API to anyone, so the settings form shows whether a channel is
configured rather than its URL, and a stored one may only address a host Slack
or Teams actually issues webhooks on. And the demo dataset is no longer seeded
by default.

### Fixed

- **Chat webhook URLs are no longer readable by everyone in the workspace.**
  An incoming-webhook URL is a credential: whoever holds it can post into the
  channel as the app. Both were returned on a read that any signed-in
  account could make, the issued external auditor included. They are now
  write-only, reported as "configured" or not, and the rest of the
  organisation's record (its reminder mailbox, its headcount) is shown only
  to an operator.
- **A webhook URL is checked against the host it claims to be.** The Slack
  check was `"hooks.slack.com" in url`, which accepts
  `hooks.slack.com.attacker.example`, a URL with the name in its query
  string, and one with it in the credentials before the `@`. Teams had no
  check at all. Both now match the host label by label, refuse credentials in
  the URL, and refuse a port of the sender's choosing.
- **The server no longer follows a webhook redirect.** Posting went through
  bare `urlopen`, which resolves whatever it is given and follows redirects,
  so a stored URL could bounce the request to Redis, the database or the
  cloud metadata service from inside the deployment network. Webhooks now use
  the same checks the Jira client has had since 0.9.2, which have moved into
  one shared module: the host must resolve to a public address, the
  connection is pinned to the address that was checked, and a redirect is
  refused and recorded rather than followed. That module also refuses
  carrier-grade NAT space, which the standard library does not call private.
- **Webhook URLs are encrypted at rest**, like the TOTP secret and the Jira
  token, and bound to their own row so a ciphertext copied into another
  organisation's record does not decrypt. The same rule now lives on the
  model, so the Django admin cannot store a URL the API would refuse.
- **Macro-enabled Office documents are refused as evidence** (`.docm`,
  `.xlsm`, `.pptm` and the rest), along with `.mhtml`. A macro-bearing file
  renamed to `.docx` is refused too: the container is opened and checked,
  because the extension is the uploader's word for it.
- **A questionnaire link can no longer be pointed at another host.** The link
  carries a bearer token, and its address fell back to the `Origin` header
  when `PUBLIC_URL` was unset, which is the shipped default. Off DEBUG the
  send is now refused with a message naming the setting, rather than mailing
  a vendor a link to someone else's copy of the page.
- **A SAML response must say where it was meant to go.** `Destination` and the
  bearer confirmation's `Recipient` were compared when present and accepted
  when absent, so dropping the attribute skipped the check. Both are now
  required. Single sign-on with `DJANGO_ALLOWED_HOSTS=*` also now requires
  `SAML_ACS_URL` and `OIDC_REDIRECT_URI` to be pinned.
- **Signing out revokes the refresh token when the access cookie has
  expired.** The refresh cookie's path is `/api/auth/token/`, so the sign-out
  endpoint never received it and could only clear the browser. The same
  endpoint is now also served inside that path, where the cookie arrives.
- **The signing-key directory no longer confirms which organisations exist.**
  An unknown workspace slug gets the same answer as no slug at all.

### Changed

- **The demo dataset is no longer seeded by default**, in compose, in the
  entrypoint and in both installers. An installation carrying it announces
  that on its own sign-in page, which is right for a tour and wrong for a
  deployment. Ask for it with `SEED_DEMO_DATA=true`, or `--demo` / `-Demo`.

## [0.9.5], 2026-09-09

The feature-complete release of the open-source edition, and the close of a
second independent review. Everything it found that was real is fixed here
and covered by a test; further public releases are maintenance.

### Fixed

- **Reminders are sent at most once, and never lost.** The document and PBC
  scans claim a reminder with a conditional update before sending it, so two
  workers (or a retry after a crash) cannot both mail the same window, and a
  failed send hands the claim back so the next scan tries again.
- **Changing a document's cadence resets its review clock.** Editing the
  cadence or the last-reviewed date recomputes the next review date and
  clears the reminders already sent for the old one, instead of leaving a
  document silently on the wrong schedule.
- **An administrator's password reset signs the person out everywhere.** Every
  refresh token is revoked and the change is written to the auth trail.
- **Completing an access review applies its revocations.** Rows marked
  *revoke* now remove the folder grants and role memberships they name; the
  response says what was applied.
- **Folder tree in constant queries.** The tree computed effective access one
  folder at a time; a hundred seeded folders cost a few hundred queries per
  page load. One pass now, whatever the size.
- **Package lists no longer query per row** for control and evidence counts.
- **Public signing keys need a workspace name** on an installation with more
  than one; the endpoint used to answer for whichever came first.
- **Seeding reaches every workspace at boot.** `seed_frameworks
  --all-workspaces` runs from the container entrypoint, so a release that
  adds a role or a control no longer leaves every organisation but *Default*
  on the previous library until someone remembers.
- **The bundle verifier says "unsigned" and means it.** An unsigned bundle
  exits 3 rather than passing as verified; `--allow-unsigned` accepts it on
  purpose.
- **Redis cannot evict the queue.** The compose stack ran Redis under
  `allkeys-lru`, which could drop queued reminder mail under memory pressure;
  it is `volatile-lru` with more room, behind a password (`REDIS_PASSWORD`).
- **The README's backup command named a database user that does not exist.**
  Replaced by scripts that ask the containers (below).

### Added

- **Readiness score on the dashboard.** The headline number is the mean of
  the per-control score the register already gave each control
  (implementation, an owner, evidence, its freshness, a test, less open
  risks), with the four readiness bands beneath it; the implemented share is
  still shown. Daily snapshots record the score from now on, and the trend
  line switches to it once two are in.
- **Record a test on a control.** Last tested and the test interval are edited
  on the control, and feed the score.
- **Controls added to a package from the page.** A picker by framework and
  text, with the evidence already linked to each control pinned in one
  request and a plain report of what could not be pinned because the
  assembler cannot see it; controls can be taken back out of a draft.
- **Document search** across every folder the person can see, with a jump to
  the folder.
- **Dialogs of the page's own** for every question that was a browser prompt:
  the management assertion at sealing (with the minimum length visible), the
  withdrawal reason, the roll-forward name, not-tested and exception notes,
  the auditor's note on a PBC request, and a passkey's name.
- **Workspace-scoped chat channels.** Each workspace can carry its own Slack
  and Teams webhooks; a workspace with its own posts only to them. On an
  installation with more than one workspace the installation-wide pair is
  held back unless `WEBHOOKS_SHARED_ACROSS_WORKSPACES=true`, so one
  organisation's package events cannot land in another's channel. *Settings
  › Notifications* says which channels are in effect and why.
- **`scripts/backup.sh` and `scripts/restore.sh`** for the compose stack: the
  database dump and the evidence, secrets and tree volumes, with the database
  credentials and volume names taken from the running containers. CI runs
  the stack through nginx (cookie sign-in, upload, download through X-Accel),
  backs it up, destroys it, restores it and reads the same bytes back under
  the same signing key.
- **A `beat` service** in the compose file. The worker no longer runs the
  scheduler, so it can be scaled without every reminder going out once per
  worker.
- **Version lock in the validator:** `version.py`, `package.json`, the README
  badge and this file's first heading must agree.

### Upgrading

Two small migrations (a score column on readiness snapshots, the webhook
columns on workspaces). `docker compose up -d --build` after the checkout
starts the new `beat` service; set `REDIS_PASSWORD` in `.env` if you want
AUTH on Redis (recommended). The container applies migrations and re-seeds
the libraries itself. Roll-forward chains, signatures and sealed bundles are
untouched.

---

## [0.9.4], 2026-09-08

The eleven findings the adversarial review left open. Nothing is outstanding
from it now; [REVIEWS.md](REVIEWS.md) carries the whole set with its
status.

### Fixed: security

- **The "Auditor" role read the whole programme.** It is described as a
  read-only outside party who sees granted folders, but every permission class
  in the product granted reads to *any* authenticated account, and an
  external auditor is an authenticated account. The risk register, the vendor
  file, the control library, the user directory, the responsibility matrix,
  the meeting minutes and the shared calendar were all open to someone invited
  to look at one engagement. Reads are now refused by default: the DRF default
  permission is "signed in and not an external auditor", so a viewset that
  says nothing refuses them, and the routes that make up an audit (the
  packages issued to them, the folders granted with them, their request list,
  the access reviews and the trail) let them back in explicitly. The shipped
  role description now says what the code enforces, and the sidebar no longer
  offers pages the API refuses.
- **A TOTP code was replayable for up to 90 seconds.** A code is valid for its
  own 30-second window plus a step of drift either way, and nothing recorded
  which had been spent, so six digits read over a shoulder, lifted from a
  phishing form or replayed off a proxied login page worked again until they
  expired. Each authenticator now records the last time step it accepted and
  refuses that one and anything earlier, including the code that switched
  the factor on, which used to remain usable for a sign-in straight
  afterwards. The claim is a single conditional `UPDATE`, so two requests
  presenting the same code at the same moment are settled in the database
  rather than in Python.
- **Sealing was a check-then-act with no row lock.** It read "this package is
  open", then snapshotted what was pinned, with nothing holding the row in
  between: evidence pinned in the gap landed inside the package but outside
  the manifest, leaving a bundle whose signature covers less than it
  contains, which is the one thing a signed manifest exists to rule out. Sealing now re-reads
  the package under `SELECT … FOR UPDATE`, and pinning and unpinning take the
  same lock, so they queue instead of interleaving.
- **In-app signature verification trusted the key stored beside the
  signature.** The manifest, the signature and the public key all live in one
  row, so verifying them against each other only proved the row was
  self-consistent: anyone who could write to that table could re-sign a
  doctored manifest with a key of their own and still be told *valid*. The
  check now uses the registered public key for that key id, and requires the
  key to belong to the organisation whose package it is. (The verdict that
  decides anything remains `verify.py` inside the bundle, run against the
  published fingerprint; it never sees this database.)
- **A backup code could authenticate two sign-ins at once.** It was read,
  checked and marked used in three steps with nothing between them. It is now
  claimed with a conditional `UPDATE` on the still-unused row.
- **Enrolling a passkey asked for nothing**, while removing one asked for the
  account password, so a hijacked session could not strip a factor but could
  quietly add the attacker's own key and keep the account for good. Enrolment
  now takes the same proof, before the ceremony starts: the password, or a
  code from a factor already enrolled (which is what an account signed in
  through an identity provider has instead).
- **`SSO_MFA_ASSERTIONS` accepted two values that are not second factors.**
  `amr=user` is a presence test (somebody touched the key), and `amr=pin` may
  well be the provider's *first* factor. Either satisfied the step-up
  requirement without a second factor being presented. Both are out of the
  default; add them back deliberately if your IdP means something stronger.
- **A sliced queryset could escape its workspace.** `TenantQuerySet._pin()`
  skipped any query that was already sliced, so one built with no workspace
  active and read inside one came back without the workspace condition:
  every organisation's rows, silently. It now raises `tenancy.UnscopedRead`
  instead, and pins on every path that reaches the database, not only on the
  ones that derive a new queryset.
- **Two concurrent questionnaire sends left two live links.** "One live link
  per vendor" was a revoke followed by an insert with nothing to lock. The
  vendor row is now held while the swap happens.
- **Every organisation's reminders went to one address.** Review, vendor and
  auditor-request emails all went to the installation-wide
  `COMPLIANCE_TEAM_EMAIL`, and their subject lines carry document names,
  vendor names and request references, so a shared installation published
  every tenant's business to whoever ran the mailbox. A workspace now names
  its own address; the setting remains the fallback and is the whole answer
  for a single-organisation install.
- **Every page fetched a webfont from Google**, including the anonymous login
  screen and the vendor questionnaire link sent outside the company, telling
  a third party the address of a self-hosted compliance installation, who was
  visiting it and when. No font is fetched now; typography falls back to the
  platform's own faces, and the shipped CSP drops both `fonts.*` entries, so
  nothing off-origin is loadable at all. A validator check keeps it that way.

### Upgrading

One migration (`accounts 0009`): the last TOTP step a device used, and a
per-workspace notification address.

Administrators should re-run `manage.py seed_frameworks --roles-only` to pick
up the corrected "Auditor" role description; the capability flags are
unchanged. If your organisation relies on an auditor account reading the risk
register or the vendor file, give that person a Viewer role instead: the
Auditor role is now scoped to the engagement.

Set a workspace's own reminder address under *Workspaces* (or leave it blank
to keep using `COMPLIANCE_TEAM_EMAIL`). If you had set `SSO_MFA_ASSERTIONS`
explicitly, it is unaffected; if you relied on the default and your provider
returns only `amr=user` or `amr=pin`, step-up will now ask for a local factor.

---

## [0.9.3], 2026-09-07

The three findings the review rated highest and 0.9.2 left open. All of them
concern what a bundle proves and who can get in.

### Fixed: security

- **The signature covered `manifest.json` and nothing else.** The auditor's
  conclusions live in `controls.csv` and `samples.csv`, which are written
  after the seal, so they sat outside the signature entirely, and `verify.py`
  still printed *signature: VALID … the bundle is theirs and unchanged* after
  they were rewritten. The export now also signs `SHA256SUMS`, which names
  every other member, so the whole bundle is covered transitively: alter any
  file and its checksum no longer matches; regenerate `SHA256SUMS` to hide
  that and its own signature breaks. `verify.py` checks the second signature,
  reports it separately, refuses files that `SHA256SUMS` does not list, and no
  longer claims origin for a bundle that carries only the manifest signature.
- **One Ed25519 key signed every workspace's packages**, so on a shared
  installation one organisation could produce a bundle that verified under
  exactly the fingerprint another organisation had published: the fingerprint
  identified the installation, not the client. Each workspace now signs with
  its own key, derived from the installation key with HKDF-SHA256 over the
  workspace slug. There is still one secret to protect and rotate, the
  derivation is deterministic, and `GET /api/signing-keys/?workspace=<slug>`
  publishes the fingerprint for a named organisation.
- **The Django admin login bypassed everything the API enforces.** It asked
  for a password and nothing else (no second factor, no rate limit, no
  archived-workspace refusal), and the session it created authenticated the
  whole API through `SessionAuthentication`. The admin sign-in now demands the
  authenticator code (or a backup code) from any account with a factor
  enrolled, refuses an archived workspace, and is rate-limited per client;
  and outside `DEBUG` an admin session is no longer an API credential.

### Upgrading

One migration (`attestations 0006`), which records which workspace a signing
key belongs to. **Packages sealed before this release keep verifying** (the
key that signed them travels inside the bundle), but new packages are signed
with a per-workspace key, so the fingerprint you publish changes. Re-publish
it from *Settings › About* or `/api/signing-keys/?workspace=<slug>`.

Administrators with an authenticator enrolled now need their code to reach
`/admin/`. An account with no second factor is unaffected.

---

## [0.9.2], 2026-09-07

The rest of the adversarial review's confirmed findings. Twenty-one more are
fixed here; [REVIEWS.md](REVIEWS.md) now carries the whole set with its
status, and names the twelve still open.

### Fixed: security

- **The demo dataset no longer ships a password.** Every fresh boot seeded
  five accounts (one of them a superuser) with a constant printed in the
  README, the compose header, `.env.example` and both installers. The dataset
  stays, because the one-command demo is the point; the password is now
  generated per installation and printed once by the seeding step. Set
  `DEMO_PASSWORD` to choose it.
- **Single sign-on resolved accounts with no workspace active**, so
  `SSO_WORKSPACE` gated only provisioning and one identity provider could sign
  a person into whichever tenant happened to hold a matching identity or
  email. Linking, matching and provisioning now all happen inside that
  workspace, and an identity whose account belongs to another one is refused.
- **The audit trail followed the actor, not the action.** A superuser working
  under `X-Workspace` filed the tenant's document and package names into their
  own workspace's log and left nothing in the tenant's, including the
  audit-trail extract inside the sealed bundle. Entries are now stamped with
  the workspace the action happened in; sign-in and single sign-on, which run
  before a workspace is resolved, pass it explicitly.
- **A revoked or expired grant did not close the auditor's last door.** The
  request-list route admits whoever a line is assigned to, which exists so an
  internal control owner can answer without package access, but an external
  auditor reaching it kept reading attachment bytes after revocation, and
  could assign a line to themselves. Auditors now read the request list
  through their grant and nothing else.
- **Meeting minutes and blank templates were downloadable by any authenticated
  account**, including an external auditor with a package grant, with no
  folder check. Both are closed to auditors.
- **A sealed package could still gain evidence rows**, because the row's
  parent was writable, and `/verify/` reported the result as intact.
- **The sealed manifest now names the organisation.** One Ed25519 key serves
  the whole installation, so without it a bundle from one workspace verified
  identically to a bundle from another. Manifest version 4. A per-workspace
  key is still the real fix and remains open.
- **The shell showed the wrong workspace.** A switched superuser saw their own
  organisation's name over another organisation's data; it now shows the
  active workspace, and says so when it is not theirs.
- **A cross-workspace username oracle.** The uniqueness check DRF builds is
  workspace-scoped while the constraint is installation-wide, so a name taken
  in another tenant returned 500 rather than 400: a clean yes/no on whether
  a named person has an account elsewhere on the installation. The same
  mismatch made single-sign-on provisioning die on the constraint.
- **Changing a password revoked nothing.** A stolen refresh token kept working
  and renewed itself. Password changes and administrator MFA resets now
  revoke every outstanding token.
- **The webhook delivery log is installation-wide**, so every tenant's
  administrator was reading every other tenant's. Restricted to a superuser.
- **Two spreadsheet-import limits were advisory.** The zip guard trusted the
  archive's declared sizes and then read without a ceiling, and an unbounded
  column reference allocated one slot per column. Both are bounded now.
- **Formula injection returned** in the one export that goes back to a third
  party: the vendor's own column headings were written unescaped.
- **A sign-in did not clear the previous session's workspace choice**, and the
  health endpoint echoed a configuration error that names the signing key's
  path. The folder access map now needs *manage* to read, matching the
  viewset that serves the same rows.

### Known and open

Twelve findings remain, listed with their status in
[REVIEWS.md](REVIEWS.md). The significant ones: the signature covers
`manifest.json` only, so the auditor's conclusions sit outside it; one signing
key still serves every workspace; the Django admin login bypasses MFA, the
login throttle and the archived-workspace refusal; the Auditor role still
reads more of a workspace than its description implies; and TOTP codes are
replayable within their window.

---

## [0.9.1], 2026-09-07

A full adversarial review of the 0.9.0 tree, and the fixes it earned. Sixteen
independent reviewers attacked the product across separate dimensions; every
candidate finding was then attacked by three more with different lenses, and
only those that survived are recorded. The complete set (including what is
still open) is in [REVIEWS.md](REVIEWS.md).

### Fixed: security

- **Rate limiting was decorative.** Django REST Framework identifies a client
  by the whole `X-Forwarded-For` header unless `NUM_PROXIES` is set, and the
  shipped nginx appends to that header rather than replacing it. Varying one
  header bought a fresh bucket per request, so the login, MFA, refresh,
  questionnaire and anonymous limits could all be stepped around, and there is
  no account lockout behind them. `NUM_PROXIES` now defaults to 1 and is
  documented in `.env.example`; set it to 0 if the API is exposed directly.
- **A sealed package's manifest fields were still writable.** The three
  branches of the package-control update each authorised and then saved
  separately, so a snapshotted field smuggled alongside an auditor's
  conclusion never met the sealed-package check, and a request refused with
  403 had already committed its first write. The whole request is now
  authorised before any of it is written, and saved once.
- **A pinned artefact could be re-pointed.** `PATCH /api/package-evidence/{id}/`
  accepted a new `document` or `package_control`, which skipped the folder
  permission check that pinning performs and could move a row into a package
  that was already sealed, which `/verify/` still reported as intact. Both
  fields are now fixed once pinned.
- **Sampling rows could be rewritten by anyone who could read the package.**
  A body carrying neither a result nor an item field reached `save()` without
  meeting any permission check.
- **A document's bytes could be replaced by a plain `PATCH`**, with no
  folder-edit check, no malware scan, no archived version and no version
  bump, leaving the previous *clean* verdict attached to bytes nobody had
  scanned. The field is refused; replacing evidence goes through
  `new_version`, which does all four.
- **Quarantined bytes stayed reachable.** Uploading a new version archived the
  quarantined file as a `DocumentVersion`, which is a download route of its
  own and is never re-scanned. Quarantined bytes are no longer archived.
- **The audit-package export was the one byte route that never asked.** Every
  other route calls `refuse_if_quarantined` first; the ZIP did not, so a file
  the scanner matched after sealing was handed to the external auditor. The
  export now refuses and names the file.
- **Folder ownership was a self-service promotion.** `owner` was writable with
  *edit*, and the owner counts as a manager, which carries the folder's
  access map and a cascading delete. Changing the owner now needs *manage*.
- **The login screen printed a working superuser password** to anonymous
  visitors whenever the demo accounts were still seeded. It now says the
  accounts exist and how to retire them, and nothing else.

### Known and open

`REVIEWS.md` records 50 confirmed findings; the nine above are fixed. The
rest are open and ordered by severity: the largest remaining themes are the
Ed25519 signature covering only `manifest.json` rather than the whole bundle,
one signing key shared across workspaces, single sign-on resolving accounts
with no workspace active, and the shipped Docker stack seeding a superuser
with a published password by default.

---

## [0.9.0], 2026-09-06

One installation, several organisations, each seeing only its own.

### Added

- **Workspaces.** Every organisation-owned row (frameworks and controls,
  folders and documents, risks, vendors, packages and their request lists,
  reviews, meetings, groups, calendar, Jira, readiness history, the audit
  trail, roles and people) belongs to a workspace, and every query is
  scoped to the one the signed-in person works in. Existing installations
  get a single workspace called *Default* holding everything they have;
  nothing changes for them.
- A superuser sees all workspaces under *Settings › Role & access*, creates
  new ones (with the built-in roles, and optionally the shipped framework
  library and folder spine), switches between them (`X-Workspace: <slug>`;
  the SPA remembers the choice) and archives one, which refuses its people
  at sign-in, ends their existing sessions and drops it out of every
  scheduled job. Nothing is deleted.
- `GET/POST /api/workspaces/`, `PATCH /api/workspaces/{id}/`,
  `GET /api/workspaces/current/`; `workspace` and `workspace_detail` on
  `/api/users/…`.
- Scheduled work runs once per workspace: review, vendor and auditor-request
  scans, the daily chat summary (now prefixed with the workspace name when
  there is more than one), readiness snapshots; digests are computed in the
  person's own workspace. `seed_frameworks`, `bootstrap_demo` and
  `remove_demo_data` take `--workspace <slug>`; `seed_frameworks --roles-only`.
- `SSO_WORKSPACE`: which workspace an auto-provisioned single-sign-on
  account joins (default `default`).

### Changed

- Names that were unique across the installation (role, framework key,
  vendor, meeting series, champion group, Jira board, readiness-snapshot
  date) are unique per workspace.
- The login audit entry is written into the account's workspace so its
  administrators can see it.
- An account with no workspace (a superuser created with `createsuperuser`)
  lands in the first active workspace; anyone else in that position is
  refused with 403.

### Upgrading

Ten migrations, one per app. Each adds the column, moves every row into the
Default workspace and then makes the column required, inside one
transaction on PostgreSQL. Budget a few seconds per hundred thousand rows.

---

## [0.8.0], 2026-09-05

The tray only helps people who open the app. Now it reaches a channel, and
an inbox.

### Added

- **Slack and Microsoft Teams**, by incoming webhook. Set `SLACK_WEBHOOK_URL`
  and/or `TEAMS_WEBHOOK_URL` (https only, configured by an operator and
  nowhere else) and the moments that matter are posted: a package sealed,
  issued or withdrawn; the auditor raising a request or returning an answer;
  a vendor's questionnaire coming back; the malware scanner going quiet or
  recovering; a file quarantined; and a **daily summary** of what is
  outstanding across the workspace. Slack gets Block Kit, Teams an Adaptive
  Card, each with a link back when `PUBLIC_URL` is set. `NOTIFY_EVENTS`
  narrows the list. Posts leave the request on a thread and never block a
  seal on a chat outage; every attempt is recorded and the last few are
  shown to administrators under *Settings › Notifications*, beside a *Send
  a test message* button. Built on `urllib`; no dependency added.
- **Digest emails.** Each person chooses *Off*, *Daily* or *Weekly (Monday)*
  under *Settings › Notifications* and receives their own tray (the same
  items, minus what they dismissed, grouped by severity with links) after
  the morning scan. Nothing is sent when the tray is empty, and never more
  than once a day. `manage.py send_digests` for cron deployments.

---

## [0.7.0], 2026-09-05

The signature the bundle was missing, with the key-management story that
was the reason for leaving it out.

### Added

- **Detached signatures over the sealed manifest.** Every seal signs
  `manifest.json` (Ed25519) with a key that lives in a **file, never in the
  database**: `SIGNING_KEY_FILE`, generated at 0600 on first use (in the
  compose stack inside the `secrets` volume beside the Django secret key)
  or the key itself in `SIGNING_KEY`. The bundle carries `manifest.sig` and
  `signing-key.pub`; `verify.py` now checks the signature with an Ed25519
  implementation of its own (RFC 8032, standard library only, tested
  against the RFC vectors and the `cryptography` library), and prints the
  key fingerprint to compare with the one the organisation published;
  `openssl pkeyutl` agrees, and the README in the bundle says how. The
  public key is published at `GET /api/signing-keys/` (current and retired,
  with dates) and under Settings › About; each package remembers the key
  that signed it, so a package sealed under a rotated-out key keeps
  verifying. `GET /api/evidence-packages/{id}/signature/` and the existing
  `verify` action report the signature's state; the seal entry in the audit
  trail names the key. `manage.py rotate_signing_key` writes a new key,
  keeps the old file beside it, and marks the old public key retired. With
  no key configured (`SIGNING_ENABLED=false`, or neither location set)
  packages seal unsigned exactly as before, and every screen and bundle
  says so.

### Changed

- The package screen shows "Signed · Ed25519 · key …" (or that the package
  carries no signature); the integrity check fails on a signature that
  does not verify, whatever the file digests say.

---

## [0.6.1], 2026-09-05

The four items 0.6.0 left on the "next" list: next year's package from last
year's, backup codes that a passkey-only account holds too, a watch on the
malware scanner, and cookie transport as the default.

### Added

- **Roll-forward.** *Roll forward* on a sealed or withdrawn package opens
  next year's draft: the same engagement shape, the same controls
  re-snapshotted as they stand today with today's visible evidence pinned,
  and the old package recorded as the predecessor. Conclusions, samples and
  the request list stay with the year they were made in. Every package with
  a predecessor gets a **Year over year** panel: scope and controls in and
  out, evidence replaced (matched by document, compared by digest), last
  year's exceptions and whether this year has concluded them. The panel is
  computed from the two packages' own snapshots, so it works years later
  against sealed rows. `GET /api/evidence-packages/{id}/diff/`,
  `POST /api/evidence-packages/{id}/roll_forward/`; `prior_package` is
  writable on a draft (must be sealed, must not loop). **Manifest version 3**
  names the predecessor and its manifest digest, so a chain of engagements
  verifies end to end; older manifests are unchanged and still verify.
- **Backup codes belong to the account.** Enrolling a first passkey issues
  ten backup codes, shown once; a backup code satisfies the second step
  beside a passkey or the authenticator app, at sign-in and at the SSO
  step-up; *Regenerate backup codes* works for anyone with a second factor.
  Enabling the app after a passkey keeps the codes already held. Removing
  the last factor removes the codes. Existing codes carry over (migration
  `accounts 0006`).
- **Scanner monitoring.** `GET /api/health/` reports the malware scanner
  (`scanning`: enabled, reachable, latency, down since); an hourly task
  emails the compliance team once when clamd stops answering and once when
  it is back; administrators and managers see an outage in the tray, with
  the reminder that uploads are being refused meanwhile. `manage.py
  scan_evidence` re-scans stored files (`--stale 30` by default, `--all`,
  `--probe`, `--dry-run`) because signatures arrive after files do. A file
  that now matches is **quarantined**: kept on disk, refused on every route
  that serves bytes, badged in the document list, counted in the tray, and
  recorded in the audit trail; a later clean re-scan releases it. Uploads
  record their clean verdict; a new version resets it. Settings › About
  shows the scanner's state.

- **The Conformiti identity.** A shield split along its centreline with one
  check struck across it, in four colourways with fixed meanings: Governance
  Blue is the corporate mark (sidebar, sign-in, questionnaire, favicon,
  README); Assurance Green means controls passing; Risk Red is reserved for
  findings and alerts; Policy Purple stands for frameworks and attestations.
  Sources in `assets/brand/` and `frontend/src/brand.js`.

### Changed

- **Cookie transport is the default** (`AUTH_TRANSPORT=cookie`). Over https
  the access cookie is `__Host-conformiti_access` (Path=/), the refresh
  cookie `__Secure-conformiti_refresh` on its narrow path, and the CSRF
  cookie `__Host-csrftoken`; over plain http the plain names remain. Signing
  out also expires the pre-0.6.1 cookie names. **Upgrading signs everyone
  out once**; set `AUTH_TRANSPORT=header` to keep the old behaviour.

---

## [0.6.0], 2026-09-05

The vendor answers their own questionnaire, passkeys as a second factor with
the clone detector done right, and the auditor's request list, the other
half of the workflow the audit package started.

### Added

- **Questionnaire sent to the vendor.** From the vendor's Questionnaire tab,
  *Send to the vendor* emails their contact a personal, time-boxed link (14
  days by default, 90 at most; a new link supersedes the open one). They
  answer the shipped twelve questions in their browser with no account, save
  a draft as often as they like, and submit once; the answers land as a
  **pending** questionnaire assessment, the owner and the sender are emailed,
  and the tray shows *Returned by …* until someone records the outcome. Only
  the token's hash is stored; the link is shown once to the sender and
  travels in the email. The public endpoints show the questions and the
  vendor's own draft, nothing else, on their own rate limit
  (`THROTTLE_QUESTIONNAIRE`). A link that expires unanswered is flagged to
  the owner. `PUBLIC_URL` and `ORGANISATION_NAME` shape the link and the email.
- **Passkeys and security keys (WebAuthn)** as a second factor, alone or
  beside the authenticator app: enrol from *Settings › Security*, sign in
  with *Use passkey* after the password (or, on single sign-on, at the
  step-up). ES256, RS256 and EdDSA keys; attestation is requested as `none`
  and never trusted; the relying party is the request's host unless
  `WEBAUTHN_RP_ID` / `WEBAUTHN_ORIGINS` pin it; `WEBAUTHN_USER_VERIFICATION`
  can demand a PIN or biometric. The protocol side (CBOR, COSE, both
  ceremonies) is in `accounts/webauthn.py` on the `cryptography` package the
  project already carried (no new dependency), and the test suite drives it
  with a fake authenticator for every algorithm. **The clone detector fails
  closed:** a signature counter that does not advance disables that key and
  refuses the sign-in, and the account keeps requiring a second factor; it is
  recovered with another passkey, the authenticator app, or an
  administrator's reset (which now removes passkeys too). Removing a key
  takes the account password, like turning off the authenticator app.
- **PBC request list** on every package: the lines the auditor has asked
  for ("prepared by client"), raised by the issued auditor from inside the
  package or transcribed by the organisation, each with a control, an
  assignee, a due date and a priority. The organisation answers by attaching
  documents (snapshotted with version and digest, like pinned evidence) and
  marking the line *provided*; the auditor *accepts* or *returns* it with a
  note. Reminders go to the assignee at the review lead-time windows and once
  when overdue, from the same daily scan as document reviews; the tray shows
  what each person owes, managers see the overdue and unowned lines, and the
  auditor sees how many answers await them. A control owner with no package
  access sees exactly the lines assigned to them and answers from there:
  the second, deliberate folder-permission bypass, documented beside the
  first in `attestations/access.py`. CSV export for the auditor's tracker.

### Changed

- The sign-in challenge (`POST /api/auth/token/` with the right password)
  now names the factors on offer (`factors`) and, when a passkey is among
  them, carries the WebAuthn options; the SSO redeem step does the same.
  `mfa_enabled` on a user now means "signing in takes a second factor":
  authenticator app or passkey.
- `manage.py send_review_reminders` (and the daily Celery task) also chases
  PBC requests.

---

## [0.5.0], 2026-09-05

Single sign-on for the providers that insist on SAML, a second factor that
travels with SSO, a PDF viewer that never runs the PDF, and one production
bug that had made every download through nginx fail since 0.3.0.

### Added

- **SAML 2.0 single sign-on** (SP-initiated; HTTP-Redirect out, signed
  HTTP-POST Response back). Configured **from the environment only**, like
  OIDC: the provider's signing certificate is the sole trust anchor, there
  is no metadata fetch. Every signature is verified against that certificate
  with asymmetric algorithms only, and **only the element the signature
  covers is read**: a Response carrying a second, unsigned assertion yields
  nothing from it (the wrapping attack). Issuer, audience, destination,
  recipient, `InResponseTo`, validity window with clock skew and bearer
  confirmation are all checked; an assertion id is accepted once, from a
  shared table. The flow state travels in a signed `SameSite=None; Secure`
  cookie, because the provider's POST back is cross-site. Identity-to-account
  rules are the OIDC rules (same code, same audit trail, same tickets):
  verified email links one account, never a privileged one; optional
  provisioning; domain allow-list. `GET /api/auth/saml/metadata/` gives the
  provider our SP metadata. 20 offline tests sign responses with a local
  certificate.
- **Step-up on single sign-on.** `SSO_STEP_UP`: `if_enrolled` (default) asks
  for the person's local authenticator code after an SSO sign-in in which the
  provider did not assert a second factor (OIDC `amr`/`acr`, SAML
  `AuthnContextClassRef` or `authnmethodsreferences`, against
  `SSO_MFA_ASSERTIONS`); `required` refuses a sign-in with neither;
  `off` trusts the provider. The ticket is redeemable only with the code,
  five wrong codes spend it, and the login screen carries the ticket in
  state, never in the URL.
- **PDFs are drawn by pdf.js**, in a worker shipped with this bundle, onto
  canvases in our own page: no frame, no plugin, no PDF JavaScript ever runs,
  and the headless browser the test suite drives renders them too. Zoom and
  paged loading for long documents.

### Fixed

- **Downloads and previews failed in the Docker stack.** nginx's internal
  media location appended `Content-Disposition: attachment` to the header the
  API had already set on the X-Accel path; a response with two
  Content-Disposition headers is refused by Chromium and Firefox, so every
  evidence download and preview through the SPA failed in production since
  0.3.0. The nginx header is gone; the API's stands. Found by the 0.4.0
  review pass, verified against nginx 1.31 and both browsers.
- Office preview: the decompressed-size gate trusted the zip header. A few
  kilobytes of valid, highly compressible XML could expand into a tree many
  times larger than the 40 MB ceiling suggested. Each part is now read in
  bounded chunks and refused when it exceeds 12 MB or 400,000 tags.
- Vendors: a statement typed for a control with no responsibility was
  silently dropped and reported saved; it is now refused, and the grid says
  which rows need a responsibility before Save is enabled. The walkthrough no
  longer declares itself finished after a skip; a vendor's website can be
  cleared.
- `remove_demo_data` now finds the demo vendors, documents and RACI rows
  even when the demo accounts were deleted by hand first, and removes the
  two role-wide folder grants the seeder makes.
- RACI rows created through the API now record who created them.
- signxml's DEBUG output (whole assertions) is silenced.

### Changed

- `signxml` and `lxml` are new dependencies (SAML signature verification);
  `pdfjs-dist` on the frontend.
- The page CSP gains `'wasm-unsafe-eval'` (pdf.js image decoders), `blob:`
  in `img-src` and `worker-src 'self'`.

### Upgrade notes

- Apply migrations (`accounts 0004`). Rebuild the images: the nginx change is
  the one that matters for every deployment, SAML or not.

---

## [0.4.1], 2026-09-05

The Type II workpaper, and the two loose ends of the vendor story.

### Added

- **Sample items on a package control.** The organisation states each
  control's population (size, source, sampling method) and may list the items
  while the package is a draft; they are sealed into the manifest with the
  pinned artefact that supports each one (`manifest_version` 2). After
  sealing, the issued auditor adds their own selections and records **pass,
  exception or not tested** per item (an exception without a note is
  refused) plus a sampling note, all writable by the auditor alone, like the
  conclusions beside them. `GET/POST/PATCH/DELETE /api/package-samples/`;
  `sample_summary` and the rows on every package control; `samples.csv` and
  new population/sample columns in `controls.csv` in the export bundle; the
  bundle README says which items were sealed and which the auditor added.
  The demo package ships a population and three sampled items, one already
  an exception.
- **Responsibility matrix export in the vendor's own layout.** Confirming an
  import remembers the file's column layout on the vendor; **Export in their
  layout** writes the stated matrix back under their headers: X marks where
  their marks were, our labels in their prose column, statements in their
  statement columns, and any column we never understood left blank rather
  than guessed.
- **Bridge-letter reminder.** When a vendor's most recent SOC 2 report has
  lapsed with no newer report and no bridge letter on file, the notification
  tray tells the owner and the frameworks managers, deep-linked to the
  vendor's assurance tab, and the daily reminder run emails the owner and the
  compliance team **once per lapse**. A new **Bridge letter** assessment kind
  closes the gap when filed. `send_review_reminders` (and the Celery beat
  task) now run both scans.

### Fixed

- Packages page: the frameworks capability was read from the wrong shape of
  the `capabilities` object; it now matches the API.

---

## [0.4.0], 2026-09-04

The release that brings **third parties** into the picture and lets people
**read evidence without downloading it**. Vendors get a register, the assurance
they have given, and a shared responsibility matrix that can be typed, prompted
or imported from whatever spreadsheet they sent; every control gets a RACI row
that knows when a vendor is the one doing the work; Word, Excel, PDF and image
evidence opens in the browser inside a wrapper that says what it is, what it
satisfies and what its digest is; and sign-in can be delegated to an OpenID
Connect provider, configured where an administrator cannot reach it.

### Added

- **Vendor risk management** (`vendors` app, `/vendors`). A register with
  tier, status, data handled, services in scope, relationship owner and a
  review cadence with an overdue clock. **Assurance on file** per vendor (SOC 2
  Type I/II, ISO 27001 certificate, PCI DSS AOC, penetration test, DPA,
  contract, a copy of their own responsibility matrix, or a **security
  questionnaire** answered in-app from a shipped 12-question set), each with
  period, issue and expiry dates, our conclusion and the filed document.
  Assurance posture (current / partial / expired / unsatisfactory / none) and a
  **risk rating that crosses tier with posture** are computed, never typed. A
  risk can name its vendor. `GET /api/vendors/summary/`; CSV exports of the
  register and of every matrix.
- **Shared responsibility matrix per vendor.** An in-browser grid over every
  control in scope: provider / customer / shared / not applicable, with a
  statement for each side. Three ways to fill it: type into the grid, be
  **walked through the unstated controls** one at a time, or **import the
  vendor's own CSV/XLSX**. The importer recognises columns and values in the
  layouts vendors actually send (an "AWS" column of X marks beside a
  "Customer" column, a prose "Responsibility" column, "Provider statement /
  Merchant statement", references written `Req 8.3.6`, `PCI DSS 8.3.6.` or
  `A5.15`), shows how every column was read, calls out every unmatched
  reference and unrecognised value for correction, and writes nothing until the
  person confirms.
- **Onboarding prompt.** A vendor with no responsibilities stated raises an
  alert in the notification tray for its owner and the frameworks managers,
  deep-linked to its matrix. Critical and high-tier vendors with under half the
  matrix stated, an assurance report expiring within 60 days, and a review
  falling overdue surface the same way.
- **RACI responsibility matrix** (`/responsibilities`). Responsible,
  Accountable, Consulted and Informed per control, for people *and* vendors.
  The control owner is the implied Accountable; a vendor whose matrix says it
  does or shares a control is the implied Responsible. **Exactly one
  Accountable per control**: the API refuses a second. Gaps are counted, and
  readiness scoring's *owner* signal now also accepts an explicit Accountable
  row. CSV export.
- **Open in browser.** PDFs and images (PNG, JPEG, GIF, WebP, BMP) stream
  inline after a magic-byte check: a `report.pdf` that starts with `<html` is
  refused. Word and Excel files are parsed on the server with the standard
  library into headings, runs, list items, tables and sheets, and rendered by
  the SPA from that vocabulary: **no HTML is ever produced from a file**, and no
  third-party viewer sees it. The wrapper shows version, status, folder, the
  controls the document satisfies, and a **SHA-256 computed in the browser from
  the bytes on screen**, which a reviewer can compare with the digest recorded
  in a sealed package. Reads are audited like downloads. Available from the
  Documents page, from a control's linked evidence, and (under the auditor's
  grant, through the package's own preview route) from an audit package.
- **Single sign-on (OpenID Connect).** Authorization code + PKCE against any
  OIDC provider (Okta, Entra ID, Google Workspace, Keycloak…), configured
  **from the environment only**. The 0.3.0 design was held back because a
  provider an administrator could register let them mint a superuser session;
  removing the settable provider is what this design changes. ID tokens are
  verified against the provider's JWKS (issuer, audience, expiry, nonce;
  asymmetric algorithms only). A verified email links exactly one existing
  account, never a superuser or staff account, which are linked only by the
  deliberate `manage.py link_oidc_identity --allow-privileged`. Optional
  auto-provisioning with a default role that is refused if it can manage users;
  optional email-domain allow-list; one-time, session-bound tickets hand the SPA
  its tokens in either transport; every outcome is in the audit trail. 22
  offline tests drive the whole flow against a local RSA key.
- Demo data: four vendors in the states above (a full matrix, a report about to
  lapse, a lapsed one tied to the seeded vendor risk, and a fresh onboarding
  with no matrix), a real PDF and PNG evidence file, and RACI rows.
  `remove_demo_data` retires all of it.
- End-to-end specs for vendors, the RACI matrix and the viewer; new README
  screenshots.

### Changed

- Notification tray links may carry a query string (`/vendors?vendor=…&tab=matrix`).
- `Risk` gains an optional `vendor` foreign key.
- `PyJWT` is a direct dependency (it was already installed through SimpleJWT).

### Upgrade notes

- Apply migrations: `accounts 0003`, `compliance 0004` and `0005`, `vendors
  0001`, `governance 0002`. Nothing else is required. SSO stays off until
  `OIDC_ISSUER`, `OIDC_CLIENT_ID` and `OIDC_CLIENT_SECRET` are all set; see
  `.env.example` and INSTALL.md.

---

## [0.3.0], 2026-09-04

The release that makes Conformiti useful **at audit time**, not just before
one. Evidence can now be sealed and handed to an external auditor as a
verifiable package; readiness is a graded score rather than a ticked box; the
secrets that must be readable are encrypted at rest; uploaded evidence is read
through an authorised endpoint and can be scanned for malware; and the SPA can
keep its credentials where script cannot reach them.

### Added

- **Audit packages: sealed evidence issued to a named external auditor.**
  Assemble the controls in scope, pin their evidence, write the management
  assertion, and **seal**: every row is snapshotted (control text, status,
  owner, document name, version, size, SHA-256) into a canonical manifest with
  a digest. **Issue** it to one named auditor for a fixed period; they see that
  package and nothing else, record a **design** and an **operating** conclusion
  per control that nobody at the assessed organisation can edit, and leave with
  a self-verifying ZIP: manifest, `SHA256SUMS`, workpaper and evidence CSVs, an
  audit-trail extract, the files, and a stdlib-only `verify.py`. Exceptions
  promote into the risk register, which makes `Risk.Type.AUDIT_FINDING`
  reachable from the product for the first time. Access expires or is withdrawn
  in one click; what was disclosed, to whom, and every file they opened is
  permanent.
  The bundle proves **integrity, not origin**: it carries no signature, and the
  README, `SECURITY.md` and the UI all say so.
- **Per-control readiness scoring.** Six signals (implementation, owner,
  evidence, evidence freshness, test recency, minus a penalty for open risks)
  normalised to 0 to 100 and banded. Expanding a control explains the score
  component by component and names the single change worth the most points.
  Controls gain `last_tested_on` and a retest interval, recorded with who and
  when. `GET /api/controls/{id}/readiness/` returns the breakdown; the CSV
  export carries the score, the band and the test date.
- **Field encryption for secrets at rest.** The TOTP secret and the Jira API
  token (the two values the server must be able to read back) are AES-256-GCM
  encrypted under a rotatable key ring, with associated data binding each
  ciphertext to its own row and column. `manage.py rotate_field_keys` moves rows
  onto a new key and reports rows per key.
- **Optional malware scanning for uploaded evidence** (`docker compose
  --profile scanning up -d` plus `CONFORMITI_SCANNING=true`). Every path that
  stores a file goes through it. Scanning runs *after* the folder permission
  check, and when enabled it fails **closed**.
- **HttpOnly cookie authentication** as an opt-in transport
  (`AUTH_TRANSPORT=cookie`): the same tokens, delivered where script cannot read
  them, with CSRF protection on unsafe methods and a sign-out that works even
  after the access cookie has expired.
- **An end-to-end browser suite** (`e2e/`) that drives the *built* SPA through
  every screen and fails on any console error, plus **a 17th validator check**.
  CI runs the suite once per authentication transport.
- The demo dataset now seeds an in-flight access review and a sealed evidence
  package, so neither screen is empty on a fresh install.

### Security

- **Uploaded evidence is no longer readable without authorisation.** nginx
  served the whole media volume as a plain alias, and upload paths are derived
  predictably from the folder tree, so anyone who could reach the site and
  guess a path could fetch any document regardless of folder permissions, with
  nothing recorded. Reads now go through `GET /api/documents/<id>/download/`,
  which resolves folder access first and writes an audit row; both media
  locations are `internal`, and no serializer publishes a storage path.
- **The auditor bypass is confined to one module.** `attestations/access.py` is
  the only place folder permissions are bypassed, behind six gates: assembling
  is capability-gated, pinning re-checks the packager's own visibility so
  packaging cannot launder access, the recipient must hold the Auditor role,
  only sealed packages are visible to a grantee, grants are per user and
  time-boxed and re-evaluated every request, and every byte that leaves is
  recorded first.
- `AlertExceedsMax yes` in the shipped `clamd.conf`: ClamAV's default silently
  *skips* content that trips a size or recursion limit and answers OK, which
  would store a file carrying the claim that it was scanned.

### Changed

- React 19, Vite 8, framer-motion 13 and lucide-react 1, verified by the new
  suite against the production bundle. Backend floors raised to the tested
  versions. **Django stays on the 5.2 LTS line and Tailwind on 3**: both
  deliberate, both recorded in `.github/dependabot.yml` with the reason.
- Base images: Python **3.14**, Node **26**, nginx **1.31**; the backend CI matrix
  now includes 3.14 so the image's runtime is a tested Python. GitHub Actions
  bumped to current majors. Backend floors pinned to the exact tested versions.
- The API image runs threaded gunicorn workers: a malware scan holds a worker,
  and three sync workers against a slow scanner would block `/api/health/` too.
- `SQLITE_PATH` and `MEDIA_INTERNAL` settings; `ATTESTATION_*`, `CLAMAV_*`,
  `READINESS_*`, `AUTH_*` and field-encryption keys, all documented in
  `.env.example`.

### Fixed

- `bootstrap_demo` never created an access review, so **User audit was empty on
  a fresh install** even though the README screenshot showed a populated one.
- The SPA rendered the shell and fired every page's queries before the session
  was confirmed: invisible with header auth, three console errors with cookie
  auth.

### Upgrading from 0.2.x

1. Pull and `docker compose up -d --build`, or re-run the installer. Four
   migrations apply automatically; the two that encrypt existing secrets are
   reversible.
2. **Back up the `secrets` volume with your database.** It now holds the
   field-encryption key as well as the signing key. Losing it degrades safely
   (MFA is still demanded, backup codes still work, an administrator can reset a
   user's enrollment), but enrolled authenticators become unreadable.
3. Nothing changes for existing sessions: the authentication transport still
   defaults to `header`.
4. Saved `/media/...` links stop working, by design. Use the application.

### Verification for this tag

| Gate | Result |
|---|---|
| `tools/validate.py` (17 checks) | PASS: 0 errors, 0 warnings |
| Backend suite | 215 tests, 0 failures |
| End-to-end (both transports) | 67 + 66 tests, 0 console errors |
| Frontend build + `npm audit` | clean, 0 vulnerabilities |

**Conformiti is still unaudited beta software.** No third-party penetration
test has been performed.

---

## [0.2.0], 2026-09-03

The first release built to be *shipped* rather than evaluated: a full security
and correctness review ([REVIEWS.md](REVIEWS.md)), an automated test suite and
CI, a one-command install that is production-safe by default, current
dependencies, and a redesigned interface with four theme packs.

### Security

- **Refresh tokens now rotate and are revoked on sign-out.** Every refresh
  issues a new refresh token and blacklists the old one; `POST /api/auth/logout/`
  revokes the current one server-side. A stolen refresh token is single-use
  and dies with the session (previously valid for its full 7-day life).
- **Authentication events are in the audit trail.** Sign-in, failed sign-in
  (with the reason: bad password, throttled, second factor missing/invalid) and
  sign-out are recorded with the client IP. Passwords and codes never reach the
  log; the login/notification endpoints are excluded from body capture.
- **Audit entries name what changed.** Mutating calls record the request's
  top-level field names (`fields=status,owner`), never values, plus the new
  record's id on create, enough for an auditor to reconstruct *what* was
  touched without the trail leaking document text or secrets.
- **Rate limits are shared across workers.** Throttle counters live in Redis
  when `CACHE_URL` is set (the compose stack sets it). Previously each gunicorn
  worker kept its own counter, so the effective login limit was N× the
  configured rate.
- **Uploads are bounded and typed in the application, not only at nginx.**
  `MAX_UPLOAD_MB` (default 32) is enforced on evidence, versions, templates and
  minutes; empty files and active-content extensions (`.html`, `.svg`, `.exe`,
  `.js`, `.ps1`, …) are refused. `/media/` responses carry a sandboxing CSP.
- **Content-Security-Policy is on by default** in the shipped nginx config
  (`script-src 'self'`; the theme bootstrap moved out of inline script to make
  that possible).
- **Password minimum raised to 12 characters** (PCI DSS v4.0.1 requirement
  8.3.6). Tunable with `PASSWORD_MIN_LENGTH`.
- **Deleting evidence is a manage-level act.** A document's owner may still edit
  it, but deletion now requires *manage* on the folder: a control owner can no
  longer make their own audit trail disappear.
- **Folder tree integrity.** Re-parenting a folder requires *manage* on the
  folder and *edit* on the destination (moving a subtree exposes it to everyone
  granted on the destination's ancestors); a folder can no longer be moved under
  itself; generated framework/category/control folders cannot be deleted,
  renamed or moved through the API; folder names are validated as single path
  segments (no separators, traversal or Windows-reserved characters).
- **Built-in role capability flags are locked** through the API; create a
  custom role instead of rewriting *Viewer*.
- **A non-superuser administrator can no longer reset a superuser's MFA.**
- **Notification dismissals are validated** against the caller's live feed, so
  a client can't grow the receipt table with made-up keys.
- **A development `.env` can no longer put the Docker stack into DEBUG.**
  Compose reads `./.env` both for `${...}` substitution and into the
  containers, and that file is what the *local* installer writes (DEBUG on, a
  dev signing key), so running `./install.sh` and then `docker compose up`
  produced a DEBUG container signing tokens with the development key. The
  stack now reads `CONFORMITI_DEBUG` / `CONFORMITI_SECRET_KEY`, which a
  development `.env` never contains, and the validator fails the build if the
  old interpolation returns.
- **Docker stack hardened:** the API runs as an unprivileged user; the API/admin
  port is bound to the loopback interface and the admin is proxied through
  nginx; `DJANGO_DEBUG` defaults to *off*; a strong secret key is generated and
  persisted in a volume on first boot (`DJANGO_SECRET_KEY_FILE`); a single
  `BEHIND_TLS` switch controls HTTPS redirect and secure cookies; the browsable
  API is disabled in production.

### Fixed

- **A folder parent cycle hung the whole API.** `Folder.ancestors()` looped
  forever on a cyclic parent chain, which every access check calls. Cycles are
  now rejected at validation and the walk is bounded.
- **Installers and the container ran `makemigrations` at install time**,
  generating unreviewed schema on the target machine. Migrations ship with the
  release and CI fails if they are incomplete.
- **`install.ps1` reported "Setup complete" after failed steps** and did not
  check the Python/Node versions; both installers now stop on the first failing
  command and verify Python 3.11+ / Node 20.19+.
- **The Docker path started in DEBUG with the published placeholder key.**
  `install.sh --docker` / `install.ps1 -Docker` now write a production-style
  `.env` (unique key, DEBUG off) and wait for the API to report healthy.
- **Review reminders ran "24 hours after the worker started."** The daily scan
  is now a fixed-hour cron schedule (`REVIEW_SCAN_HOUR`, default 06:00 local),
  and the worker waits for the API container to be *healthy* so migrations
  exist before beat's first tick.
- Date arithmetic in analytics, reminders and cadence maths now uses the
  configured `TIME_ZONE` (`timezone.localdate()`), not the server's clock.
- **The audit-log filter dropdowns listed every action once per entry.**
  `facets` called `.distinct()` on a queryset still carrying the model's
  `Meta.ordering`, so `-timestamp` joined the SELECT behind DISTINCT and
  defeated it.
- A duplicate evidence link or duplicate group membership returns 400, not 500.
- Access reviews can be filtered by status (`?status=open`).
- Meetings, User audit, Controls and Jira read only the first page of endpoints
  paginated at 50, silently truncating long-running series, minutes, reviews,
  frameworks and boards.

### Added

- **Automated test suite: 80 tests** across every app (auth, MFA, token
  lifecycle, folder RBAC and tree integrity, evidence mapping, access reviews,
  risk import/export, calendar, analytics, audit middleware, review scan, demo
  retirement, secret-key boot guard, SSRF guard): `python manage.py test`.
- **CI** (GitHub Actions): validator, backend tests on Python 3.11/3.12/3.13
  and on PostgreSQL 16, migration completeness, frontend build + `npm audit`,
  Docker image builds and a boot check against `/api/health/`. Dependabot for
  pip, npm, Docker and Actions.
- **`GET /api/health/`**: unauthenticated, unthrottled liveness/readiness
  endpoint reporting version, database state and whether the demo accounts still
  exist. Used by the container healthchecks, the installers and the login screen.
- **`manage.py remove_demo_data`** retires the demo dataset (deactivates or
  deletes the five demo users, removes the sample documents/risks/minutes/
  events/audit rows, keeps the control libraries) and refuses to run if it would
  leave the install without an administrator. `SEED_DEMO_DATA=false` skips the
  demo entirely; `DJANGO_SUPERUSER_USERNAME/PASSWORD` creates an initial account
  on first boot.
- **Readiness history.** A daily `ReadinessSnapshot` (recorded by Celery beat,
  by `manage.py record_readiness`, or lazily on the first dashboard hit of the
  day) feeds the dashboard's readiness trend and month-over-month delta. A fresh
  install shows one point: history is real, never illustrative.
- **Controls CSV export** (`GET /api/controls/export/`, honours the list
  filters, formula-injection safe).
- **Redesigned interface.** A token-driven design system with four theme packs
  (Audit Ledger, Nimbus, Ledger Dark, Obsidian) and four accent packs plus a
  custom accent colour; every page rebuilt on shared primitives (panels, badges,
  meters, segmented controls, donut/bar/trend charts); a compliance calendar
  with type filters and day detail; expandable control rows with inline
  evidence; keyboard-accessible folder tree, rows and tabs; a bell tray and
  theme picker in the top bar. Write controls are rendered only where the API
  would accept them (auditors on access reviews, evidence unlink per link).
- `LICENSE` (MIT) is in the tree; `CONTRIBUTING.md`; `REVIEW.md` (the audit
  report and release-readiness record); `.gitattributes` (LF for scripts so the
  installers survive Windows checkouts).

### Changed

- Dependencies: Django 5.2 LTS (from 5.0/5.1, both end-of-life), DRF 3.16+,
  SimpleJWT 5.5+, psycopg 3, Celery 5.5, gunicorn 23; React Router 7 (closes the
  two 6.30.x advisories carried since 0.1.0), Vite 7, Tailwind 3.4,
  framer-motion, lucide-react. `npm audit`: 0 vulnerabilities.
- Routes `/account` → `/settings` and `/audit` → `/audit-log` (old paths redirect).
- The static `app-preview.html` was removed; the README screenshots and the
  60-second Docker install replace it.
- Compose no longer requires a `.env`; its defaults are production-safe and
  `.env` overrides them.

### Migration notes (0.1.x → 0.2.0)

1. Pull, then `docker compose up -d --build` (or re-run the installer). The two
   new migrations (`documents.0002`, `analytics.0001`) apply automatically.
2. All existing refresh tokens keep working until they expire; the first
   refresh after upgrade rotates them.
3. If you had set `SECURE_SSL_REDIRECT=false` for an HTTP deployment, replace it
   with `BEHIND_TLS=false` (the old key still works).
4. Before real use: `docker compose exec backend python manage.py remove_demo_data`.

---

## [0.1.1], 2026-08-07

A second review pass over the areas 0.1.0 never examined: the installers,
container tooling, seeding, email transports, documentation accuracy, and
front-end error/permission/accessibility states.

### Fixed: Docker deployment (data loss)

- **The Docker stack silently ran on SQLite, not PostgreSQL.** `settings.py`
  selects PostgreSQL only when `POSTGRES_DB` is set, but `docker-compose.yml`
  passed the backend and worker only `POSTGRES_HOST`/`POSTGRES_PORT`, and
  `.env.example` ships every `POSTGRES_*` line commented out. So the documented
  `cp .env.example .env && docker compose up` (and both installers' `--docker`
  path) produced: a PostgreSQL container holding nothing; an app database in the
  container's ephemeral layer, **destroyed on every rebuild**; and a worker with
  its own, never-migrated database, so the Celery review-reminder job could
  never see a real document. Compose now supplies the credentials to both
  services directly.
- **Images baked in the developer's database and virtualenv.** With no
  `.dockerignore` in either build context, `COPY . .` copied `backend/db.sqlite3`
  (real user rows and password hashes) plus a 123 MB host virtualenv and
  `node_modules` into the images. Added `.dockerignore` to both.
- **Uploaded evidence 404'd in production.** nginx proxied `/media/` to Django,
  which only registers that route when `DEBUG` is on, so with the documented
  `DJANGO_DEBUG=false`, every document, minute attachment and version download
  failed. nginx now serves `/media/` from the shared volume (keeping the
  attachment/nosniff headers).
- **Document download links dropped the port.** nginx forwarded `Host $host`,
  which strips the port, so Django built absolute URLs like
  `http://localhost/media/...`, broken whenever the app is served on any port
  other than 80. Now forwards `$http_host`.
- **Django admin rendered unstyled.** `collectstatic` ran on every boot but
  nothing served `STATIC_ROOT` under gunicorn. nginx now serves `/static/`.
- **Uploads over 1 MB were rejected** by nginx's default `client_max_body_size`
  before reaching Django. Raised to 32 MB.

### Fixed: security

- **The "refuses to boot on the placeholder secret key" guard never fired.**
  `settings.py` compared `SECRET_KEY` against `dev-insecure-change-me`, but
  `.env.example` ships a *different* placeholder, so the check only caught a
  completely unset key. Since `SIMPLE_JWT` has no separate `SIGNING_KEY`, a
  deployment left on the published placeholder would have had forgeable access
  tokens for any account. The guard now rejects every shipped placeholder and
  any key under 32 characters.
- **Mailbox TLS was unverified.** `IMAP4_SSL`/`POP3_SSL` were constructed
  without an SSL context, which in CPython means no certificate or hostname
  verification. Now uses `ssl.create_default_context()`, with STARTTLS/STLS on
  the non-implicit-TLS path, and applies `MAILBOX_TIMEOUT` to IMAP/POP3.

### Fixed: correctness

- **Folder tree was empty for anyone without root access.** Folders whose
  parent is not visible are now treated as roots of that user's view.
- **Document lists truncated at 50.** The Documents page now follows pagination.
- **IMAP Sent-folder filing always failed** for any folder name containing a
  space because the mailbox name was not quoted; failures are now logged.

### Fixed: accessibility & interface

- Sidebar navigation, account link and Sign out became real buttons inside a
  labelled `<nav>`; sign-in fields got programmatic labels; document actions
  surface server errors; the dashboard survives a single failed panel; "Mark
  reviewed" is gated on capabilities; phones can sign out.

### Fixed: seeded data integrity

- A framework update no longer duplicates the folder tree and orphans documents
  (folders carry `framework`/`category` foreign keys; controls are identified by
  `(framework, control_id)`); folder names are sanitised and length-capped;
  `generate_folder_tree` no longer overwrites `_control.md`.

## [0.1.0], 2026-07-25

First tagged release. Conformiti builds, boots and runs end-to-end on both
supported paths (local SQLite and the Docker/PostgreSQL stack), with the whole
API surface, the async review-reminder pipeline and every UI route exercised
against a live system. Fixed startup blockers (missing settings import, upload
path length), inert login/MFA throttling, unauthenticated folder/document
listing, Jira SSRF rebind, audit-log suppression via malformed headers,
destructible control catalog, a review scan that aborted on one failed email,
un-editable folder permissions, access-review truncation at 50 rows, risk-import
500s, calendar day-shift bugs and a collapsed dashboard grid.

[0.2.0]: https://github.com/dboudreau00/Conformiti/releases/tag/v0.2.0
[0.1.1]: https://github.com/dboudreau00/Conformiti/releases/tag/v0.1.1
[0.1.0]: https://github.com/dboudreau00/Conformiti/releases/tag/v0.1.0
