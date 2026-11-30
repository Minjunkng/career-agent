# Implementation progress

[COMPLETION_PLAN_V3.md](../COMPLETION_PLAN_V3.md) is the current backlog.
[IMPLEMENTATION_PLAN.md](../IMPLEMENTATION_PLAN.md) supplies supporting
requirements. See [the audit](AUDIT.md) for release gate evidence.

## Evidence-grounded AI drafts

- P3.1/P4.2. The structured matching response can select a focused résumé
  subset. Unsupported evidence IDs and a focus that omits a supported
  mandatory requirement fail validation. Page fitting preserves mandatory
  coverage, and the existing compiler renders verified wording.
- P4.6/P4.8. Live dry-run installations can opt into a manual AI draft action
  in application review. The provider selects whole verified statements
  for a cover letter and eligible experience questions. The server assembles
  the drafts, records their source and model, retains approved answers and
  owner edits, and archives each package in a new manual snapshot.
- The same daily and monthly budgets cover drafting and matching. The API
  keeps the workspace lock free during the model call and revalidates the
  application, current artifact and answer-expiry date before saving.
- Verification used synthetic tests for budget rejection, fabricated IDs,
  stale evidence and disabled configuration. The installed OpenAI SDK also
  sent and parsed the strict Responses API schema through a local HTTP
  fixture. Paid provider verification remains open.
- Full native suite passed 72 tests with the PostgreSQL-only backup test
  skipped. Six focused drafting and budget tests passed on PostgreSQL.
  Ruff, TypeScript and the Compose production build passed. The local
  dashboard returned 200 with paid drafting disabled.

## Local deployment and acceptance 2026-11-30

- P1.2/P1.5/P7.1. Restored the saved PDF reading-order work on top of the
  current importer. The private preview supports document order, visual rows
  and left-first two-column text with page, line and column provenance.
  Onboarding shows AI limits and reservations and reports notification test
  delivery through the existing outbox.
- P2.4. Restored bounded SmartRecruiters public board reads. Twice running
  the real discovery function with a due source on disposable PostgreSQL
  preserved a single posting without duplication.
- P2.2/P2.3. Approved employer pages now retain suggestions for recognized
  public boards. Explicit automatic enrollment is bounded and records page
  provenance. Board-only pages work without closing previous inventory.
- P3.6. Matching and the explicit paid smoke share daily and monthly cost
  reservations. Costs reconcile once against reported usage, and a call
  without reported usage keeps its estimate allocated. The new ledger
  carries forward legacy monthly spend. A shared PostgreSQL workspace lock
  prevents two tasks from exceeding the same allowance.
- P6/P7.2. Review details show persisted deadline, time remaining, notice
  status and verified claim text from the artifact identified by the snapshot
  checksum. The exact reviewed bytes and the historical snapshot remain
  available as before.
- P8.1/P8.3. Started the local Rancher Desktop Moby/Compose stack,
  verified a private pre-upgrade dump, migrated the existing dashboard to
  `0009_retry_void_intents`, and kept its original localhost ports.
  A fresh Compose project completed the full synthetic workflow through one
  confirmed receipt. A separate real-time synthetic review kept the same
  deadline across a PostgreSQL interruption and browser/worker restarts.
- Standard API, migration, worker and web services now run as non-root on
  read-only filesystems. The controlled worker gets only the supplementary
  group needed for the shared browser socket. The hardened configuration
  completed a fresh synthetic receipt from a separate Compose project.
- P9.5. A separate installation directory copied only repository source
  files. Its Docker build started on fresh volumes with a generated demo
  configuration and completed a synthetic receipt. The dashboard returned
  200. Independent operator acceptance remains open.
- P8.7. The elapsed-time run started November 30 at 14:30 Toronto time and
  remains due December 1 at 14:30. A local monitor checks for its confirmed
  receipt at expiry. This gate stays pending until the receipt is observed.
- Verification included a 65-pass native suite with one PostgreSQL-only
  backup case skipped, a 33-pass PostgreSQL and matching run including
  backup restoration, the mobile Chrome smoke, Ruff, production build,
  TypeScript, `pip check`, and npm/Python dependency advisories.
  Gitleaks found no matches in tracked main history or the current
  source-only candidate. The running synthetic demo delivered an inbox test.
