# Career Agent — Production completion and remediation plan (v3)

**Date:** 2026-11-28  
**Workflow revision:** 2026-11-30 • Scheduled agent, employer-site bank and JobNotifier Canada\
**Repository:** https://github.com/Minjunkng/career-agent  
**Audited baseline:** `fc6da733538af050debb247ad8e5f02c5d7f4b56` (commit identifier embedded in the supplied Git archive)  
**Audience:** Codex in VS Code, maintainers and contributors  
**Status:** Implementation directives; not a claim that the listed work is done.

## 0. Execution contract for Codex

Read this entire file, `AGENTS.md`, `IMPLEMENTATION_PLAN.md`, `docs/PROGRESS.md`, `docs/SOURCE_SUPPORT.md` and relevant architectural decisions before changing code. This document supersedes the earlier roadmap's ordering and adds remediation/acceptance requirements; preserve its compatible product requirements. Retain earlier plans as historical context. If the current checkout is newer than the audited baseline, inspect actual code and tests and skip tasks only with evidence that their gates already pass.

- [ ] Run `git status --short`, `git rev-parse HEAD`, `git log -5 --oneline`, `git remote -v` (redact credential-bearing URLs), and inspect existing changes. Do not discard user changes or recreate the repo. Check current branch and origin. Use a feature branch or the owner's established workflow.
- [ ] Update `AGENTS.md` to reference `COMPLETION_PLAN_V3.md` as the current backlog, `IMPLEMENTATION_PLAN.md` as supporting requirements, and `docs/PROGRESS.md` as the progress tracker. Do not introduce conflicting instructions or duplicate roadmaps.
- [ ] Create or update `docs/AUDIT.md` with baseline commit, feature-to-code mapping, test evidence, and blockers. Record the current environment and what actually ran. Do not use the historical audit as proof of current runtime behavior.
- [ ] Execute the phases below in dependency order; implement actual functionality rather than stopping at planning, mock UI or scaffolding. Work through as many coherent slices as possible each session. Run regression checks after each slice; fix regressions before moving on. Preserve existing public APIs where reasonable; document breaking changes and migrations.
- [ ] Use the existing Python/FastAPI, SQLAlchemy/Alembic, Next.js `web/`, PostgreSQL/SQLite, OpenAI provider, and Tectonic code. Prefer a modular monolith with separately runnable worker roles. Add dependencies only with rationale, compatible pinned versions, lockfiles, reproducible installation and license/security review. Do not migrate to a new framework merely for style.
- [ ] Maintain `docs/PROGRESS.md` with phase/task IDs, status, actual test commands and results, commit/branch, decisions, changed files, and next concrete task. Use `docs/decisions/` for durable architecture decisions. Keep code and implementation plans in Git; keep personal data, credentials, real application documents and runtime state outside Git.
- [ ] Ask for owner input only for genuine external prerequisites, material policy choices, sensitive data, spending, live external actions, licensing or publication changes. Continue independent controlled implementation when a live gate is blocked. Never fabricate a successful test or claim broad website support without evidence.
- [ ] Development, CI and automated submission tests must use synthetic profiles and a controlled local/sanctioned test portal. Paid API smoke tests require a configured key and authorized budget. Real applicant-side submissions require permitted platform behavior and an explicit owner-authorized deployment/test scope. Never submit fake applications to real employers to test code.
- [ ] Make incremental scoped commits when authorized, after reviewing `git diff` and checking for secrets/PII. Never force-push, rewrite shared history, change repo visibility or add a license without owner authorization.

**Status vocabulary:** `MISSING`, `PARTIAL`, `FIXTURE_VERIFIED`, `INTEGRATION_VERIFIED`, `LIVE_READ_VERIFIED`, `LIVE_WRITE_VERIFIED`, `BLOCKED`, `REGRESSION`. Apply to each capability separately. A migration, button, provider class, mock response or stub is not a complete feature. A fixture-tested write path is not a live-verified write path. A successful public feed GET does not authorize application POSTs.

## 1. Product requirements and definition of success

Build a self-hosted, single-owner-per-instance, open-source recruitment service. The owner sets up a persistent career bank, preferences, résumé templates, a list of career websites and a submission policy. Career Agent schedules its own background agent to check the website bank and JobNotifier Canada, assess verified postings, prepare complete applications and submit through authorized employer portals. The dashboard shows source coverage, exceptions, review deadlines and confirmed outcomes. The workflow runs without VS Code, an active ChatGPT session or an open dashboard.

Confirmed user requirements:

