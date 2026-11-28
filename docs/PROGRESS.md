# Implementation progress

[COMPLETION_PLAN_V3.md](../COMPLETION_PLAN_V3.md) is the current backlog.
[IMPLEMENTATION_PLAN.md](../IMPLEMENTATION_PLAN.md) supplies supporting
requirements. See [the audit](AUDIT.md) for release gate evidence.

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