- Further local work includes broader structured provider tasks and
  source discovery, release security acceptance, and independent operator
  testing. Paid live AI, permitted real applicant-side workflows, and
  optional SMTP verification remain external gates.

## Main reconciliation and remaining work 2026-11-30

- Fast-forwarded `main` from `fcad7fe` to `08e3291`. Local tracked edits
  overlapped upstream and remain in autostash `77002b9`. The untracked résumé
  importer was preserved in the ignored runtime directory. Review that
  work selectively against the upstream import and notification features.
- Native pytest with Chrome and Tectonic passed 61 tests with the
  PostgreSQL-only backup case skipped. Ruff and frontend type checking passed.
  Alembic reports a single head, `0009_retry_void_intents`.
- Next local slice combines shared AI task budgets, owner-visible limits and
  usage, and PostgreSQL reservation tests. Follow with import and discovery
  coverage, remaining material and review acceptance, then deployment recovery,
  24-hour controlled acceptance and independent installation.
- Actual paid AI and real applicant-side preparation and submission still
  require authorized external scope. External SMTP acceptance applies when
  that channel is selected.

## Isolated worker and review studio 2026-11-30

- P5.1/P8.1. The controlled worker can delegate browser operations to a
  credential-free service through a private Unix socket. The non-root browser
  has its own synthetic loopback portal. Compose mounts its socket in the
  review worker and adds a complete controlled-receipt check to CI.
- P4.3/P4.8. The layout editor accepts bounded LaTeX templates with standard
  section placeholders. Per-job saves are versioned, reuse current evidence
  analysis, generate a new PDF, and invalidate pending review of the prior
  version. Historical PDF and source remain available.
- P4.6/P7.4. Manual screening previews can quote verified, current evidence
  for recognized experience questions. The output remains a draft for owner
  review. Matching feedback is recorded against the job and profile revisions.
- P1.1/P1.6/P2.2. Added optional phone and HTTPS portfolio fields, explicit
  revision-checked profile restore, and atomic enrollment from an employer CSV.
- P1.4. Verified bullet tags can restrict a wording variant to a role.
- P3.3/P3.6. Matching checks evidence excerpts against the exact provider
  context and applies a database-backed concurrent matching limit.
- P7.1. Owners can queue a test of the configured notification channel
  without creating an application or starting a review deadline.
- Local work still open includes broader provider task contracts and shared
  budgeting across tasks, permitted real adapter implementations, and
  release-grade dependency/privacy and recovery verification. The release
  matrix also requires a Docker host, an authorized production provider and
  sanctioned applicant portal, and independent installation evidence.

## Approved page polling and custom style 2026-11-30

- P2.2/P2.3. The existing discovery worker now polls explicitly approved
  employer HTTPS pages with JobPosting data. It checks robots directives,
  pins the connection to a validated public address, and preserves inventory
  on partial responses or failures.
- P3.1/P4.6. Matching can return a distinct ranking of cited evidence for
  cover letters. Preview puts that evidence first and preserves the approved
  wording. Other structured provider tasks remain open.
- P4.3. The profile editor accepts bounded LaTeX font size and paragraph
  spacing directives. The trusted renderer applies the parsed options and
  records the style hash. General template and per-job source editing remain.
- P5.1/P8.5. Added a non-root, networkless Compose browser acceptance check
  that stages a synthetic PDF. It is included in CI configuration. The
  deployed worker still needs an isolated browser execution interface for
  real applicant-side preparation.
- Verified 53 passing regression tests, the browser script in native Chrome,
  the frontend build and type check, Ruff, and Compose configuration. The
  browser image could not run here because the Docker engine was unavailable.

## Discovery, material recovery, and operations 2026-11-30

- P1.2. Added a bounded LaTeX text import that records original source
  lines, extracts supported sections and list items, and creates drafts.
- P2.2/P2.3. Added saved career page import for JobPosting JSON-LD and
  owner-reviewed board suggestions. Imported vacancies retain provenance.
  Partial snapshots preserve previous inventory.
- P2.9/P3.5. Regions and work mode now affect preference fit unless the
  owner explicitly requires them. Activating a replacement matching model
  requeues current jobs and prevents obsolete matches, artifacts and
  snapshots from driving the workflow. Existing history remains private.
- P4.7. Transient compiler errors retry with bounded backoff. Owners can
  requeue a current held résumé from the job compatibility view.
