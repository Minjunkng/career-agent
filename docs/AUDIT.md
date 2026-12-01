# Production completion audit

## Consolidated scheduled workflow

Synthetic pagination exercised inventory completeness, a failed second page,
persisted rotation over consecutive polls, conflicting geography and delisting
without an employer closure claim. A live read observed 64 normalized Canadian
or Canada–US vacancies, all with captured upstream IDs, and verified descriptions
for 12 through supported providers. No applicant data was included in the read.

Both production discovery parsers supplied test postings for controlled
application preparation. The test assigned the loopback portal as the
submission target and exercised an actual browser, PDF upload, review
deadlines and one test receipt per run. Additional tests covered exhausted
budget or provider failure and duplicate blocking at claim and preflight
when an alias was recorded as submitted manually.

The native suite passed 128 tests with one PostgreSQL backup test skipped.
Nine focused PostgreSQL cases passed, including both controlled workflows.
A fresh Compose instance ran the browser and offline compiler and produced one
controlled receipt after dashboard approval.
The source-to-portal fixtures verify orchestration. A34 and A35 still require
separate evidence from a permitted employer portal.

## Revised workflow acceptance

A39–A43 in the completion plan add evidence requirements for complete
Canadian intake, recurring discovery from both inputs, scheduled agent
skills, canonical application identity and the combined-source application
flow. Existing live read and controlled submission evidence remains
applicable to the individual capabilities documented below. The combined
workflow and authorized live submission have open acceptance gates.

## Scheduled Canadian discovery and local application forms

The public JobNotifier feed yielded 65 unique Canadian or Canada–US
vacancies from a live read, with employer descriptions for 12. A public
Greenhouse read returned 19 screening questions. Public browser rendering
read five BambooHR job details without an account. No applicant data was
sent on these reads. A separate synthetic Docker test exercised the
networkless Chromium service and both Unix sockets.

Local form staging exercised an approved technical answer and flagged
sponsorship, consent and a required cover letter for manual completion.
Posting identity checks include both hosted aliases and employer-hosted
Greenhouse links. The live submission acceptance gate remains open.
The final native regression passed 125 tests with one PostgreSQL backup
case skipped. Five focused PostgreSQL tests passed, including controlled
timed submissions. The running private Compose stack kept the existing
database and reported an active discovery worker and a healthy networkless
browser. The mobile dashboard verified registration and restart persistence
in a synthetic workspace.

## Career source failure diagnostics