1. Prestored personal information, experience, projects, skills, education, qualifications, reusable résumé points and application answers, edited and verified by the owner.
2. A persisted, owner-managed bank of approved career websites. A scheduled agent checks enabled sites using public feeds, structured HTML and supported read-only browser skills. Store each site's scan status, provenance and capability limits.
3. A built-in source for [JobNotifier](https://my-job-notifier.vercel.app/) that processes the entire current Canadian inventory at enrollment and subsequent polls. Both sources feed one evidence-based matching and application workflow. Use one application record and one submission ledger per canonical vacancy.
4. Tailored LaTeX résumés, actual PDF compilation and private preview, plus screening answers from approved evidence. If an employer requires a cover letter, use owner-supplied content or route the application to manual completion.
5. Automated navigation, completion and uploads on supported application portals, with an intelligent fallback and actionable exception handling.
6. A final review window: user can inspect the compiled PDF, source, answers and posting; approve now, reject, hold/edit, or take no action. **Default review duration is 24 elapsed hours; silence results in submission when the owner has explicitly enabled auto-submit and all safety/eligibility gates pass.** Do not require per-application approval in this enabled mode. Do not silently enable real submission during onboarding or testing.
7. Continuous background operation, durable deadlines and recovery, notification and tracking, a unified dashboard, and a global pause/emergency stop.
8. Other users can clone the existing GitHub project and run independent instances with their own data and configuration. No maintainer-specific data in distributed files.

### 1.1 Source coverage and application eligibility

- Poll each enabled career website and JobNotifier according to its schedule. The owner registers websites and approves their capabilities once. Discovery and matching then run without pasting individual postings.
- Ingest every distinct current JobNotifier vacancy with confirmed Canada eligibility, including Canada–US roles and remote roles explicitly open to Canadian applicants. Generic remote, unknown and non-Canadian openings are ineligible for the JobNotifier Canada queue. Keep upstream provenance and geographic evidence. Process the first successful inventory, including roles already listed at enrollment, and subsequent additions and changes. Failed or partial scans preserve the prior inventory.
- Assess both inputs against the same verified career bank and owner eligibility settings. Applications from the first JobNotifier inventory can proceed under a standing policy that explicitly allows initial inventory and checks employer status and freshness. A listing alone supplies no proof that the employer is accepting applications. Surface a specific hold for uncertain geography, missing details, ineligible or closed roles, unresolved required fields and unsupported employer portals.
- Resolve the original employer application destination before preparing the application. The scheduler invokes versioned agent skills for permitted discovery, evidence-backed matching, material preparation and form interpretation. Skills use typed inputs and results. Keep clocks, allowed destinations, schema checks, submission policy, attempts and receipts under application control.
- Use verified ATS posting identity, employer and requisition ID, or a verified canonical application URL to deduplicate across sites and JobNotifier. Preserve distinct requisitions with similar titles. Hold ambiguous aliases before submission, and use the same durable duplicate check for retries, restarts, reopened postings and owner-recorded manual submissions.

Proposed defaults include 60-minute source polling, a 15-minute minimum for current supported adapters, a minimum compatibility score of 80, a configurable one-page résumé, a reminder 2 hours before deadline, UTC persistence with local display, and conservative application limits. Provide explicit setup for hard eligibility requirements, salary and region preferences, freshness and auto-submit policy. Unknowns require review. A fresh installation has auto-submission disabled. The owner may enable the 24-hour policy once for eligible applications within its authorized scope.

### AI defaults for a ChatGPT Plus owner

The scheduled agent has a local execution path. Match real postings against verified evidence, select approved wording for résumés, reuse current approved screening answers, and hold unsupported required fields for owner review. Default external AI spend is zero. When explicitly enabled, the scheduler invokes a connected AI provider for bounded interpretation or assessment under the owner's usage limits. The worker continues scheduled discovery and local processing when external inference is unavailable.

For optional AI assistance, prefer the official **Sign in with ChatGPT** plan-usage path for eligible open-source apps. Require the owner's explicit consent to share their allowance. Default to owner-triggered requests and one in flight, select a compatible model from the account's available models, and respect the applicable ChatGPT usage limits. Any background enrichment requires explicit opt-in and a request limit. Keep extra credits and separately billed API fallback disabled by default. If plan access is unavailable or exhausted, continue local processing and show the reason. Verify eligibility, supported model capabilities, and unattended credential renewal before claiming this path works. A separately configured OpenAI API key remains an optional advanced feature. [OpenAI plan-usage documentation](https://developers.openai.com/siwc/token-sharing-open-source) · [ChatGPT Plus billing and limits](https://help.openai.com/en/articles/6950777-what-is-chatgpt-plus)

### 1.2 Workflow and ownership of decisions

```text
Verified profile + policies + templates
                  |
Scheduler -> background agent -> career websites + JobNotifier Canada
                  |                         |
                  |                 read -> verify -> normalize -> deduplicate/version
                  |                         +-> closed/changed -> invalidate pending work
                  v
      freshness/eligibility/prefilter -> local requirement extraction + evidence matching
                  |                     -> deterministic score + policy decision
                  v
      qualifying job -> document/answer planner -> safe TeX render/compile/validate
                  v
      inspect permitted form -> resolve required fields -> prepare/upload where permitted
                  v
      freeze package + form schema + versions -> notify -> durable review window
                  |
       approve now | 24h silence (enabled policy) | reject/hold/edit
                  v                               +-> cancel/hold/regenerate
      deterministic preflight -> claim submission intent -> execute authorized adapter
                  v
      confirmed receipt OR definite failure OR uncertain/reconcile/manual action
                  v
      tracker + notifications + audit events -> continue discovery
```

Optional AI can improve language understanding, semantic ranking and grounded drafting. Code controls scheduling, validation, budgets, permissions, file rendering, deadlines, browser execution and status transitions. The local workflow continues while optional AI access is disabled, unavailable or exhausted.

## 2. Baseline findings — do not regress working components

Source inspection of the supplied archive, not a new live execution. The archive contains migrations through `0006_resume_artifacts`. The original `docs/PROGRESS.md` reports 12 backend tests, lint/pip checks, frontend build/typecheck, Chrome persistence smoke, native Tectonic PDF and read-only public feed tests. It reports Docker daemon unavailable, PostgreSQL runtime unverified, paid OpenAI smoke pending and no live application actions. Preserve this distinction in the audit. The previously attempted independent test collection was blocked by the local SDK/environment; rerun on an appropriate host. Do not treat these historical counts as the latest test results.

| Baseline code / evidence | State at audited commit | Required remediation |
|---|---|---|
| `career_agent/knowledge.py`, `web/app/career-bank.tsx`, migration 0003 | Profile and verified versioned facts/bullets/answers; PDF/text/JSON imports; SQLite persistence reported | Structured import, provenance, richer contact/policy data, template management, PostgreSQL and onboarding checks |
| `career_agent/discovery.py`, migration 0004, `docs/SOURCE_SUPPORT.md` | Configured Greenhouse, Lever and Ashby public feeds; recurring polls; source-scoped identity | Employer/board discovery, freshness/backfill policy, cross-source dedup, permitted generic extraction, additional sources |
| `career_agent/matching.py` | Real OpenAI provider code; deterministic requirement scores, evidence IDs, quota/budget logic | Paid smoke; high-recall retrieval and filtering, separate qualification/preference fit, shared AI service and usage limits |
| `matching.select_evidence` / `matches_preferences` | Top 12 by simple word intersection; substring title gate | Hybrid retrieval, synonyms, configurable hard/soft policies; avoid false negatives |
| `career_agent/documents.py`, migration 0006 | Fixed article résumé with name/location/email, up to six selected claims; actual native compiler and text/page validation | Professional sections, tailored writing, templates/editing, letters/answers, isolated compiler, versioned complete package |
| `Dockerfile`, `compose.yaml`, `.env.example` | API/web/DB/worker; compiler not packaged or wired into worker environment | Reproducible offline compiler and browsers, configuration, volume/health/restart checks, PostgreSQL runtime |
| `career_agent/worker.py` | Sequential `poll_once`, `generate_once`, `analyze_once` with `continue` | Avoid starvation; split roles or fair bounded scheduling; durable downstream tasks and health |
| `career_agent/storage.py`, migration 0002 | `applications`, `snapshots`, `events`, `outbox`, `mock_receipts` exist | Extend existing schema for complete application workflow, attempt tracking, deadlines, immutable versions, receipts |
| `career_agent/settings.py` | Rejects `live_enabled` unconditionally | Replace only with capability/authorization-checked live mode after controlled gates; never just remove guard |
| `career_agent/main.py` | Owner-protected knowledge/discovery/assessment/artifact routes and explicit demo endpoint | Real application review/actions/settings/activity endpoints; retain demo isolation |
| `tests/`, `.github/workflows/ci.yml` | Existing demo/unit checks and Compose demo CI | Full integration/PostgreSQL/browser/clock/crash/release gates |
| `docs/SOURCE_SUPPORT.md` | Reported live reads: 771 Greenhouse + 305 Lever (1,076 unique), 79 Ashby; Lever EU fixtures | Actual capability matrix for read/prepare/submit; no implication of permission to write |
| Repository root | Existing remote, no license in archive | License/visibility verification and owner approval; release docs, clean-install and privacy checks |

Audit the current checkout for any additional defects. In particular, test whether closed postings can still receive artifacts, whether config/model/template changes invalidate stale artifacts, whether multiple workers can claim the same work, and whether discovery or document work can starve matching. The code's version checks and serialized workspace transaction are useful starting points, not proof of all downstream invariants.

## 3. Target runtime architecture and data contracts

### 3.1 Components

Reuse existing packages and add modules only where responsibilities need separation. Names below are proposed, not mandatory duplicate files:

```text
career_agent/
  knowledge.py          # profile, facts, imports, approvals (extend)
  discovery.py          # adapters, sources, normalization (extend)
  matching.py           # ranking and evidence (extend)
  documents.py          # artifact generation (extend)
  ai/                   # provider interface, schemas, budgets, prompts, retrieval
  templates/            # trusted rendering and template catalog
  applications/         # planner, state machine, policy, snapshots, attempts
  browser/              # restricted execution, mapping, adapter contracts
  notifications.py      # delivery, retry, durable events
  worker.py             # worker entrypoint and roles; preserve existing CLI
  storage.py            # existing SQLAlchemy metadata + new tables
  main.py               # existing API + routers
web/app/                # existing Next.js dashboard, onboarding, review, monitoring
migrations/versions/    # additive revisions after actual current head
scripts/                # smoke tests, backup/restore, diagnostics
fixtures/               # synthetic boards and controlled ATS
 tests/                 # unit, integration, browser, failure, migration
 docs/                  # progress, audit, runbooks, capabilities, decisions
```

Start with PostgreSQL-backed durable tasks and the existing outbox. Redis/Celery is optional if justified; do not introduce another queue as a prerequisite. SQLite remains useful for local demo/tests, but production concurrency and locking must be verified on PostgreSQL. Worker roles: discovery/scheduler, AI analysis, material generation, browser preparation, submission/reconciliation, notifications. Roles may share code/image and be deployed independently. No remote AI call, HTTP fetch or browser session should hold a database transaction open.

### 3.2 Persistent entities and versioning

Extend/reuse current tables; avoid duplicate sources of truth. Define migrations, indexes, uniqueness, explicit UTC timestamps, relationships and retention for:

| Entity | Required fields / invariants |
|---|---|
| Profile, career facts, fact versions | Owner, revision, source provenance, normalized facts, approved text, verification state, superseded/retired status |
| Import batch | Source document identifier/hash, pages/segments, extraction status, draft candidates, owner decisions, duplicate detection |
| Template/version | Trusted template ID, version/hash, sections, layout constraints, compiler policy, owner approval |
| Employer/source | Canonical employer, adapter, board/domain, permission/read/prepare/submit support, health, schedule, last/next poll |
| Job/version/alias | Canonical vacancy ID, source-specific IDs, stable requisition ID/link, raw hash, normalized fields, publication/seen dates, open status, duplicate relationships |
| Assessment | Job version, profile/evidence versions, retrieval/scoring/policy/model config, evidence citations, eligibility, score, rationale, timestamp |
| Application | Canonical job, owner, current state, current snapshot, state version, decision/hold reasons, next action, created/updated timestamps |
| Material/artifact | Type, protected storage location or bounded DB blob, hashes, template/version, claim manifest, validation result, compiler version |
| Form schema/mapping | Adapter/schema version, authorized target, field types/options/required status, mapping provenance, schema fingerprint |
| Snapshot | Immutable package containing exact materials/answers/form schema/job and evidence versions/policy authorization reference; hash and creation timestamp |
| Review | Snapshot ID, policy version, notification delivery evidence, review start/deadline, decision and actor, decision timestamp |
| Attempt/receipt | Unique intent/idempotency key, snapshot, adapter, lease/fencing token, timestamps, result, external confirmation/receipt or uncertainty |
| Tasks/outbox | Type, payload reference, idempotency key, status, availability, lease, fencing token, retry count, last error, dead letter/replay |
| Policy/usage/events | Versioned settings, submission authorization scope, limits/reservations/actual usage, redacted audit event history |

Use foreign keys and constraints for identity, non-null deadlines when under review, unique application per owner+canonical vacancy, unique submission intent and receipts. Do not use source-specific job ID alone to enforce cross-source duplicate applications. A migration must preserve existing profile/facts/versions/jobs/assessments/artifacts. Keep migration rollback/restore instructions and test existing data upgrades. Persist UTC timezone-aware timestamps, not browser timers or local naive strings. If using ISO text during migration, enforce uniform canonical UTC formatting and validate ordering. Store large artifacts privately; hashes must verify bytes, not mutable paths.

### 3.3 Durable orchestration

- [ ] Use transactional outbox transitions for discovery, analysis, materials, form preparation, review, submission and notification. Creation of work and its initiating state transition must commit together. Consumers are at-least-once; make handlers idempotent.
- [ ] Implement atomic claim/lease, heartbeat, fencing, bounded retries with jitter, dead-letter records and explicit requeue. Use existing transaction mechanism safely or PostgreSQL row locks/conditional updates; verify behavior with two workers. Stale workers cannot finalize new owner state.
- [ ] Use typed payloads and version keys; no untrusted payload code execution. Reject stale inputs at claim and completion. Invalidate or hold pending snapshots when material facts/job/form/policy change, without deleting historical artifacts or submitted records.
- [ ] Add fair scheduling: one task or bounded batch per turn, due review/submission and notifications not starved by feed inventory or AI backlog. Backpressure and limits per task/provider/source. Expose queue depth, oldest task age, last heartbeat and failure reasons.
- [ ] Recovery: startup reclaims expired safe leases; uncertain external writes must be reconciled, not blindly retried. Stop/restart cannot reset review windows. Worker shutdown drains or releases safe tasks. Manual replay is auditable and respects permissions.

## 4. Dependency-ordered completion backlog

Use IDs below in commits, progress records, test names where useful and issue tracking. Some tasks can run in parallel, but no live submission before controlled workflow, authorization and preflight gates are proven. Deliver a vertical slice for one permitted platform before expanding write coverage. Do not postpone deployment fixes that block the vertical slice.

### P0 — Baseline verification and foundations (C0/C7 remediation)

- [ ] P0.1 Run baseline Python 3.14/Node 24-compatible setup as recorded in CI (or document current supported version changes). Verify lockfile installation, lint, test collection, Alembic head(s), frontend build/typecheck. Record actual results; install missing SDK/dependencies on appropriate host, not as hidden code changes.
- [ ] P0.2 Start real PostgreSQL with Compose or a disposable instance. Test fresh migrations, upgrade from audited revision 0006 with synthetic existing records, constraints, concurrency/locking, rollback via backup restore. `alembic upgrade head --sql` alone is insufficient.
- [ ] P0.3 Implement trustworthy readiness and health endpoints: DB migration/connection, worker heartbeat, enabled feature prerequisites (AI/compiler/browser), queue age; don't leak private config. Use a one-shot migration service or migration lock before workers start. Preserve localhost defaults.
- [ ] P0.4 Establish explicit runtime modes: `demo` (fake only, no network writes), `live_dry_run` (permitted real reads/AI/documents, no real application submit; preparation only when permitted and non-mutating or explicitly authorized), `live_enabled` (owner-approved scoped adapters and policy). Reject incompatible configurations, expose mode in UI. Keep current hard refusal until P6 permits a guarded replacement. Never fallback to fake in live mode.
- [ ] P0.5 Define task contracts, IDs, version invalidation, audit log schema and integration fixtures. Extend current storage/migrations instead of replacing them. Pin dependencies; document environment and prerequisites.

**Gate P0:** fresh PostgreSQL boot and upgrade tested, existing tests run or precisely blocked, demo/live modes segregated, no personal data or secrets in tracked tree, progress updated. A missing Docker daemon is an explicit external blocker, not a pass.

### P1 — Career knowledge bank and onboarding (C1)

- [ ] P1.1 Extend existing Profile/Fact schemas without losing existing data: name, verified contact details (phone and links where needed), location, role/employment history, education, dates, projects, skills, certifications, achievement metrics, work authorization/constraints as explicitly provided, languages, portfolio, preferences. Separate preferences from claims; avoid collecting unnecessary sensitive data.
- [ ] P1.2 Add structured import workflow for PDF selectable text, text, JSON and trusted LaTeX text extraction; optional DOCX/OCR only if justified. Preserve document/page/segment provenance and hashes. AI extraction creates drafts, not verified facts. Group records by employer/role/project/degree; identify duplicates and contradictions; ask owner to resolve material uncertainty. Make manual entry/import/export available without paid AI.
- [ ] P1.3 Build import review UI: original text vs extracted facts, edit/approve/reject in batches, individual evidence links, duplicate suggestions. Store revision history and invalidate dependent bullets/answers/assessments/snapshots on corrections. Do not silently overwrite verified facts.
- [ ] P1.4 Add role-specific approved bullet variants, typed skills and tags, dates/metrics/source support. Answer bank records exact question, normalized intent, answer, scope (global/employer/role), evidence, approval date/expiry and optional sensitivity. Expired or mismatched answers must not auto-fill. AI drafts only become reusable approved answers after owner approval.
- [ ] P1.5 Guide the owner through sign-in, profile import and verification, preferences, templates, sources, notification tests and submission policy. Present AI connection and budget as optional settings. Show incomplete prerequisites for each feature. Apply preference changes without a service restart. Leave work authorization, citizenship, salary, clearance, disability, demographics and legal declarations unset until provided.
- [ ] P1.6 Protected data import/export, backups, retention and owner-confirmed deletion; keep personal uploads/generated files out of public web paths and Git. Authentication and object-level access on all endpoints, private no-store artifact responses.

**Gate P1:** a second synthetic user can install independently, import a multi-role résumé, review facts, approve bullets and answers, restart services and retrieve identical verified records; edited/retired facts invalidate dependent work; unauthorized access denied; no hardcoded owner data. Real PII not required for tests.

### P2 — Discovery coverage, freshness and high recall (C2/C8 remediation)

- [ ] P2.1 Preserve current Greenhouse, Lever global/EU and Ashby adapters and read-only smoke CLI. Verify documented schema/pagination/rate limits with official provider docs; record dates and restrictions. Validate all pages before declaring a complete scan. Add contract fixtures for partial/malformed/rate-limited responses, empty feeds, reopened jobs and source outage.
- [ ] P2.2 Employer registry with approved domain, company career URL, aliases, source status/permissions. Add bulk CSV/import, board URL detection and **automatic source discovery** from owner-selected employer/industry/region lists and permitted public career links, sitemaps/structured JobPosting data or authorized search APIs. Auto-enroll only known safe/permitted public read adapters; uncertain sources become review suggestions. Do not require manual entry for every vacancy. Record discovery provenance, quotas and source coverage; no arbitrary crawling of the web.
- [ ] P2.3 Add generic read-only HTML/JSON-LD career page adapter for authorized domains, bounded crawl depth/pages/size/time, approved redirects and robots/terms checks. Treat publicly visible content as data, not permission to automate writes. Use explicit allowlist and URL validation; prevent SSRF including loopback/private/link-local/metadata IPs and DNS rebinding. Fixture tests for parser drift and malicious URLs. Never bypass CAPTCHA, authentication, access controls or rate limits.
- [ ] P2.4 Expand source integrations in a prioritized capability matrix: SmartRecruiters/public feeds where available, Workday permitted portals, relevant government boards, employer feeds, opt-in job-alert email ingestion, LinkedIn/Indeed official/permitted integrations or alert/manual handoff. Do not implement prohibited scraping or claim universal coverage. Prefer durable APIs and employer feeds over brittle selectors. Each adapter independently reports discovery/form preparation/submission support.
- [ ] P2.5 Normalize employer, title, description/raw hash, role category, location/remote scope, employment type, salary/currency when disclosed, application link, requisition ID, published/updated/deadline times, seen/open status, provenance. Unknown dates/salary/location stay unknown. Display published vs first seen separately.
- [ ] P2.6 Cross-source dedup: canonical employer+requisition ID or verified canonical application URL first; conservative normalized title/location/description similarity as candidate alias only. Do not merge distinct requisitions merely because titles match. Persist aliases and canonical mapping transactionally; migrate existing rows carefully. Prevent duplicate applications across aliases, reopened or updated jobs unless owner explicitly approves a genuinely new requisition.
- [ ] P2.7 Freshness/backfill rules: initial inventory can be ranked but defaults to no mass application to stale/unverified jobs; configurable first-seen/published age and unknown-date policy. Subsequent new/changed postings flow automatically. Only mark closed on authoritative complete scan or verified closure; never on partial/error feed. Closed/changed job cancels or holds pending work; last-known-good inventory retained. Before applying, recheck live open state and current application target.
- [ ] P2.8 Scheduling: per-source interval within limits, jitter, cache/conditional requests where supported, 429 Retry-After, exponential backoff, timeouts, health and timestamps. Separate discovery from slow AI/browser work. UI shows source freshness, missed polls, queue/backlog, failures and how to add sources. Distinguish periodic detection from real time.
- [ ] P2.9 Improve prefilters: only confirmed hard exclusions drop jobs. Replace exact target-role substring gate with normalized titles, synonyms/role families, fuzzy/semantic ranking and configurable broad-match fallback. Preserve adjacent/transferable opportunities (Software Engineer vs Software Developer) for assessment. Soft preferences influence ranking, not elimination. Record reasons for skipped jobs and sample filtered cases for false-negative review.
- [ ] P2.10 Verify JobNotifier Canada coverage from enrollment through a second unattended poll. Process every available feed page through a bounded, resumable import if needed. Preserve first-seen and employer publication dates separately. Persist the source's listing ID, geography evidence, original URL, verified employer target and status of detail enrichment. Resume outstanding details fairly across polls so an enrichment request limit does not permanently exclude later postings. Record separate counts for imported, verified, held and excluded listings.
- [ ] P2.11 Connect the maintained career-site list and JobNotifier Canada to the same durable agent queue. Verify a full first inventory and incremental updates, then group shared observations by canonical vacancy. Record conflicting geography or target identity as review exceptions. Treat removal from JobNotifier as a source inventory change and verify employer closure independently.

**Gate P2:** real permitted career websites and JobNotifier Canada populate PostgreSQL. A second unattended poll detects additions and updates, retains data on source errors, and groups shared vacancies into one canonical application. Test initial inventory, Canada eligibility, unsupported sites, stale and closed roles, and separate requisitions with similar titles. Report live reads and controlled tests separately.

### P3 — Runtime AI and compatibility engine (C3)

- [ ] P3.1 Make deterministic matching against real postings and verified evidence the default when external inference is disabled. Retain FakeProvider solely for demo and tests. Reuse the typed provider interface for optional extraction, matching, résumé selection, screening and field suggestions. Validate model and schema support, bound requests and expose refusals or unavailable features. Verify official ChatGPT plan usage separately with owner consent and the preview's supported request format. [Current preview limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)
- [ ] P3.2 Replace fixed top-12 word overlap with hybrid retrieval: normalized lexical search/BM25 or equivalent, tags/skill synonyms, structured dates/role fields, optional embeddings/pgvector behind a feature flag, per-requirement retrieval, reranking and bounded context. Keep deterministic baseline without embeddings. Prioritize verified evidence and diversity across roles/projects; include exact supporting passages and versions. Never omit evidence solely because its wording differs.
- [ ] P3.3 Extract requirements with source excerpts and mandatory/preferred distinction; evaluate direct, transferable, partial, missing and unknown with citations to verified evidence IDs. Validate IDs and supporting excerpts against sent context. Treat descriptions and web content as untrusted data; no model instruction from postings. Contradictions and uncertain mandatory eligibility hold rather than pass.
- [ ] P3.4 Compute transparent deterministic qualification score (retain/document existing values unless calibration justifies change), separately compute preference fit and explicit hard eligibility, then prioritize by score, freshness/deadline, user preference and cost. Do not portray score as hiring probability. Unknown optional criteria do not automatically disqualify. Version weights/thresholds/policy; explain score and gaps in UI.
- [ ] P3.5 Cache by job version, profile/evidence revision, retrieval/model/prompt/schema/scoring configuration. Requeue safely on owner edits or config changes; do not reuse obsolete results. Use transactional outbox and fair backfill ordering; never let one old inventory prevent newly published high-priority jobs.
- [ ] P3.6 External inference defaults to zero spend. For connected ChatGPT plan usage, follow the owner-triggered and concurrency defaults above and expose unavailable or exhausted allowance. For optional separately billed API usage, reserve estimated spend before a call, enforce shared and per-task ceilings and settle reported usage. Per-model spending ceilings are an optional enhancement for separately billed API usage. Redact credentials and prompts in logs, send minimum relevant data, and disclose external processing before opt-in.
- [ ] P3.7 Evaluate direct, transferable and unknown matches, sparse and large evidence banks, synonym titles, misleading claims and prompt injection. Record recall and ranking thresholds and use owner feedback without changing verified facts. Smoke tests for optional external inference use synthetic data, explicit consent and the corresponding account limits. Verify separately billed usage only when authorized.
- [ ] P3.8 Run the agent as part of the scheduled worker pipeline. Reuse existing source adapters, local matching, paid provider, form interpreter and document services as bounded skills with versioned typed contracts. Verify that a scheduled run can invoke enabled AI assistance for both source types, and that quotas, provider outages and restarts retain queued work and permit local fallback. Record the skill version and reason for each agent decision.

**Gate P3:** unattended real discovery produces stored, explainable assessments against approved evidence with external inference disabled. Retrieval covers synonym and transferable examples. Show eligibility separately from compatibility. Uncertain mandatory criteria hold for review. Verify optional ChatGPT plan usage and separately billed API smoke independently before claiming either mode is supported.

### P4 — Professional résumé, LaTeX and screening answers (C4; priority)

- [ ] P4.1 Introduce typed material plan: profile/contact, ordered sections, roles/organizations/dates, education, projects, skills, bullet variants, per-claim verified evidence references and exact evidence revision. Retrieve strongest evidence by job requirements and coverage; avoid duplicate claims. Do not retain the current six-claim ceiling as the universal product rule. Keep concise templates and role-appropriate page limits.
- [ ] P4.2 Select and order approved résumé bullets locally. Optional AI rewriting requires opt-in and evidence checks for numbers, dates, skills, responsibilities, seniority, employers and results. Where support is ambiguous, use approved wording or hold for owner review. Retain versioned evidence and preserve model and prompt provenance for AI drafts.
- [ ] P4.3 Implement professional templates (at least one ATS-friendly single-column baseline and a configurable alternative), consistent heading/contact/experience/education/project/skills sections, readable typography and layout. Trusted template variables and controlled Jinja2 or equivalent renderer; escape data independently of template source. Allow owner import/edit of existing `.tex` templates with version/hash, approved placeholders, bounded assets and validation. Do not promise compatibility with every ATS or force all documents to one page regardless of content.
- [ ] P4.4 Add actual PDF generation to Docker: pinned Tectonic build/binary and checksums, prewarmed bundle/cache at build time, read-only offline runtime cache, compiler health check and configuration paths. Wire into worker deployment (`CAREER_AGENT_TECTONIC_EXE`, `CAREER_AGENT_TECTONIC_CACHE` or documented replacement); fail visibly if compiler unavailable. Native compile remains supported. Use non-root isolated process/container, no shell escape, no network, no host files/credentials, read-only root/cache, per-job temp workspace, no unsafe mounts, strict CPU/memory/time/output limits. `--untrusted --only-cached` alone is not OS isolation. Test attempted file reads, shell execution, network, oversized and hung compilation. Never run untrusted LaTeX in API process or privileged container.
- [ ] P4.5 Validate compiled PDF: valid file, page limit by policy, selectable text/extraction and reading order, required sections/contact, exact approved claims, font/layout/overflow checks (including representative rendered pages), bounded file size. If too long, remove lower-ranked content or use allowed layout variant, not unreadable font shrinkage. Store source and PDF bytes/hashes, warnings, compiler/template version, evidence manifest and profile/job revisions. Private protected download; safe filenames and MIME.
- [ ] P4.6 Prepare screening answers from the answer bank and verified facts. Optional AI can suggest grounded drafts for unfamiliar open-ended questions with provenance and length constraints. Unknown or high-risk facts, expired answers, legal attestations and subjective choices that require confirmation hold for owner review. Only the owner can approve new reusable answers. Leave optional cover-letter fields blank by default. When a letter is required and the owner has supplied none, hold or route to manual completion.
- [ ] P4.7 Connect automatically: qualifying current assessment emits material task; artifacts/package validated then form inspection/preparation task. No manual résumé generation click needed. Check job open and versions at start and finalization; stale artifacts become obsolete and cannot enter review. Retry recoverable compiler/provider errors with bounds; offer explicit retry of held/failed generation, including after template fixes.
- [ ] P4.8 Provide compiled PDF preview, a `.tex` source editor, answer editing, section regeneration, diffs, the original posting, evidence, warnings and export. Validate and sandbox source edits. Each edit creates an immutable version and invalidates prior preparation and deadlines. Support per-job template choices and preserve exact submitted files.

**Gate P4:** a real qualifying posting or CI fixture automatically generates a tailored résumé, an actual PDF in Compose, grounded screening answers and an evidence manifest with external inference disabled. The source recompiles in the sandbox after edits. Unsupported claims, unsafe LaTeX, stale jobs and failed validation hold. Test readable PDFs with multiple representative synthetic careers.

### P5 — Actual application preparation and browser automation (C5; priority)

- [ ] P5.1 Add pinned Playwright and browser binaries to dedicated non-root browser worker, with isolated per-application browser contexts, bounded timeouts/steps/resource usage, secure optional session storage, restricted destinations, encrypted or OS-protected credentials, and redacted logs. Browser worker must not have AI API keys, database admin credentials, or arbitrary access to host filesystem. Browser requests and uploads are mediated by scoped services; compiler stays isolated separately.
- [ ] P5.2 Create a local controlled ATS test application supporting multi-step pages, file uploads, label/role/ARIA mappings, conditional questions, dropdowns, checkboxes, dates, validation errors, schema drift, authentication challenge simulation, duplicate receipts, server success/timeout/failure cases and final confirmation. The fixture must run in CI without external services. Test submissions go exclusively to this fixture or separately sanctioned test targets, never to actual employers by default.
- [ ] P5.3 Define adapter interface: `inspect(target) -> FormSchema`; `plan_fields(schema, snapshot) -> FieldPlan`; `prepare(plan) -> PreparedForm`; `verify_prepared(prepared, snapshot) -> Verification`; `submit(authorized_intent) -> AttemptOutcome`; `reconcile(attempt) -> AttemptOutcome`. Capability flags for discovery, inspect, draft/prepare, upload and submit are independent and permission-scoped. Verify actual supported provider/applicant-side mechanisms from current official documentation/terms; employer-side authenticated API keys are not assumed available to applicants.
- [ ] P5.4 Map contact details, links, education, employment history, dates, verified qualifications and approved answers deterministically. Validate control type, label, options, length and state, plus the MIME type and hash of uploaded résumés or owner-supplied attachments. Reinspect conditional fields and bound multi-step navigation to allowed destinations. Hold ambiguous actions for review. Final submission is a separate operation.
- [ ] P5.5 Hold unfamiliar required fields for owner review when deterministic mapping cannot resolve them. Optional AI suggestions use minimal sanitized schema and scoped evidence to return a typed field ID, value, evidence IDs and reason. Validate each suggestion against the current snapshot, approved reuse scope and form options. Treat DOM content as untrusted. Keep browser actions, credentials and submission authority under deterministic control.
- [ ] P5.6 Separate inspection/planning from actual external form mutation. A dry-run must never send an application, send notification to employer, create account, accept terms, or perform an irreversible external action. Uploading files or clicking Next/Save may itself disclose PII or create a server-side draft: only do so when the owner has authorized that preparation scope and site permits it. Otherwise prepare locally from schema and replay during authorized submission; show this distinction in UI. Do not keep a fragile live browser tab open for 24 hours.
- [ ] P5.7 Implement one genuine applicant-facing adapter for a permitted platform before generalizing. Choose based on verified permission and test availability; prioritize Greenhouse/Lever/Ashby where applicant-side paths actually permit automation. Add controlled integration tests for each adapter and capability. Add generic DOM/accessible-tree form interpreter and bounded vision/AI fallback only for allowed sites. Save validated field mapping by adapter/site/schema fingerprint; invalidate on drift. Unsupported pages generate manual handoff task with package and exact link; no fake success state.
- [ ] P5.8 Auto-prepare from validated materials: inspect current form, resolve every required question, verify completeness and exact uploaded or planned artifacts, freeze required fields/options and values. New required questions, expired answers, uncertain identity/legal declarations, authentication/MFA/CAPTCHA, protected choices, website restrictions or unknown submission semantics place application on hold. Do not infer or fabricate sensitive demographic/legal responses, bypass challenges, impersonate employer-side API credentials or accept legal commitments automatically without appropriate owner confirmation.
- [ ] P5.9 Build form review screen with field-by-field exact answers and provenance, missing fields, artifact names/hashes, job and adapter, schema changes, prepare status (locally staged vs permitted site draft), manual continuation and edit/retry. Owner edits invalidate snapshot and require revalidation before new review. No raw credentials or unnecessary personal information in audit logs/screenshots.
- [ ] P5.10 Verify the same complete form preparation contract for eligible jobs discovered directly and through JobNotifier. Every required field and attachment must be resolved against the live employer form before the review window starts. Use typed agent suggestions and approved profile evidence. Hold incomplete or ambiguous cases with a specific reason and the original employer link.

**Gate P5:** a qualifying job automatically generates materials, maps all required fields, populates a multi-step controlled ATS form and uploads exact PDFs, stops before final submission, and produces an approval-ready package. No manual copy/paste. Form drift, ambiguous or malicious questions, rejected uploads, authentication challenges and prohibited destinations reliably hold. At least one real permitted applicant-side preparation integration verified where available; otherwise mark external capability blocked, not complete. Record evidence and limitations per adapter.

### P6 — 24-hour approval, deterministic submission and reconciliation (C6; priority)

Implement the user-confirmed default: after materials and form answers are complete and validated, the user is given a 24-hour review window; if the explicitly enabled policy permits, submit after 24 hours without a response. Approval must be possible immediately, but silence is not a blocking manual approval requirement under that policy. Safety gates take precedence. Do not use AI to decide whether to press the final submission button.

#### P6.1 State machine

Use explicit persisted state and transitions. Existing `applications`, `snapshots`, `events` and `outbox` are foundations; `mock_receipts` must remain fixture-only and not represent real submission evidence. Suggested states (adapt names consistently to existing conventions):

| Current state | Event / condition | Next state / action |
|---|---|---|
| `new` / `qualified` | Current qualifying assessment | `generating` |
| `generating` | Validated material package | `preparing` |
| `preparing` | All required fields resolved, allowed and validated | `ready_for_review` (freeze snapshot) |
| `ready_for_review` | Review notice delivered to configured channel or explicitly approved by owner | `pending_review` (persist review start and deadline) or `approved` |
| `pending_review` | Owner approves exact current snapshot | `approved` (immediately due) |
| `pending_review` | Owner rejects | `rejected` (no submission) |
| `pending_review` / `approved` | Owner holds or edits before irreversible send | `held` / `editing` (cancel scheduled intent; invalidate snapshot on edit) |
| `editing` | Revised materials and fields pass validation | `ready_for_review` (new version, fresh notice and window) |
| `pending_review` | Deadline reached and enabled policy/validation/notification gates pass | `approved` with decision `policy_timeout` |
| `pending_review` | Deadline reached but auto-submit disabled/paused/blocked | `held` or remain manual-review-only, no send |
| `approved` | Atomic claim + final preflight | `submitting` (durable intent) |
| `submitting` | Adapter returns definitive confirmation | `submitted` (confirmed receipt) |
| `submitting` | Definitively not sent, recoverable pre-send failure | `retry_wait` / `held` with bounded retry |
| `submitting` | Possible external send, no definitive receipt | `uncertain` (reconciliation only) |
| `uncertain` | Confirmed external receipt | `submitted` |
| `uncertain` | Definitive non-submission established | `held` / authorized new retry intent |
| Any pre-send state | Job closes, material change, invalid evidence, expired answer, policy revoked, adapter unsupported | `held`, `obsolete` or `cancelled` according to reason |
| `submitted` | Outcome updates | Track interview/rejection/offer etc.; never resubmit automatically |

Enforce legal transitions in one service, not scattered frontend calls. State version/optimistic concurrency and transactional locking protect concurrent user and worker actions. State names alone are insufficient; test each transition and forbidden transition. Rejected jobs cannot silently restart on a routine update; reopen only by explicit owner action or separately authorized genuinely distinct requisition. Historical review snapshots and receipts remain immutable.

#### P6.2 Review timer and policy contract

- [ ] Default `review_window_hours = 24` elapsed hours, configurable within validated policy; compute `auto_submit_at = review_started_at + timedelta(hours=24)` in UTC, display in owner's timezone. Begin only when complete validated current package is reviewable and review notice delivery has been recorded (provider accepted delivery is not proof of reading; explain this). If notice delivery fails, hold automatic submission and retry notification; do not start a silent countdown. Manual approval is always possible on a valid package with appropriate authorization. Reminder default 2 hours before due; retry reminder failures visibly, with conservative hold if required notification policy is not met.
- [ ] Store the snapshot ID and hash, exact résumé and answers, any supplied attachments, form fingerprint, job and evidence revisions, template/model/schema and policy versions, review timing, decision and authorization scope. Material changes invalidate the old approval. An edited package receives a fresh 24-hour window after revalidation and notice. Document and test any exception for cosmetic changes.
- [ ] Auto-submit OFF on fresh install. Owner explicitly enables 24-hour policy once, chooses allowed adapters/domains, job criteria, daily/weekly limits, budget, notification channel and global pause behavior. Record consent/version/time and make revocation easy. No per-job approval required when enabled and gates pass. Manual approval grants authority for that exact application within allowed platform scope; it never bypasses restrictions or validation.
- [ ] Global emergency stop atomically prevents new submission claims. Pause/reject/hold must be honored until the external irreversible send boundary; if a send is already in progress, report that cancellation cannot be guaranteed and reconcile. On resuming after downtime/pause, default to revalidation and fresh review/notice for stale or overdue packages beyond configured grace period rather than a surprise mass send; clearly expose policy for normal 24-hour expiry and any recovery grace. Do not silently shorten the review window for an imminent deadline; notify owner for manual approval if needed.
- [ ] Provide a mobile review queue with exact résumé, answers, any attachments, compatibility, posting URL, deadline and notification status. Support approve now, reject, hold, edit, regenerate, safe batch review and global pause through authenticated, versioned APIs. Display a submission only after confirmation.

#### P6.3 Final preflight and submission attempt

Implement a deterministic policy service returning allow/hold + enumerated reasons. Before any external write, verify:

- Valid owner authorization and current policy/mode; adapter+target allowlisted and permitted for submission; emergency stop off; limits available; deadline elapsed or exact owner approval.
- Latest current immutable snapshot and unchanged reviewed material/form fingerprint; all required fields and uploads validated; no unsupported facts, unresolved questions, unconfirmed declarations or expired approvals; evidence/job/profile/policy still applicable.
- Job still open, current application URL/host/requisition match; no canonical vacancy duplicate/confirmed receipt/active competing intent or unresolved uncertain attempt. No authentication or CAPTCHA challenge. Revalidate against live form and compare before final send; hold if materially changed.
- Reserve per-owner daily/weekly application quota atomically with claim. Persist unique attempt/intent ID, snapshot hash, lease/fencing token, adapter, timestamps and safe redacted context before external action. Check pause/revocation/version again as close to irreversible send as possible. Use provider idempotency key when genuinely supported; otherwise never pretend external exactly-once delivery is guaranteed.

- [ ] Submission worker replays exact validated field plan and artifact bytes from snapshot, verifies fields and uploads, performs a single permitted final submit action, captures supported confirmation/receipt/reference/URL and timestamp with redaction. Do not send an application just to verify an adapter in production. Use controlled test portal first and sanctioned real-world test only with explicit scope/owner authorization.
- [ ] Handle outcome classes: `confirmed`, `definitely_not_sent`, `uncertain`. Timeout, browser crash, connection drop after click or missing confirmation is uncertain, not failed-and-retry or success. On restart, stale `submitting` intent must become uncertain/reconcile; do not send again automatically. Reconcile through permitted status/confirmation evidence or owner manual verification. A positive confirmed receipt is required for submitted counts; no duplicate even if multiple workers or aliases exist. Do not claim exactly-once external delivery without provider guarantees.
- [ ] Extend `settings.py` live-mode guard only after controlled state-machine and submit gates pass; replace unconditional refusal with explicit owner authorization, adapter capability and preflight enforcement at execution. UI, env flag or AI output alone cannot authorize submission. Keep unsupported live adapters disabled and show blockers. Retain demo and dry-run isolation even with real credentials present.

**Gate P6:** controlled clock test at T+23h59m59s yields no submit; at T+24h with enabled policy and valid package yields one confirmed test receipt. Immediate approval submits once; reject/hold/disabled policy/failed notice/unverified claim/closed job/schema drift/global stop prevent writes. Concurrent approve and timeout create at most one intent. Crash before/after click, restart, unknown response and duplicate aliases are tested; uncertain is not blindly retried. Edit restarts window. Test DST/timezone and notification delivery failure. At least one permitted live submission capability must later be authorized and verified before claiming full live end-to-end readiness.

### P7 — Notifications, tracker and unified user experience

- [ ] P7.1 Durable notification outbox with unique event ID, retries/backoff, channel configuration/test and delivery status. Start with one usable channel (SMTP/email or owner-selected webhook/mobile-friendly delivery); support local dashboard activity regardless. Review-ready notification includes role/company, score, exact deadline, secure review link and action summary; avoid attaching sensitive documents to untrusted channels. Reminder, submitted/uncertain/blocked, daily digest and critical service failure events. No public links that bypass auth; no email scraping without separate opt-in.
- [ ] P7.2 Dashboard navigation: onboarding/settings, career bank, sources/employers, jobs, assessments, résumé templates/studio, applications/review queue, answer bank, activity/notifications, system health. Reuse `web/app/career-bank.tsx` components where practical; split oversized components incrementally. Responsive remote review, real API-backed data, loading/error/empty states and owner authentication. No demo placeholder metrics in live mode.
- [ ] P7.3 Job and application tracker records discovered/shortlisted/held/preparing/pending/submitted/uncertain/interview/rejected/offer/withdrawn with distinct application vs employer outcome states. Store exact submitted snapshot, confirmation and timeline. Manual outcome updates, optional authorized email/status integration, interview reference export. Do not infer an outcome from lack of reply. No auto-withdrawal or new employer messages without separate authorization.
- [ ] P7.4 Activity log, health summary, daily report, source coverage, matching backlog, actual API usage and spend estimates, confirmed submission totals, uncertain attempts and reason breakdown. Track false negatives and user corrections; calibrate retrieval/ranking using labeled feedback without silently modifying facts. Support retry/hold/manual handoff and a clear emergency stop.

**Gate P7:** owner can configure the entire workflow, review and act on the phone/browser, see honest progress and delivered notifications, retrieve exact application materials and receipts, resolve holds and control automation without using VS Code or SQL. All routes enforce auth and private artifact access.

### P8 — Always-on deployment, operational resilience and broader platform coverage (C7/C8)

- [ ] P8.1 Complete Compose services: PostgreSQL, migration job, API, web, scheduler/discovery worker, AI/material workers, isolated TeX compiler, isolated Playwright browser worker, submission/reconciliation and notification workers. Consolidate small worker roles if fair scheduling and isolation proven; independent roles must not be blocked by one long browser task. Pin images/toolchain, health checks, restart policies, graceful shutdown, persistent volumes, bounded resources, no Docker socket/privileged containers, no compiler/browser unrestricted host mounts. Add environment validation and `.env.example` without secrets. Keep loopback defaults; document TLS/authenticated VPN/reverse proxy for remote access, not exposing unauthenticated dashboards.
- [ ] P8.2 Separate demo, live dry-run and live-enabled Compose settings. Test compiler and browser dependencies in the exact production image, network restrictions, database schema readiness, API key missing/invalid, notification unavailable, no AI budget and no permitted adapter. Dashboard reports unavailable prerequisites honestly; healthy API alone is not a healthy workflow.
- [ ] P8.3 Reliability: fair worker roles, lease/fencing, retry and dead-letter, idempotent writes, transactional deadlines, source backoff, restart and network loss. Test abrupt container restart, PostgreSQL interruption and recovery, host clock/timezone, queue saturation, quota reset and shutdown during prepare/submit. Ensure job discovery and due submissions continue while dashboard/editor closed. Add queue/health alerts, bounded retention, redacted logs and runbook for stuck/uncertain jobs.
- [ ] P8.4 Backup/restore: document encrypted DB/artifact/session storage backups, restore test and migration rollback via backup, owner key rotation and data export/deletion. Restore must not replay historical external submissions; reconcile uncertain intents and disable live submit until owner verifies recovered state. Private artifacts and session data never distributed.
- [ ] P8.5 Security review: authorization for all reads/writes, CSRF/session cookie protection if applicable, strict origin rules, no secret leakage in browser/Next.js proxy or logs, SSRF/DNS/redirect checks, HTML sanitization, model prompt injection defenses, signed/scoped internal actions, isolated file parsing/TeX/browser workers, encrypted credentials or secure local store, dependency scanning and least privilege. Add negative tests for cross-instance data access, forged state changes, path traversal, malformed PDFs, malicious LaTeX and exfiltration attempts. Respect data minimization and provider disclosure; document privacy and retention policies.
- [ ] P8.6 Expand real adapter coverage after first vertical slice. Add separate read/prepare/submit contracts and fixtures per supported ATS/site, approved mapping cache, generic interpreter and bounded AI fallback. Establish permission and documented capabilities independently. Target Greenhouse/Lever/Ashby first where permitted; then prioritize additional supported sources based on actual user demand. Unsupported Workday/LinkedIn/Indeed or others get permitted discovery/alerts/manual handoff rather than prohibited automation. Keep scope and release limitations explicit. Do not delay core release for literally every site; full desired product means the complete workflow for supported sites and extensible coverage.
- [ ] P8.7 Verify at least 24 elapsed hours of unattended operation on PostgreSQL with external inference disabled, permitted live discovery, the container compiler, a controlled submission fixture and notifications. Include accelerated-clock regression tests. Restart during review and confirm recovery with one exact receipt. Report source counts, queue ages, resource use and failures. Run real submission smoke only against an authorized, sanctioned target. Until that check passes, release as dry-run or controlled-portal tested.

**Gate P8:** the documented deployment runs independently, compiles PDFs, operates the isolated browser worker, recovers from failures and completes the unattended controlled workflow with external inference disabled. Record permitted live reads. Live-enabled production acceptance requires one explicitly authorized real submission with a confirmed receipt.

### P9 — GitHub release and independent adoption (C9)

- [ ] P9.1 Reuse `https://github.com/Minjunkng/career-agent` (verify current origin/visibility/branch). Do not create a duplicate repository. Keep public distribution objective; do not change visibility or publish private content without owner approval. Archive contains no license; verify current state and propose MIT or other compatible license with rationale. Obtain owner decision before adding/changing license. A publicly readable repo without license is not necessarily open source.
- [ ] P9.2 Complete README: concise product scope, capabilities by mode/platform, prerequisites, install from clean clone, Docker quickstart, demo with synthetic data, live dry-run configuration, owner profile setup, AI key/budget, source registry, templates, notification setup, explicit auto-submit opt-in and 24-hour rules, security/limitations, emergency stop, backup/restore and troubleshooting. Include screenshots only of synthetic data. Explain separate API billing and that Codex is not required to run the application.
- [ ] P9.3 Add `.env.example`, sample profile and controlled source/ATS fixtures, contributor and adapter guide, architecture/workflow docs, security policy (`SECURITY.md`), changelog, support/issue templates and release notes. Keep public fixtures independent of maintainer's actual career. Include dependency/license attribution as required. Provide reproducible builds and migration instructions for existing installations.
- [ ] P9.4 CI: install pinned deps, lint, typecheck, unit/integration tests, actual PostgreSQL service/migrations, actual offline TeX compile, Playwright local controlled ATS tests, full worker pipeline with fake clock, security negative tests, Compose clean boot, health and backup/restore checks. CI never submits to real employers, never requires user secrets or spends on live API. Optional opt-in live smoke is separate from CI. Use least-privilege workflow permissions; no secrets printed in failed logs/artifacts. Scan tracked files and history for credentials/PII before release; if secrets found, stop publication and rotate/revoke, obtain owner approval for history remediation.
- [ ] P9.5 Independent clean-install test on supported OS/architecture from cloned repo, with synthetic data and separate instance configuration. Confirm no developer-machine paths, hardcoded credentials, profile values or hidden dependencies. Verify full controlled workflow using only documented instructions. Tag/publish release only when its description matches actual verification status; push scoped commits through established workflow when authorized. Document supported capabilities, unresolved limitations and known issues.

**Gate P9:** another user can clone/install and configure their own private instance, run continuous discovery and complete the supported controlled workflow; docs make live restrictions and opt-in clear. License/public release approved and privacy checks pass before describing as open source. A release blocked on permission can still provide an accurately labeled development/dry-run build.

## 5. Proposed API and configuration contracts

Adapt existing FastAPI routes and Next.js owner proxy; avoid duplicate incompatible routes. All owner endpoints require authentication, input validation, object ownership, consistent errors and no-store for private data. Use pagination/filtering for large job lists. Use optimistic state version/ETag and idempotency for mutating actions.

| Area | Suggested API capabilities |
|---|---|
| Profile/facts/imports | Existing knowledge routes plus import batches, approval/revision, contacts/preferences, export |
| Sources/employers | Existing discovery routes plus employer registry, source suggestions, capability matrix, health, bulk import, safe poll request |
| Jobs/assessments | Existing jobs/assessment routes plus canonical aliases, filters, ranking/gaps, re-evaluate |
| Templates/materials | Template versions, preview/validate, generated package and artifact downloads, edit/regenerate |
| Applications | List/filter, detail/snapshot, form schema/answers, approve/reject/hold/edit/retry/manual handoff, receipt/outcome |
| Policy | Read/update versioned preferences, source scopes, auto-submit opt-in/revoke, budget, emergency pause |
| Notifications | Channel configuration/test, deliveries, event history |
| Operations | Redacted health/readiness, queue/task status, usage, activity, safe retry/reconciliation |

Suggested config shape (illustrative; no real user credentials or preferences):

```yaml
mode: live_dry_run
profile: owner_configured
source_policy:
  default_poll_minutes: 60
  allowed_read_sources: []
  auto_enroll_known_permitted_boards: false
  apply_to_initial_backfill: false
matching:
  minimum_score: 80
  soft_role_matching: true
  unknown_mandatory_eligibility: hold
  ai_provider: local
  external_requests: false
  external_concurrency: 1
  external_monthly_budget_usd: 0
materials:
  default_template: ats_single_column_v1
  default_max_pages: 1
  allow_grounded_rewrite: false
  generate_cover_letters: false
submission:
  auto_submit_enabled: false  # owner explicitly opts in; then default 24h
  review_window_hours: 24
  reminder_hours_before: 2
  allowed_submit_adapters: []
  daily_limit: null  # require explicit user policy for live writes
  global_pause: true
  hold_if_notification_failed: true
  hold_if_material_change: true
  reconcile_uncertain_before_retry: true
```

Keep existing environment variable names where possible (`CAREER_AGENT_MODE`, `CAREER_AGENT_OWNER_TOKEN`, `DATABASE_URL`, `OPENAI_API_KEY`, `CAREER_AGENT_MATCH_MODEL`, `CAREER_AGENT_MATCH_DAILY_LIMIT`, `CAREER_AGENT_AI_MONTHLY_USD`, compiler paths, etc.). Document migration to new shared AI budget/provider config. Use secrets/runtime configuration separate from tracked YAML. UI-managed policy persisted/versioned; never rely on a mutable environment flag alone for real submission authorization. Missing limits or prerequisites disable dependent live feature and explain why.

## 6. Acceptance test matrix — mandatory release evidence

Track all rows in `docs/AUDIT.md` with command/test path, commit, date, mode, outcome and blocker. Automated tests use synthetic data and a controlled ATS. Obtain authorization for live verification. Rows marked optional apply when claiming support for the respective external AI mode. Add regression tests for defects and record blocked tests as blocked.

| ID | Test / evidence | Expected result |
|---|---|---|
| A01 | Fresh clone, locked dependencies, lint/typecheck/build | Reproducible install; no developer-specific paths |
| A02 | PostgreSQL fresh migration and upgrade from 0006/current baseline | Existing data preserved; constraints/locks work |
| A03 | Profile import, review and restart | Verified grouped facts and approved answers persist; drafts not used |
| A04 | Evidence edit/retirement and policy change | Stale assessments/materials/reviews invalidated; historical snapshots retained |
| A05 | Real read-only ATS smoke (Greenhouse/Lever/Ashby as permitted) | Actual normalized listings; report source/time/count, not mocks |
| A06 | Unattended recurring poll and source failure | New/updated jobs detected; partial/error does not close inventory |
| A07 | Employer discovery and generic parser fixtures | Permitted source enrolled; unsafe/unsupported source held |
| A08 | Cross-source aliases and same-title distinct requisitions | One application per canonical vacancy; distinct jobs not merged |
| A09 | Initial backfill, unknown publication and closed job | Stale/closed postings not auto-applied by default |
| A10 | Role synonym / transferable evidence / large experience bank | Relevant jobs and evidence survive retrieval; gaps explicit |
| A11 | Untrusted inputs and invalid evidence IDs | Evidence validation blocks unsafe output in local and enabled AI paths |
| A12 | Optional separately billed API smoke | Authorized provider response and usage with synthetic data |
| A13 | Optional separately billed API quotas and concurrent reservation | Configured caps hold and resume work. Actual and estimated usage stay visible |
| A14 | Automatic current assessment to material task | No manual button required; closed/stale assessments ignored |
| A15 | Actual Docker TeX compilation / PDF extraction and visual samples | Readable valid PDF, appropriate sections and exact claims |
| A16 | Template import/edit, unsafe TeX, timeout, huge PDF | Isolated compiler blocks/limits; no secret/network/host access |
| A17 | Grounded résumé and screening answers | Claims cite verified evidence. Optional letters are skipped by default and missing required letters trigger owner review |
| A18 | Multi-step controlled ATS prepare + upload | Exact fields/files populated; no final submit during preparation |
| A19 | Unknown questions, conditional options, expired answers, CAPTCHA | Hold/manual path; no guessing or bypass |
| A20 | Form drift or material change after review | Old snapshot approval invalid; fresh validation/notice required |
| A21 | Review notice success/failure + deadline start | 24h begins only after valid package and notification gate; failures hold |
| A22 | Fake clock T+23:59:59 and T+24:00:00 | No early submit; enabled policy creates one test receipt when due |
| A23 | Immediate approve vs concurrent timeout | Exactly one internal intent and one controlled test submission |
| A24 | Reject/hold/edit/auto-submit off/emergency stop | No unauthorized send; edited snapshot receives fresh window |
| A25 | Restart during countdown / DST | Deadline persists in UTC; display correct; no timer reset |
| A26 | Concurrent workers, expired lease/fencing | Stale worker cannot commit; no duplicate claim |
| A27 | Crash before/after external click, timeout/no receipt | Uncertain reconciled, never blindly retried or falsely marked submitted |
| A28 | Closed posting, revoked policy, duplicate alias or changed target | Preflight blocks submission |
| A29 | Notification retries/dedup/reminder and mobile review | Reliable delivery status and actual API-backed review actions |
| A30 | API auth, artifact privacy, SSRF, injection, session/CSRF | Unauthorized reads/actions/exfiltration blocked |
| A31 | Always-on Compose, restart DB/API/workers, backlog saturation | Independent polling and deadlines, fair execution, visible recovery |
| A32 | Backup restore | Data and receipts preserved; no historical external replay |
| A33 | At least 24h unattended controlled run and actual permitted reads with external inference disabled | Workflow progresses independently and produces one receipt |
| A34 | Permitted real applicant-side preparation | Redacted evidence of actual supported path; mark blocked if unavailable |
| A35 | Specifically authorized sanctioned live submit | Real confirmed receipt; otherwise live write remains blocked |
| A36 | Clean installation by another user and release privacy/license | Independent instance works; no actual profile/credentials in Git; accurate docs |
| A37 | Real-posting local matching and PDF pipeline with no AI credentials | An unattended posting reaches a grounded assessment and qualifying materials with zero external inference |
| A38 | Optional authorized ChatGPT plan-usage smoke | Verify account consent, compatible model, usage limits and local continuity when allowance is exhausted or revoked |
| A39 | Scheduled career-site bank and JobNotifier Canada, first inventory and later polls | Both run unattended from persisted sources. Import all confirmed Canadian vacancies, including Canada–US and explicitly Canada-eligible remote roles. Generic remote and unknown locations stay out of the Canadian queue. |
| A40 | JobNotifier page limit, employer verification and closure | All feed pages are processed. Bounded enrichment resumes fairly. Unverified leads stay visible with a reason. Partial scans and removal from the aggregator alone cannot establish employer closure. |
| A41 | Scheduled agent skills and provider fallback | Discovery, matching, material and form skills run with typed inputs from both sources. Enabled inference is called within limits. Provider loss leaves jobs traceable and local processing active. |
| A42 | Shared vacancy on employer site and JobNotifier | One canonical application and at most one unresolved submission intent through alias discovery, concurrent workers, restarts, version changes and reopening. A confirmed or manually recorded submission prevents another attempt. Separate requisitions remain separate. |
| A43 | Fully qualified vacancy from each source through application workflow | Each source reaches a complete required-field and attachment manifest, notification and one controlled receipt at the 24-hour boundary. Missing required fields and unknown targets hold. Verify at least one specifically authorized live employer submission and receipt as required by A35. |

### 6.1 Commands and reporting

Use actual repo commands and document new commands as implemented. Baseline examples:

```bash
python -m pip install -r requirements.lock
python -m pip check
python -m ruff check .
python -m pytest -q
python -m alembic upgrade head
npm --prefix web ci
npm --prefix web run typecheck
npm --prefix web run build
docker compose config --quiet
docker compose up --build --wait
```

Run database commands only against an explicitly disposable test database or intended owner instance with backup. Add fixture E2E runner, controlled fake-clock runner, smoke/read command, approved AI smoke, compiler smoke, health/backup/restore commands. Never execute live submission as part of `pytest`, CI, or a generic smoke script. Avoid logging raw env/config/owner data; redact report. Verify latest commit rather than reusing old results.

## 7. Priority sequence for the next Codex sessions

1. **Scheduled intake and identity:** retain the verified career bank, existing discovery adapters and Docker workers. Complete coverage and recurrence for the career-site bank and JobNotifier Canada, including first inventory, employer detail verification and cross-source duplicate prevention.
2. **Shared agent pipeline:** exercise scheduled discovery, fit assessment, verified résumé and answer generation, and form preparation from both sources. Verify enabled AI use and local fallback on the same queued work.
3. **Application engine:** connect a permitted live applicant-facing adapter to the existing controlled form and review workflow. Complete all required fields and verify exact uploads or the approved upload plan. Hold unknowns and preserve manual handoff.
4. **Submission and receipt:** verify one timed controlled submission per distinct vacancy from both sources. Exercise the 24-hour deadline, cancellation, concurrent claims, cross-source aliases and restart recovery. Verify the authorized live path separately.
5. **Product completeness:** finish onboarding and broader permitted source coverage, notifications, tracking, independent deployment and unattended acceptance. Close remaining P0–P9 gates with evidence.
6. **Release:** P9 clean clone, CI, docs, security/license/publication decisions and redacted live capability verification. Continue improving coverage without misrepresenting unsupported platforms.

Do not wait for missing external credentials before implementing controlled functionality. Do not interpret the sequence as permission to skip P0-P9 gates. Keep one canonical backlog and mark each task with evidence. The next task must be concrete, not another roadmap.

## 8. Handoff template (append to docs/PROGRESS.md)

```markdown
## Session YYYY-MM-DD / commit <sha>
- Current branch and baseline:
- Tasks completed (P#.n) and affected files:
- Task status changes and supporting evidence:
- Tests actually executed (command, mode, result):
- Live read / paid AI / live write verification separately:
- Migrations and deployment changes:
- Decisions / deviations and rationale:
- Known regressions, security or operational risks:
- Blockers requiring owner action (specific, minimal):
- Next smallest implementation task:
- Commit(s) and remote status (if authorized):
```

## 9. Final release definition and completion criteria

A fully implemented product must demonstrate, from a clean independent installation:

- User imports, verifies and stores career knowledge once; it survives restarts and drives all matching and document generation.
- The scheduled agent checks the approved career-site bank and the complete current JobNotifier Canada inventory, including eligible initial listings. Both sources use the same matching, freshness, eligibility and application policy. The workflow continues without manually pasting postings or opening a chat.
- Qualifying jobs automatically produce tailored `.tex`, actual `.pdf` and grounded screening answers using local processing. The owner can review and edit the compiled artifacts and exact answers. A required letter without owner-supplied content is a review exception.
- Supported application portals are automatically inspected and completed; artifacts are uploaded where permitted; unsupported or uncertain cases become actionable exceptions.
- For eligible applications with explicitly enabled auto-submit, a persistent 24-hour window allows review, immediate approval, rejection and edits. After 24 hours of no response, the worker submits the exact validated snapshot when all gates pass. One canonical application and a shared attempt ledger protect against duplicates across both sources and after restarts. Global pause and permission boundaries remain enforced.
- Confirmed submissions and outcomes tracked; notifications delivered; job discovery, queues and deadlines continue independent of VS Code with crash/restart recovery and secure private data.
- Real PostgreSQL, compiler, browser and full Compose deployment verified; controlled end-to-end tests and release evidence complete. At least one permitted live submission path independently verified before claiming live end-to-end functionality. Any external blocker disclosed accurately.
- Existing GitHub repo supports other users through reproducible install, separate profiles/settings, synthetic demos, docs, CI, privacy and license/publication decisions. No personal data or credentials committed.

**Never declare the full product complete solely because all modules exist.** The acceptance target is an unattended, durable, evidence-backed workflow with actual integrations and verified boundaries. Every unsupported source, missing credential, failed test, uncertain submission or permission blocker must remain visible until resolved. Maximum lawful and permitted coverage is the goal, not an impossible guarantee of all jobs or all websites.

## 10. Reference documents to verify during implementation

Use current official docs/terms to verify API and automation permissions, schemas, package versions and compiler flags before implementing specific integrations. Existing reference links from the audited repo include:

- Greenhouse Job Board API: https://docs.greenhouse.io/job-board.html
- Lever Postings API: https://github.com/lever/postings-api
- Ashby Public Posting API: https://developers.ashbyhq.com/docs/public-job-posting-api
- OpenAI API: https://platform.openai.com/docs/overview
- Playwright Python: https://playwright.dev/python/docs/intro
- Tectonic: https://tectonic-typesetting.github.io/
- Docker Compose: https://docs.docker.com/compose/
- Alembic: https://alembic.sqlalchemy.org/
- PostgreSQL: https://www.postgresql.org/docs/

These references are starting points, not evidence that a given employer authorizes automated application submission. Record the verified capability, date and limits in `docs/SOURCE_SUPPORT.md` for each adapter.