- P7.4/P8.3/P9.3. Added a daily dashboard summary, worker shutdown handling,
  and contribution and security guidance. Compose gives workers time to
  finish bounded work on shutdown.
- The SQLite and Chrome suite passed 49 tests with three skips. Disposable
  PostgreSQL passed all 20 review cases. Frontend build and type checking,
  mobile smoke, Ruff, and Compose configuration validation passed. The
  focused regression verified private API no-store headers.
- Open local implementation includes recurring generic source discovery,
  editable custom template compilation, broader structured AI tasks,
  and production browser isolation. Live writes still require a sanctioned
  adapter target and explicit owner authorization.

## Controlled workflow implementation 2026-11-30

- P4.7/P5.8. A freshly seeded demo job flows through local matching, material
  generation, durable form preparation, inbox review, and loopback receipt.
  Preparation has fenced leases and bounded retries. It freezes exact fields,
  approved answer provenance, and PDF hashes. Form changes can be prepared
  again and receive a fresh review window.
- P6/P8.3. Revision 0009 retains the history of pre-send cancellations and
  permits a new reviewed intent only after a definite cancellation. Tests
  cover the approval/timeout race, expired preparation leases, interrupted
  sends, and due reminders with a notification backlog.
- P2/P3. Added employer board enrollment, canonical vacancy grouping and
  handoff deduplication, freshness settings, labeled matching outcomes, and
  concurrent budget-reservation coverage using a fake provider.
- P1/P4/P7. Added setup guidance, grouped import and duplicate/date review
  suggestions, owner template selection, editable manual letters and answers,
  and dashboard queue age and estimated matching spend.
- P8/P9. Added clean-install demo and recovery instructions. CI now covers
  the mobile dashboard smoke and the expanded controlled review suite. The
  local browser smoke passed at a 390-pixel viewport. Full release-host and
  live-adapter acceptance remain separate gates.
- Verification passed 44 SQLite/Chrome tests, with two native TeX tests and
  the PostgreSQL backup test skipped. The disposable PostgreSQL 18 review
  suite passed all 19 cases, including the populated upgrade and backup/restore.
  Ruff, `pip check`, frontend build/type check, and local Compose config passed.

## Completion review 2026-11-30

- Audited clean `main` at `fcad7fe`, confirmed public GitHub `main` matches,
  and verified that this commit adds the MIT license. P9.1 is satisfied for
  the existing repository, branch, visibility, and license.