A read-only reproduction fetched two public BambooHR pages successfully.
The current scanner found neither structured JobPosting data nor supported
board links. Expected failures now reach the owner dashboard with their
specific cause. A synthetic page that stopped exposing listings preserved
the previous inventory and displayed the unsupported-content reason.
BambooHR's documented jobs API is permissioned.
[BambooHR jobs API](https://documentation.bamboohr.com/reference/get-job-summaries)

## Company website discovery and local application preparation

Synthetic employer HTML exercised same-section link rotation, robots denial,
out-of-scope URLs, partial scans, and throttling. A discovered job passed
through the actual no-key analysis worker, produced a real offline PDF and
entered manual handoff with the original posting URL and zero paid calls.
The local Compose deployment reported ready with no-key matching active.
The native suite passed 118 cases, and the dedicated PostgreSQL run passed
five, including controlled submissions and backup/restore. Live polling on
a permitted independent employer site and real application automation
remain open.

## Acceptance scope revision

Cover-letter generation is optional. Core acceptance now requires automatic
local assessment of real jobs and qualifying résumé and answer preparation
with external AI disabled. The controlled demo uses a fixture provider.
ChatGPT plan usage is an optional, planned
integration. The existing separately billed API mode retains its own
verification and limits.

## Per-task AI model routing and prices

The installed OpenAI SDK sent a strict JSON Schema Responses request for
the smoke task's selected model to a synthetic transport. A result reporting
12 input and eight output tokens settled at 92 microdollars using the task's
configured rates. The owner API exercised résumé import and drafting model
overrides, and import admission rejected a spend limit the fallback rates
would have allowed. Settlement used the original rates after a model and
price change. The tests also covered malformed overrides and legacy fallback.
The native suite passed 110 tests and the disposable PostgreSQL run passed
86, including backup and restore. Live paid-provider verification remains open.

## Shared paid AI concurrency

Tests ran matching and authenticated AI import concurrently in both
orders. With one shared slot, a blocked import returned 429 before a
provider call, and blocked matching kept its queued attempt intact.
Reopening the database preserved the slot through its five-minute lease.
At expiry a new request could take the slot while the original cost
remained reserved. Late settlement left the replacement slot intact.
An unusable provider response released the application drafting slot and
kept its cost reservation. The native suite passed 104 tests and the
disposable PostgreSQL suite passed 59, including backup and restore.
Verified calls used synthetic inputs.

## Per-task paid AI limits and usage

SQLite and disposable PostgreSQL exercised concurrent reservations against
task and shared caps, UTC day and month resets, idempotent settlement, and
settlement of an existing shared-only reservation. The authenticated import
API returned 429 at its task cap before making a provider request. Compose
configuration passed the same task settings to the API and analysis worker.
Per-task accounting starts at rollout. Shared totals keep historical usage.
The dashboard rendered the task breakdown in mobile Chrome. The native
suite passed 100 tests. The PostgreSQL review and career-bank files passed 54
tests, and the backup/restore case passed separately with client tools.
Paid-provider verification remains open.

## Optional AI-assisted résumé evidence selection

Synthetic provider tests on SQLite and PostgreSQL exercised the owner API
for local preview, explicit selection, budget exhaustion, invalid indices,
in-progress duplicate requests and a workspace edit during extraction.
Successful imports saved only selected local statements as drafts with
exact source and model/schema provenance. Failed selections published
no records. Live paid verification remains open.

## Source-only clean Docker walkthrough

A no-cache Compose build in a separate source-only directory used fresh
PostgreSQL volumes and generated synthetic configuration. The empty demo
passed owner sign-in, profile editing, structured import preview, draft
verification and JSON export. A separate controlled demo loaded the fixed
verified evidence, prepared the form and showed the 24-hour window and
exact PDF. An unauthenticated artifact request returned 401. The authorized
PDF matched the snapshot hash, and dashboard approval produced one
confirmed synthetic receipt. API, web, browser and worker restarts
preserved the verified evidence and the same receipt in the app and portal.
This verifies the clean installation and repeatable walkthrough on the
local Docker host. Acceptance by another operator remains open.

## Imported LaTeX templates and offline cache

The Docker spool acceptance initially failed for an allowed 12-point
template because its size resource was absent from the offline cache.
After rebuilding with all supported sizes prewarmed, two complete templates
compiled and downloaded through the owner API with distinct section
orders. Both one-page samples had selectable contact and evidence text,
text origins within the expected margins, and visually intact layout.
The unsupported package request left the latest and historical PDF bytes
unchanged. The compiler rejected a benign incomplete document and
processed the next request. Docker reported network mode none, read-only
root, UID/GID 10001, and all capabilities dropped.

## Matching recall and evidence validation

Three synthetic retrieval cases exercise aliases, a passage late in a
long record, and a repeated-skill evidence bank. All four labeled
supporting passages appeared in the bounded context. Tests rejected
duplicate references, missing, blank, fabricated and misattributed
excerpts, and a requirement quote that appeared only inside a recognizable
instruction line. A strict provider fixture exercised the worker failure
path, leaving its assessment and artifact stores empty. The fixtures
measure those cases and the configured validation rules.

## Owner-approved controlled field mappings

The controlled fixture changed a known question into an ambiguous technical
label. Both browser paths required the authenticated owner to bind an
eligible verified answer. A stale answer revision and a contact-field
mapping were rejected. A changed field limit invalidated the approved
binding. After the owner approved the new mapping, fresh preparation
froze its evidence and the synthetic portal recorded one timed receipt.

## Structured résumé evidence drafts

Structured text extraction, PDF column order, bounded LaTeX and inline
batch correction passed synthetic checks. A preview writes neither a
record nor a batch. Stored claims retain exact source segments and group
headings. The owner can correct an extracted draft with a revision check,
and an invalid date correction fails atomically. Mobile Chrome exercised a
grouped preview, stored the text as drafts, and verified a corrected draft
while keeping the source unchanged. The grouped workflow also passed on
disposable PostgreSQL.

## Workspace retention and owner-confirmed deletion

SQLite and disposable PostgreSQL verified retention eligibility, revision
and confirmation checks, rejection while a submission or notification is
active, and erasure of active records and their derived copies. A matching
request already in flight settled synthetic usage without recreating the
workspace. Mobile Chrome verified typed confirmation and a blank workspace
after sign-in. In a fresh Docker demo the review worker removed one old
reviewed import while preserving the pending import and both structured
records. The authenticated reset then deleted the synthetic workspace.

## Queue recovery under load

On local Docker with PostgreSQL, the first drill loaded 1,000 matching
tasks and 1,000 notices. After interrupting the database, readiness
recovered in 1.0 seconds and approval confirmed in 2.1 seconds. The
stronger repeat loaded 2,000 of each, made the synthetic review reminder due
after the other notices, and kept PostgreSQL stopped for six seconds after
readiness returned 503. Readiness recovered in 0.9 seconds. The original
deadline and snapshot survived, the due reminder progressed, and one
controlled receipt arrived 4.1 seconds after approval. The queues still
contained 1,995 matching tasks and 1,949 notices.

## Controlled form drift and challenge handling

Direct Chromium and the isolated broker exercised a controlled form change
at the old deadline, blocked the expired package before a send, and recorded
an authentication hold with no deadline. After the fixture cleared the
challenge, preparation froze the changed field schema and the owner API
reported the changed field. The worker recorded one receipt at the new
24-hour deadline using a controlled clock. A separate browser fixture checks
newly visible fields, hidden fields, changed limits, and access denial.
Both browser review scenarios passed on PostgreSQL. A fresh Compose project
using the isolated compiler and browser also recorded a synthetic receipt.

## Evidence-grounded AI drafts

The owner API exercises a production OpenAI structured-output path through
a local SDK transport fixture. It requests no response storage and sends
bounded, verified text with eligible experience questions. Synthetic SQLite
and PostgreSQL coverage checks daily/monthly accounting, unsupported evidence
references, disabled configuration and a fact retirement during the call.
A completed draft retains its citations and remains a manual application
package. A separately authorized paid provider verification remains open.

## Local deployment and acceptance 2026-11-30

Docker Engine 28.3.3 and standalone Compose 2.40.3 on Rancher Desktop
ran the application's PostgreSQL, migrations, dashboard, TeX spool and
networkless Chromium broker. A fresh controlled project produced one
synthetic receipt. In a separate project, API readiness returned 503
while PostgreSQL was stopped and recovered with the same review deadline
after PostgreSQL, Chromium and the worker restarted. The actual 24-hour
receipt remains pending. Results apply to the synthetic deployment.
The hardened non-root API, workers and web services passed a fresh controlled
receipt with read-only root filesystems and shared private spool volumes.
Three synthetic résumés rendered and were visually checked, covering
operations, engineering and graduate careers and both standard and compact
templates.
A second source-only directory built and ran the hardened stack with its
own generated configuration, PostgreSQL volume and loopback ports. The
dashboard returned 200 and the controlled browser recorded one receipt.

A disposable PostgreSQL run passed the review and matching suites with
33 tests, including backup restore and concurrent reserves across tasks.
Two real, read-only SmartRecruiters polls persisted one stable job ID.
Native tests with Chrome and offline Tectonic passed 65 cases with the
PostgreSQL backup case skipped in that run. The mobile browser smoke
showed the AI setup state and a selectable-text PDF preview. The npm
production audit and Python lockfile audit reported no known advisories
when run. Gitleaks reported zero matches in the committed main history
and the current source-only candidate. The synthetic demo's inbox test
returned a delivered status.

## Isolated controlled worker and review studio 2026-11-30

The broker integration uses the normal review worker, real Chromium and a
synthetic loopback portal. It compares the exact snapshot fields and PDF and
checks for one receipt at the accelerated review deadline on SQLite and on a
disposable PostgreSQL instance. This test uses the broker's ASGI interface.
The actual Unix-socket Compose runtime is configured for CI and requires
a Docker host to verify.

The layout override creates a new job revision, carries forward current
matching evidence and leaves the old PDF downloadable. Template parsing only
allows supported format directives and placeholders. The compiler renders the
parsed plan using trusted LaTeX. Screening draft tests check exact evidence
and keep questions about legal authorization on hold when unverified.

## Approved page polling and browser checks 2026-11-30

Fixtures exercised repeated employer-page polling through the worker,
preservation of inventory after robots denial, and rejection of mixed public
and loopback DNS answers. LaTeX style tests covered accepted directives and
rejection of other commands. Cover-letter tests exercised ordering of
verified evidence and rejection of unsupported citations.

The standalone browser check prepared the two-page synthetic form and exact
PDF in local Chrome. Compose accepted the networkless browser-check profile
and CI now invokes it. The local Docker engine was unavailable, so the
container image and runtime isolation await verification on a Docker host.
The SQLite and Chrome suite passed 53 tests with three skips. A focused rerun
of discovery and materials passed all nine tests. Ruff, the Next.js build,
frontend type checking, and Compose configuration validation passed.
Employer-page tests used fixtures. The paid provider was not invoked.

## Discovery and recovery implementation 2026-11-30

Fixture tests exercise snapshot parsing, suggested boards, rejected
cross-domain posting links and partial snapshots that preserve inventory.
LaTeX import preserves original lines and rejects unsupported body commands.
Matching tests exercise explicit hard preferences, soft ranking, and
replacement model activation. A separate review case demonstrates that a
configuration change holds a previous snapshot. The authenticated résumé
retry endpoint was tested with a fixture compiler. Successful artifacts
retain their immutable download URLs.

The SQLite and Chrome regression passed 49 tests with three skips, covering
two native TeX cases and the PostgreSQL-only backup case. All 20 review cases
passed on disposable PostgreSQL 18, including backup and restore. Ruff,
frontend build and type checking, mobile dashboard smoke, and local Compose
configuration validation passed. After adding no-store headers to all private
API responses, the focused import, discovery, and document tests passed
14 cases with two native TeX skips.

## Controlled workflow implementation 2026-11-30

The demo worker now takes a synthetic discovered posting through assessment,
materials and a durable form-preparation task into owner review. The browser
stages the exact PDF, reuses an approved answer with provenance, and holds
unresolved fields. The worker test restarts database connections during review,
uses an accelerated clock, and confirms one loopback receipt. It uses a
synthetic compiler fixture. The container compiler was verified separately in
CI for the earlier audited commit.

Revision `0009_retry_void_intents` retains cancelled intent history, allows
another version after definite pre-send cancellation, and enforces one
non-void intent per application. Any uncertain intent remains in reconciliation.
Tests cover two preparation workers with an expired lease, approval racing
the deadline, notification backlog, re-preparation with a fresh deadline,
and preservation of an existing receipt across the migration.

The final Windows regression passed 44 tests with Chrome and disposable
SQLite. It skipped two native Tectonic tests and the PostgreSQL-only backup
case. A separate disposable PostgreSQL 18 run passed all 19 review tests,
including the populated 0008-to-0009 upgrade, concurrency, and backup/restore.
The native database listened on loopback and was stopped after the tests.
Ruff, dependency checks, Next.js build and type check, the 390-pixel dashboard
smoke, and local Compose configuration validation passed. The local Docker
engine was unavailable. No paid AI call, live feed, or real application
action ran during the implementation checks.

## 2026-11-30 checkout review

The working tree was clean at the start of the review. Local `main`, local
`origin/main`, and the public GitHub `main` matched
`fcad7fe3e58546afe037b361a4fb713d7d2d655a`. That commit includes the MIT license.
The repository is public. An independent installation and release privacy
review are still required for A36.

[GitHub Actions run 46205040373](https://github.com/Minjunkng/career-agent/actions/runs/46205040373)
passed for that exact commit. Successful steps included locked installation,
lint, SQLite and PostgreSQL review tests with Chromium, Alembic upgrade,
the frontend build and type check, a Compose materials-profile boot, a
synthetic PDF compiled through the container spool, and a dashboard smoke
check. This verifies boot and container compilation in CI. Release deployment
recovery, compiler isolation under adverse inputs, and the 24-hour unattended
run remain open. Local `docker-compose.exe --profile materials config --quiet`
passed. The local engine pipe was absent.

On Windows with Python 3.14.2 and Node 24.13.0, fresh locked Python and npm
installs passed. `pip check`, Ruff, the Next.js production build, and the
frontend type check passed. `alembic heads` reported `0008_import_provenance`.
`python -m pytest -q -p no:cacheprovider --basetemp <private-test-directory>`
ran against disposable SQLite with Chrome. It passed 31 tests and skipped
two native Tectonic cases and one PostgreSQL backup/restore case. The review
used synthetic test data and made no paid AI calls or real application writes.

The controlled test calls `ControlledATS.prepare` and `stage` directly before
exercising the timed send and loopback receipt. The deployed review worker
automatically stages manual handoffs for dry-run postings and can consume
already-staged controlled intents in demo mode. It has no worker transition
from validated materials to controlled form preparation. That leaves the
complete unattended controlled workflow open under P5.8 and P8.7. Real
applicant-side preparation and submission remain blocked under A34–A35.

## Baseline and acceptance matrix

Checkout audited on 2026-11-28. Starting `main` and local `origin/main` both
pointed to `fc6da733538af050debb247ad8e5f02c5d7f4b56`. The only initial
working-tree change was the untracked `COMPLETION_PLAN_V3.md`.
Origin is the existing Minjunkng/career-agent repository.

Python 3.14.3, Node 24.14.0, Tectonic 0.17.0 and the prewarmed native TeX cache
were available. The audited checkout passed all 12 Python tests with the real
native compiler, Ruff and pip dependency checks. The Docker engine pipe was
absent at baseline. The review slice used disposable native PostgreSQL 17.12
clusters with generated credentials and stopped them after testing.
Compose isolation and startup still need a Docker host.
The checks below are for the V3 working tree unless marked historical.
`python -m pytest -q -p no:cacheprovider --basetemp <private-test-directory>`
passed 16 tests with Chrome and the prewarmed Tectonic cache enabled.
`python -m ruff check .`, `python -m pip check`,
`npm --prefix web run build`, `npm --prefix web run typecheck`, and
`docker-compose.exe --profile materials config --quiet` passed.

| Gate | Status | Evidence or remaining check |
| --- | --- | --- |
| A01 | INTEGRATION_VERIFIED | CI on the audited commit passed locked install, lint, frontend build, and type check from a checkout. An independent installation following the owner-facing instructions remains under A36. |
| A02 | INTEGRATION_VERIFIED | Native PostgreSQL 17.12 ran fresh schema migrations, populated upgrades from 0006 to 0007 and 0007 to 0008, concurrent claims, and backup/restore. Current CI passed PostgreSQL review tests and Compose boot. |
| A03 | PARTIAL | Structured text, PDF and LaTeX drafts preserve original lines and headings. Mobile batch correction and verification passed, and logged-in onboarding for a second operator remains open. |
| A04 | PARTIAL | Job, profile and matching configuration changes hold current review. Policy revisions prevent a stale send. Broader evidence and form edit cases remain. |
| A05 | LIVE_READ_VERIFIED (historical) | Source counts and exact scope in [source support](SOURCE_SUPPORT.md). Live reads were not repeated this session. |
| A06 | FIXTURE_VERIFIED | Discovery recurrence and lease recovery exercised in `tests/test_discovery.py`. |
| A07 | PARTIAL | Approved employer sections follow bounded same-scope links across polls and preserve board suggestions. Fixtures verified scope, backoff and partial inventory. Live qualification of a generic source remains. |
| A08 | FIXTURE_VERIFIED | Discovery groups equal vacancy keys. Application deduplication covers tracking URLs and employer requisitions, while distinct requisitions sharing a URL stay separate. |
| A09 | PARTIAL | Dashboard readiness covers initial backfill, age, and unknown publication dates. Closed jobs stop material generation and preparation. Live preflight remains. |
| A10 | PARTIAL | Coverage-aware retrieval passed all four labeled passages in the synthetic recall baseline. Broader recall evaluation remains. |
| A11 | FIXTURE_VERIFIED | Strict validation rejects missing and fabricated excerpts, duplicate citations, unsupported rankings and quotations sourced only from a recognizable directive. Broader adversarial coverage remains. |
| A12 | OPTIONAL — UNVERIFIED | The separately billed API smoke needs authorized credentials and budget when that mode is tested. |
| A13 | OPTIONAL — PARTIAL | Separately billed AI uses shared slots, per-task prices and daily and monthly ceilings. Tests covered saturation, rollover, unknown usage and price changes. Per-model ceilings are optional. |
| A14 | FIXTURE_VERIFIED | Current synthetic assessment automatically generates a native PDF and preserves history. |
| A15 | INTEGRATION_VERIFIED | Docker compiled complete imported templates at 10 and 12 points. Selectable text, section order, page count, text origins and representative rendered pages passed. |
| A16 | PARTIAL | The owner API rejected unsupported template commands and preserved PDF history. Docker reported a networkless, non-root, read-only compiler. Broader hostile-input coverage remains. |
| A17 | PARTIAL | Résumé focus and screening drafts use verified statements. Core acceptance still needs the external-AI-disabled pipeline and controlled coverage for absent optional letters and required-letter holds. |
| A18 | FIXTURE_VERIFIED | The worker prepares the two-page loopback form in Chrome with an exact PDF and approved scoped answer. Staging uses GET requests and a local browser upload. |
| A19 | PARTIAL | Conditional visibility and limits, declarations, access denial, one-time codes, and controlled challenge markers exercised. Provider-specific authentication and challenge acceptance remains. |
| A20 | FIXTURE_VERIFIED | Direct Chrome and the isolated broker block changed forms at expiry. Re-preparation freezes the changed schema, preserves history and starts a fresh review window after notice. |
| A21 | FIXTURE_VERIFIED | Delivery starts the clock; failed review notifications hold the application. |
| A22 | FIXTURE_VERIFIED | Fake clock tests the exact boundary; Chrome and the loopback portal exercise the timed send. |
| A23 | INTEGRATION_VERIFIED | Concurrent approval and two timeout claimers produce one active intent on SQLite and PostgreSQL. |
| A24 | FIXTURE_VERIFIED | Hold, reject, pause and disabled live sends exercised; manual edits create separate snapshots. |
| A25 | FIXTURE_VERIFIED | UTC deadline survives SQLite engine restart and retains 24 elapsed hours across Toronto daylight-saving time. Dashboard uses the configured timezone. |
| A26 | INTEGRATION_VERIFIED | SQLite and PostgreSQL exercised preparation lease fencing, review concurrency, and one active intent per application. |
| A27 | FIXTURE_VERIFIED | Expired sending lease enters uncertain and matches a receipt without another send. |
| A28 | PARTIAL | Closed and revoked-policy cases tested. Real ATS and requisition identity gates pending. |
| A29 | PARTIAL | Notification retry, reminder priority, mobile review and actual Compose inbox probe passed. Configured SMTP verification remains. |
| A30 | PARTIAL | Owner-only artifact and material previews, local-origin browser restrictions and escaped TeX. Full release security checks pending. |
| A31 | INTEGRATION_VERIFIED | Compose recovered its PostgreSQL connection and preserved the review deadline with 2,000 matching tasks and 2,000 notices. A due synthetic reminder progressed and approval produced one receipt while both queues were still backlogged. |
| A32 | INTEGRATION_VERIFIED | Actual pg_dump and pg_restore preserved a confirmed receipt. Freezing the restored queue prevented replay. |
| A33 | IN_PROGRESS | Clean Compose installation passed the controlled approval-to-receipt path. The separate 24-hour controlled run retained its deadline after restart and awaits its receipt. Release acceptance with live provider scope is pending. |
| A34 | BLOCKED | No permitted real applicant-side preparation target established. |
| A35 | BLOCKED | No sanctioned live submission target and authorization. |
| A36 | PARTIAL | A source-only no-cache Compose build passed onboarding and dashboard approval through one receipt in separate fresh demo projects. Acceptance by another operator and formal release approval remain open. |
| A37 | PARTIAL | Synthetic employer pages reached the no-key analysis worker, a real PDF and manual handoff. Acceptance against a permitted independent live source remains open. |
| A38 | OPTIONAL — OPEN | The official ChatGPT plan-usage connection, account consent and allowance handling remain unimplemented. Verify eligibility and scoped usage before claiming support. |

Historical live checks apply only to public discovery. No paid AI call or live
application action ran in this session.

The 2026-11-28 native PostgreSQL run of `python -m pytest tests/test_review.py -q`
passed all 13 cases with the disposable PostgreSQL URL, matching client
binaries and Chrome enabled. The server was bound to loopback and stopped
after the tests.

The final local regression run with Chrome and native offline Tectonic passed
31 tests. It skipped the PostgreSQL-only backup case, which passed in the
dedicated run above. The Next.js production build, type check, Ruff, dependency
checks and Compose configuration validation passed.