- [CI for the audited commit](https://github.com/Minjunkng/career-agent/actions/runs/46205040373)
  passed locked installs, PostgreSQL review tests, Compose boot, container
  PDF compilation, and the dashboard smoke check. A31 recovery and A33
  unattended acceptance remain open. Local Compose config validation passed.
- Fresh local locked installs, Ruff, `pip check`, the frontend build and type
  check passed. Alembic reported `0008_import_provenance`. The synthetic
  SQLite and Chrome suite passed 31 tests, with the two native TeX cases and
  the PostgreSQL backup case skipped.
- Next implementation slice is P4.7/P5.8. Connect current validated materials
  to a durable preparation task on the controlled ATS, then verify the worker
  flow from a synthetic discovery through review and a single confirmed receipt.
  The existing timed-send test stages the prepared form directly.
- P1–P4 still need complete onboarding and verified import, employer enrollment
  and canonical vacancy/freshness policy, shared AI budgets and evaluation,
  and full application materials with validated editing. P6–P9 still need
  review race and failure coverage, mobile review and notification acceptance,
  release-host recovery, security checks, a 24-hour unattended run, and an
  independent documented install.
- External dependencies are a Docker-capable release host, an owner-approved
  OpenAI API key/model/budget for the synthetic paid smoke, an owner-controlled
  notification destination and credentials if SMTP is selected, and a sanctioned
  applicant portal with permission and explicit owner authorization for the
  real preparation and submission scopes. A formal release requires owner
  authorization. No paid AI or real application action ran in this review.

## Career import provenance slice

- P1.2/P1.3 partial. Migration 0008 records owner-scoped import batches,
  source hashes, untouched PDF/text segments and links to current drafts.
  Imports from structured exports remap evidence to new IDs inside the batch.
- The owner dashboard compares originals and current drafts. Selected verify
  or reject decisions commit atomically, with revision and evidence checks.
  Exact reimports are rejected and old career records remain intact.
- Local regression run with Chrome and Tectonic passed 33 tests, with the
  PostgreSQL-only backup test skipped. The production build, type check and
  Chrome import-review smoke passed. A separate disposable PostgreSQL 17.12
  run passed a populated 0007-to-0008 upgrade and import/review smoke.
- Grouping and contradiction suggestions, trusted LaTeX extraction, and
  broader guided onboarding remain open.

## Review and tracking slice

- Started from `fc6da73` with the prior V3 changes present locally.
- P5.3/P6.1–P6.3 partial. Reused applications, snapshots, events and outbox;
  revision 0007 adds unique submission intents. Controlled review freezes
  exact contact/form values, artifact hashes and target/policy versions.
  The deadline starts on delivery, is stored in UTC, and uses an exact
  elapsed 24 hours. The worker checks policy, dates, document hashes, current
  evidence and form drift before entering the send boundary.
- P6/P7 partial. Review actions, emergency pause, held and uncertain states,
  receipt reconciliation, immutable manual-material revisions, outcomes and
  authenticated activity now have API and dashboard paths. SMTP over TLS is
  optional. The authenticated inbox is the default transport.
- P2/P3 partial. Manual handoff deduplicates exact canonical URLs after
  removing tracking parameters. Distinct requisition query values remain
  distinct. Target roles are now a separate fit score and evidence retrieval
  uses weighted terms, aliases, diverse fact types and exact text passages.
- Final local acceptance passed 31 tests with Chrome and offline Tectonic,
  including a controlled timed multipart POST with the exact PDF and a verified
  receipt. The PostgreSQL-only backup test was skipped in that run and passed
  in the dedicated PostgreSQL run. Ruff, dependency checks, frontend
  build/typecheck and the Compose configuration check passed.
  See [review decisions](decisions/0004-application-review-and-receipts.md).
- Native PostgreSQL 17.12 passed all 13 review integration tests, including
  0006 to 0007 migration with data, concurrent intent claims, Chrome replay,
  and a real backup/restore round trip. Docker remains unavailable on this
  host. The native server was isolated and stopped after testing.
- Added worker heartbeats and backlog visibility, a restored-queue disarm
  command, and an explicitly invoked paid synthetic AI smoke command.
- Production live auto-submit still requires a permitted, expressly authorized
  adapter. Next verify Compose startup/recovery on a Docker host, qualify a
  permitted real applicant-side adapter and exercise configured SMTP and AI.

## V3 session 2026-11-28

- Starting branch `main`, commit `fc6da73`. No committed changes followed
  the audited baseline. The V3 plan was the sole initial untracked file.
- P0.3/P8.3 partial. Added schema readiness, a one-shot Compose migration,
  separate discovery and analysis roles and fair bounded native scheduling.
  Added a pytest collection boundary to avoid scanning private runtime files.
- P3.1/P4.1–P4.5/P4.7 partial. The OpenAI response can rank cited evidence
  within the existing call. Versioned résumés use verified wording, grouped
  sections, ordered-text validation, evidence revisions and configurable
  layout/page limits. The worker checks open state before and after compilation.
- P4.4 partial. The optional Compose materials profile packages pinned
  Tectonic with a private spool and networkless, non-root compiler. Added CI
  PDF smoke. Docker engine and PostgreSQL runtime verification remain blocked
  on this host.
- P4.6/P4.8 partial. The owner can preview a job-specific cover-letter draft
  and get scoped, unexpired approved answers or explicit holds. These
  previews are separate from submission-ready snapshots.
- P5.2/P5.4 partial. Added a controlled local ATS browser test, exact file
  hash and locally staged upload. No real applicant portal was contacted.
- See [the compiler decision](decisions/0003-isolated-material-compilation.md)
  for the spool and runtime boundaries.
- Validation passed: 16 Python tests with Tectonic and Chrome enabled,
  including a real compact PDF through the spool, plus Ruff, pip dependency
  checks, Next.js production build and type checking, and Compose materials
  configuration validation. No paid API requests or real submissions ran.
- Next smallest testable task is to build and smoke-test the isolated
  compiler on Docker with PostgreSQL, then persist reviewed material and
  form fingerprints for the controlled submission worker.

## Historical C0–C9 status at the audited commit

| Milestone and capability | Implementation | Status | Evidence and next action |
| --- | --- | --- | --- |
| C0 · Repository, startup and modes | `AGENTS.md`, `career_agent/settings.py`, Compose | Partial | Existing demo tests/build passed, PostgreSQL SQL generation and Compose config passed. Run the container smoke on a working Docker host. |
| C1 · Owner sign-in, profile, career evidence, bullets and answers | `knowledge.py`, `career-bank.tsx`, migration 0003 | Working on SQLite | Chrome verified profile and approval across an API restart. API tests cover authorization, imports and stale edits. Add import-batch provenance, template management and PostgreSQL verification. |
| C1/C7 · Durable background worker | `worker.py`, `discovery.py`, `matching.py`, Compose | Partial | Independent worker ran twice against real feeds. Tests cover expired lease fencing and matching quotas. Verify container startup, health and restart. |
| C2 · Public board discovery and source health | `discovery.py`, migration 0004, discovery dashboard | Live-verified for Greenhouse, Lever global and Ashby reads | 1,076 unique jobs persisted across two Greenhouse/Lever polls on SQLite. Ashby normalized 79 live listings. Lever EU is fixture-tested. PostgreSQL runtime, freshness policy and cross-source dedup remain open. |
| C3 · Evidence-backed compatibility | `matching.py`, migration 0005, job assessment API and UI | Partial | Real OpenAI adapter is wired to the outbox. Controlled tests cover citations, scoring, eligibility, quotas and recorded usage. Run a paid smoke with an owner-configured key, model and budget. |
| C4 · Automated LaTeX, compiled PDF and review studio | `documents.py`, migration 0006, private artifact preview | Partial | A real offline Tectonic run produced an owner-protected, text-validated PDF. Add OS-isolated container compiler, source editing, cover letters and application answers. |
| C5 · Permitted form preparation | None | Missing | Implement controlled ATS and browser workflow after artifact validation. |
| C6 · 24-hour review and submission | Existing workflow tables, no state machine | Missing | Implement notification, approval, deadline and attempt reconciliation. |
| C7 · Continuous deployment and permitted live submission | Compose and discovery worker | Partial | A sanctioned target and specific owner authorization are required before a real submission validation. |
| C8 · Coverage and usability | Source support matrix and existing discovery UI | Partial | Expand coverage and implement the manual handoff and tracking UI. |
| C9 · Distribution | Existing GitHub origin, README, CI | Partial | Reuse the existing private remote. License and public release require owner approval. |

## Session 2026-11-28

- Starting commit `8f90bc7` on `main`; origin is
  `https://github.com/Minjunkng/career-agent.git`. The specification was present
  as a new local file. The implementation changes are in the working tree.
- Baseline `python -m ruff check .` and `python -m pytest -q` passed with two
  tests. `npm --prefix web run build` and `npm --prefix web run typecheck`
  passed. The existing SQLite demo was at revision `0002_workflow`.
- Added career records and immutable versions, public source schedules and
  leases, job version processing, and persisted versioned assessments.
  Migrations 0003–0006 apply on SQLite. `alembic upgrade head --sql` also
  generated PostgreSQL DDL successfully.
- Final `python -m ruff check .`, `python -m pip check`,
  `npm --prefix web run build`, and `npm --prefix web run typecheck` passed.
  `python -m pytest -q -p no:cacheprovider --basetemp <private-test-directory>`
  passed all 12 tests with the local Tectonic executable and prewarmed cache
  configured. `python scripts/smoke_career_bank.py` passed in Chrome,
  including profile and evidence persistence after an API process restart.
- `docker-compose.exe config --quiet` passed. `docker info` could not connect
  to `docker_engine` on this host. Running Compose and PostgreSQL migrations
  against an actual PostgreSQL server is pending.
- See [source support](SOURCE_SUPPORT.md) for live read-only results and
  [background work](decisions/0002-durable-background-work.md) for the queue,
  authentication and scoring decisions. No live application actions ran.
- Next smallest testable task is the C3 live paid smoke against a minimized
  synthetic profile with an owner-configured OpenAI key, model and budget.
  The next implementation slice adds C4 cover letters and answer planning,
  container-level compilation isolation, and generation of approval-ready
  application snapshots.
