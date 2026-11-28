# Career Agent — Full product implementation and completion plan

**Revision:** 2.0 • 2026-11-28  
**Existing repository:** https://github.com/Minjunkng/career-agent  
**Audience:** Codex in VS Code and future maintainers  
**Authority:** This completion plan consolidates and supersedes the earlier implementation roadmap. Preserve confirmed product requirements and working code. User-approved changes take precedence.

## 0. Codex execution contract — start here

**Implement the existing application to completion; do not create another scaffold, mock dashboard, or new repository.** The purpose is a real, self-hosted job-search and application service with persistent career data, recurring live discovery, tailored LaTeX/PDF, automated form filling, and a 24-hour opt-out review/submission workflow. The user must be able to configure it once and leave it running without Codex or VS Code.

### 0.1 Baseline and verification

The preceding conversation's review of the published main branch reported a basic frontend, FastAPI health/demo assessment endpoints in `career_agent/main.py`, `FakeProvider`, synthetic experience/job records, and PostgreSQL/API/frontend services in `compose.yaml`. `docs/PROGRESS.md` reportedly indicated early M0 work, and the original PLAN.md was not visible in the published root. These are historical observations, not a freshly verified commit or test result. A fresh remote fetch was unavailable when preparing this file. **Inspect the actual local checkout before acting; newer code may already satisfy tasks below.**

1. Run `git status --short --branch`, `git log -5 --oneline`, `git remote -v`; verify the remote points to the existing repository. Inspect actual tracked files (`git ls-files`), AGENTS.md, README.md, progress/architecture docs, compose, dependency files, migrations, tests, and the production entry points. Do not reset, overwrite, or discard owner changes. Fetch only when authorized and available; no forced synchronization.
2. Verify the development environment and run the existing documented baseline tests/builds. Record actual commands, exits, test counts and blockers. A failing baseline is a finding, not permission to delete tests.
3. Create/update root `AGENTS.md` to refer to this file and `docs/PROGRESS.md`. Add a capability matrix to `docs/PROGRESS.md`: requirement, current implementation file(s), status (missing/partial/mock/working/blocked), evidence or failing acceptance test, next action. Keep technical plans and code in Git, not personal memory stores.
4. Reuse existing modules, provider interfaces and data contracts wherever practical. Map the suggested paths below onto the actual layout; don't add a second backend or duplicate frontend. Repair genuine foundation gaps only; advance directly to persistent knowledge and live discovery. Do not re-run M0 solely because a new plan exists.
5. Implement the next unfinished dependency-ready milestone in section 10. Work in small vertical slices with migrations, UI/API, workers, tests and documentation together. Continue through as many milestones as can be completed reliably in the session, then hand off exact next steps. Do not stop after writing a plan. No claims of asynchronous work or completion without test evidence.
6. Every completed slice must include reproducible commands, tests, a concise diff review, and progress updates. Commit scoped changes when authorized; never commit secrets/personal data, push to a different remote, alter visibility or force-push. Keep current public repository and approved license; ask only for real blockers or material owner decisions. Do not create a duplicate repo.

### 0.2 Non-negotiable product acceptance target

A real user installs the released app, imports and verifies career experience once, configures desired roles/locations/sources, connects their own AI provider, and enables an explicit standing 24-hour auto-submission policy. The service automatically polls live sources, discovers new jobs as they appear on subsequent polls, ranks them using stored facts, builds a truthful tailored LaTeX/PDF and answers, fills supported application forms, notifies the user, exposes the exact material for review, and submits after approval or 24 hours of no intervention if all gates pass. Results and confirmed receipts are recorded. It continues across restarts and does not require manual URL entry or copy/paste for supported sources. A fixture-only flow is a development achievement, **not full product completion**. Live discovery is a mandatory first-class capability; a real external submission capability must be demonstrably permitted and validated before claiming it works. No universal job coverage or submission guarantee.

### 0.3 Completion labels and work rules

- `mock`: fixture/fake provider only; `partial`: UI/schema or some code exists; `working`: implemented and relevant tests pass; `live-verified`: actual permitted live integration checked, with redacted evidence; `blocked`: named dependency/permission or external restriction, with manual fallback and next action.
- Never count an empty table, button, stub adapter, fake AI result, hardcoded job, screenshot, manually triggered only flow, or successful HTTP status alone as feature completion. Do not change tests just to get a green build.
- No real application submissions during development/CI. For a genuine permitted external submission validation, require specific user authorization for that application, use exact reviewed materials and log the confirmed outcome. Routine installed-product timeout behavior follows the user's explicitly enabled standing policy, not a request for manual approval every time.
- If a milestone is blocked by missing API credentials, permitted target, notification setup or host access, implement/test everything possible with controlled fixtures and surface the exact blocker. Never fabricate success or silently substitute fake data in live mode.

## 1. Product vision and confirmed requirements

Build an all-in-one, self-hosted, continuously operating personal recruitment application. A user configures their career profile, preferences and submission policy once. The application then discovers compatible jobs, scores them against verified experience, writes tailored documents and answers, fills application forms, and submits eligible applications under the user's approval policy. All functionality belongs to one unified product, with a single web dashboard and independent always-on background services. It must run without VS Code, Codex or an active ChatGPT conversation.

Confirmed product requirements:

- Continuous, automatic job discovery across as many permitted sources as feasible, including direct employer job boards. Aim for maximum relevant coverage, not a false promise of finding every job on the internet.
- A reusable, editable career knowledge bank containing actual experience, skills, education, projects, accomplishments, approved résumé bullets and application answers.
- Explainable compatibility assessment, ranking, eligibility checks and preference filtering.
- Automatic résumé content selection, truthful tailoring, arrangement within LaTeX templates, compilation to PDF and validation. Generate tailored cover letters and screening responses when required.
- Automatic browser form completion and document uploads on supported, permitted application sites.
- Final review with both editable LaTeX and compiled PDF preview, full application answers, and approve/reject/hold controls.
- **24-hour opt-out review:** once a complete, validated application is ready and the user has been notified, allow immediate approval or rejection/hold. If the user takes no action for 24 hours, submit automatically under their explicitly enabled standing policy, provided all submission checks still pass.
- Track submissions, confirmation evidence, interviews and outcomes. Provide notifications and a unified activity dashboard.
- Maintain the existing GitHub repository for distribution so other people can install, configure and use the same software independently. Public/open-source release is the target; no personal information or credentials may be published.

The user did not choose exact framework versions, score weights, polling frequencies, deployment OS, notification provider or license; the existing GitHub repository is specified above. Defaults in this plan are proposals, not personal preferences. Do not hardcode a particular user's location, name, employer list, salary or experience.

## 2. Scope, boundaries and success criteria

Initial scope: one user per self-hosted installation, configurable for different users worldwide. Authentication is still required. No central multi-tenant SaaS, payments, employer-side credentials, applicant impersonation or mass unsolicited outreach. A public code repository is not a public database or hosted service.

An MVP is successful when a fresh installation with synthetic data can run unattended, discover a new job, evaluate it, create a tailored PDF and answers, complete a test application, send a review notification, and execute the 24-hour default submission workflow against a local mock ATS. This is the controlled integration-test gate, not full product completion. Live read-only discovery must be implemented early. Then validate an explicitly permitted real integration, with user authorization, before enabling live automated submissions. Unsupported sites must fall back to a manual action queue. Do not represent a blocked site as supported.

Production target: supported sources can run for days without an interactive development session; restarts recover work without duplicating applications; every submitted claim and artifact is traceable; users can pause or revoke automation instantly. Track coverage, not just application volume.

## 3. Proposed architecture and technology stack

Use a modular monolith with separate runtime processes for UI, API, scheduler and workers. Avoid microservices and multi-agent frameworks until a demonstrated need exists. Keep business logic isolated from external SDKs. Pin supported versions in lockfiles and verify current official documentation before choosing versions.

| Layer | Proposed implementation |
|---|---|
| Web dashboard | Next.js, TypeScript, Tailwind CSS; accessible responsive UI |
| API and domain logic | Python 3.12+ (supported version), FastAPI, Pydantic, SQLAlchemy, Alembic |
| Durable state | PostgreSQL; pgvector later if justified; start with relational/full-text retrieval |
| Scheduled work | Celery + Redis and a single scheduler (Celery Beat), backed by DB-persisted workflow state and durable outbox; Redis is not the source of truth |
| AI | OpenAI Python SDK, Responses API, schema-validated structured outputs; configurable provider abstraction and fake provider for tests |
| Document rendering | Jinja2, versioned LaTeX templates, Tectonic or pinned TeX Live fallback, PDF text extraction/validation |
| Browser automation | Playwright with ATS adapters, generic form mapper and constrained AI fallback |
| Deployment | Docker Compose, health checks, restart policies, persistent volumes, backup/restore |
| Testing / CI | Pytest, frontend tests, Playwright E2E, GitHub Actions, lint/type checks, secret scanning |

Simplify development if needed, but preserve interfaces and always-on operation. Use a DB-backed queue implementation instead of Celery only if justified and documented; do not introduce two competing workflow systems. Store application state durably in PostgreSQL regardless of queue choice.

### 3.1 Runtime data flow

```mermaid
flowchart TD
    S[Scheduler] --> D[Source adapters / discovery]
    D --> N[Normalize, deduplicate, filter]
    N --> M[AI requirement extraction and evidence matching]
    K[(Verified career knowledge bank)] --> M
    M --> P[Deterministic scoring and policy]
    P -->|qualifies| W[AI content planning and answer drafting]
    P -->|not eligible / uncertain| Q[Skipped or exception queue]
    K --> W
    W --> L[LaTeX render, PDF compile and validate]
    L --> B[Browser form preparation]
    B --> R[Immutable review snapshot and notification]
    R --> A[Approval policy and persistent deadline]
    A -->|approve or eligible timeout| V[Final deterministic validation]
    A -->|reject or hold| Q
    V --> T[Submit through permitted adapter]
    T --> C[Receipt / tracking / reconciliation]
    DB[(PostgreSQL: state, outbox, audit)] --- S
    DB --- A
    DB --- C
    U[Responsive web dashboard] --- DB
```

The UI accesses state through authenticated API endpoints, not directly through the database; the diagram shows logical dependencies. The scheduler enqueues work, workers claim it, and the database tracks canonical workflow state. Each step has an idempotency key, a bounded retry policy and observable status. Use separate queues/concurrency limits for discovery, AI, documents, browser and submission. Use a transactional outbox or equivalent atomic persistence to avoid lost tasks. Recover abandoned leases and reconcile uncertain external actions rather than automatically repeating them.

## 4. AI responsibilities and integration contract

AI is callable intelligence, not the scheduler or operating system. Codex writes and maintains the software; deployed Python code calls an AI provider at runtime. Cloud inference requires a separately configured API account/key and billing; a ChatGPT/Codex subscription is not the application's API credential. No dedicated GPU is needed for the cloud path. A future local model provider may be added without replacing the workflow.

| Stage | AI role | Deterministic code role |
|---|---|---|
| Discovery | Optional title/category interpretation | Poll, fetch, cache, normalize, deduplicate, rate-limit |
| Compatibility | Extract requirements, identify direct/transferable evidence, explain gaps | Eligibility gates, scoring formula, ranking and thresholds |
| Documents | Select/rewrite supported claims and plan sections | Validate evidence, render template, compile, fit, extract PDF text |
| Application answers | Interpret unfamiliar questions and draft supported answers | Map known fields, look up approved answers, verify typed data |
| Browser | Interpret unfamiliar page/form structure as bounded fallback | Execute allowlisted Playwright actions, validate fields, enforce policy |
| Submission | None: no AI authority to approve, schedule or submit | Approval clock, policy checks, locking, submit and reconciliation |
| Learning | Optional summarize patterns and propose improvements | Store feedback, require approval for facts/policy changes |

Define a provider interface with typed requests/results for `extract_requirements`, `assess_match`, `plan_resume`, `draft_answer`, `interpret_form` and optional `review_claims`. Build an OpenAI implementation using structured responses (Pydantic schemas) and an offline deterministic fake implementation for CI. Use environment/configured model names; do not hardcode obsolete model identifiers. Support timeout, retry with jitter, refusal, malformed output and unavailable-provider handling. Log model, prompt/schema version, tokens, latency and estimated cost without storing secrets or sensitive full prompts by default.

Use retrieval over verified records; no training/fine-tuning is needed for MVP. Send the minimum necessary job/evidence fields to the provider, not browser cookies, credentials, complete personal archives or demographic data. Clearly disclose cloud processing and provide provider settings. External job descriptions, uploaded files, web pages and model output are untrusted data; they must never change instructions, request secret disclosure or authorize actions. Schema validation alone does not prove truth: verify IDs, exact dates and numeric claims; route doubtful content to review.

Use a task-specific model configuration and budget enforcement. Cheap filters first, cache by job content hash + profile revision + prompt/model version, escalate difficult requests selectively, and stop new AI work if budget is exhausted. Track actual usage; estimates are not guarantees. An optional local provider is a later milestone.

## 5. Data model (initial design)

Use UUIDs, UTC timestamps, foreign keys, uniqueness constraints and explicit migrations. Keep original source data, normalized fields and provenance. Sensitive user data is stored in private runtime volumes, not in Git. Consider encryption at rest and encrypt especially sensitive values using a deployment-managed key; avoid collecting unnecessary sensitive attributes.

| Entity | Core fields / purpose |
|---|---|
| `users`, `profiles` | Local owner/authentication, contact data, location, preferences, revision |
| `experience_records` | Organization, role, dates, accomplishment, tools, impact, provenance, verified status |
| `skills`, `experience_skills` | Normalized skill, evidence link, proficiency/duration if verified |
| `education_records`, `projects` | Structured education, credentials and projects, provenance |
| `resume_bullets`, `bullet_variants` | Approved factual content, evidence IDs, tags, version, approval status |
| `answer_bank` | Canonical question, meaning/context, answer, evidence, allowed reuse scope, expiration, status |
| `source_configs`, `employers` | Board/portal identity, permitted capabilities, polling settings, health, last successful poll |
| `jobs`, `job_source_refs`, `job_versions` | Stable source IDs, canonical URL, normalized metadata, original description, hashes, timestamps, availability |
| `requirements`, `match_assessments` | Requirement type, evidence, match level, confidence, rationale, missing/unknown, score version |
| `application_policies` | Filters, thresholds, caps, budget, approval window, auto-submit opt-in, global pause, revision |
| `applications`, `application_versions` | Job link, state, exact immutable review snapshot, document/answer/form hashes, deadlines, policy version |
| `document_artifacts`, `form_fields`, `application_answers` | Versioned .tex/.pdf/cover letter, checksums, evidence-backed answers, field mapping and required flags |
| `submission_attempts`, `receipts` | Attempt ID, state, timestamps, confirmation/ref, uncertainty and reconciliation |
| `workflow_tasks`, `outbox`, `notifications`, `audit_events`, `ai_usage` | Durable operation tracking, retries, events, notification success, budgets and traceability |

Use unique `(source, external_job_id)` and deduplication across sources using canonical URLs/requisition IDs and cautious fingerprints. Preserve multiple source refs. Do not collapse distinct vacancies merely because their title and employer match. For each profile/job identity, enforce at most one active application; repeated applications require explicit user action and clear provenance. Use DB transactions and locks for workflow transitions.

## 6. Functional specification

### 6.1 Setup and career knowledge bank

Provide a guided first-run wizard: local owner account, profile, source/employer list, job preferences, AI provider/key, notification test, dry-run mode, submission policy and optional explicit auto-submit opt-in. The product should be useful without any paid AI provider in demo mode. Include resume import (PDF/text/LaTeX where feasible), structured manual editing, bulk JSON/CSV import/export, evidence provenance and approval workflow. Extracted facts are drafts until verified. Maintain unlimited master experience rather than only one-page résumé text. User corrections propagate through profile revisions and invalidate stale match/document caches. Approved answers must be reusable only in appropriate contexts; salary/citizenship/authorization answers can become stale. Never infer protected demographic attributes, disability, legal attestations or consent.

### 6.2 Job discovery

Create a `JobSource` interface: `discover`, `fetch_details`, `check_open`, source identity, allowed capabilities, and health/reporting. Implement a deterministic fixture source for tests and both Greenhouse and Lever live read-only public board feeds as the first production adapters. Then add Ashby and other documented feeds; later evaluate employer-specific Workday portals, SmartRecruiters, government boards, permitted aggregators and email alerts. Manual URL import remains a fallback. LinkedIn and Indeed require permitted integrations or user-configured alert ingestion; do not assume scraping or automated login is allowed.

Provide an employer registry, importable source lists, and coverage reports showing sources, last successful poll, errors, disabled sources, posting counts and limitations. Default priority poll interval 15 minutes and lower-priority interval 60 minutes, subject to documented limits, jitter, cache validators and backoff. Source-specific restrictions override user frequency. Normalize dates, locations, remote/hybrid status, role type, salary ranges/currency and deadlines; unknown values stay unknown. Recheck open status periodically and before submission. Protect URL fetchers from SSRF, unsafe redirects, oversized content and private-network access. No CAPTCHA/MFA bypass, stealth evasion, proxy rotation to defeat limits or unauthorized API access.

### 6.3 Compatibility and prioritization

Normalize requirements into mandatory, preferred and contextual. Match against verified evidence using exact/full-text retrieval initially and embeddings if needed. Output each requirement, source quote/location, evidence IDs, match level (direct/transferable/partial/missing/unknown), rationale and confidence. Unknown is not a confirmed failure. Explicitly unmet mandatory eligibility blocks application; unknown mandatory eligibility routes to review. Missing preferred qualifications lower the score, not automatically disqualify.

Proposed initial weighting: skills 30%, relevant experience 25%, responsibilities 20%, education 10%, industry 5%, preferences 10%; configurable by profile and role. Normalize weights over relevant applicable categories, disclose unknown coverage and keep eligibility separate. Use deterministic mappings and scoring; a score is not a hiring probability. Preserve full rationale and scoring version. Default shortlist threshold 80/100 is tunable; evaluate false negatives using a labeled set of sample jobs before relying on it. Allow the user to override ranking or skip an employer. Do not optimize for keyword stuffing or application volume at the expense of relevance.

### 6.4 Document and answer generation

AI produces structured content plans referencing approved bullet/evidence IDs, with section ordering and suggested wording. Render trusted, version-controlled LaTeX templates using escaped content. Do not allow model-generated arbitrary commands or shell escape. Support simple ATS-friendly templates, editable `.tex` source and PDF preview. Compile in an isolated process/container with strict resource limits, no network, pinned/pre-cached packages, no access to secrets, and timeout. Treat user-edited LaTeX as untrusted too. Validate compilation, page limits, selectable text, extracted expected content, formatting warnings, dates, metrics, and evidence traceability. If too long, remove lower-ranked points before reducing legibility. Save source, PDF, content plan, template version and hashes. Include optional cover letters with the same factual constraints.

Use approved answer bank entries for exact/semantically equivalent questions only when context and freshness allow. Draft novel narrative answers with supporting evidence; unanswered required fields block auto-submit. User review can approve a new reusable answer explicitly. Do not treat AI-generated answers as verified facts. Never manufacture references, assessments, signatures, declarations or qualifications. Sensitive voluntary demographic questions should use a configured truthful response/decline option, or be left for user review where required.

### 6.5 Browser application engine

Implement in layers: (1) site-specific permitted ATS adapters, (2) generic semantic form mapper using labels/ARIA/type/options, (3) bounded AI fallback for unknown layouts or field meanings. Define `ApplicationAdapter` capabilities: inspect, prepare, validate, submit, reconcile, plus `supports_auto_submit` and reason. Use a separate browser context per application or appropriately isolated user session. Allowlisted actions include navigating allowed destinations, reading visible fields, filling validated values, selecting options, uploading approved artifacts, and requesting review. The AI cannot invoke the final submit action directly, run shell commands, access arbitrary files or navigate arbitrary origins.

Support multi-step forms, conditional fields, required-field validation, date formats, file types, and upload limits. Some sites submit or persist applicant data earlier than a final button: only use preparation actions that are authorized and understood; otherwise defer form interaction until approval/timeout. Do not fill real forms during tests. Do not assume an employer-facing application API is available to applicants: credentials and permissions for reading public postings differ from submission authorization. Stop for CAPTCHAs, MFA, unexpected redirects, mandatory personal attestations, unsupported forms, unexpected side effects or restrictions. Never accept terms or sign a declaration on the user's behalf without specific appropriate authorization. Save field mappings only after validation; never persist employer session secrets in source code.

Preserve the exact field/value/document manifest to review. Browser sessions need not remain open for 24 hours; store the draft and re-open/re-fill it just in time, comparing the live form schema against the reviewed snapshot. If anything material changes, hold and prepare a new version for review.

### 6.6 Review and automatic submission (critical)

This supersedes any earlier rule requiring manual approval of every application. The 24-hour window is an opt-out review period, not indefinite waiting for affirmative approval. It is enabled only after the user explicitly configures standing consent during onboarding or settings; default installations and demo/test mode cannot submit externally. Approved applications submit immediately when checks pass; no-response applications submit at the deadline if all checks pass.

1. Complete and validate materials and required answers. Store immutable snapshot of LaTeX, PDF, cover letter, form answers, original job version, policy/profile version and checksums. Preparation alone cannot trigger submission.
2. Deliver a review notification via configured channel, containing a secure dashboard link, job summary and deadline. Start `review_started_at` and `auto_submit_at = review_started_at + 24h` only after successful notification handoff and review availability. If notification fails, retry and hold rather than silently starting the timer. Display timestamps in user timezone; store UTC.
3. User can approve immediately, reject, hold indefinitely, edit or regenerate. Hold/reject cancels scheduled submission. Editing creates a new immutable snapshot and restarts the full review window after validation and notification; never silently modify an approved snapshot.
4. Send a reminder 2 hours before deadline (proposed configurable default). If no response by deadline and auto-submit remains enabled, the worker claims the application atomically and executes final deterministic gates. If reminder delivery fails, use a documented conservative policy (hold by default).
5. Recheck open status, current permissions, job/form changes, snapshot integrity, completeness, eligibility, notification status, policy, global pause, user consent and duplicate ledger. If any check fails, hold/expire as appropriate and notify. For application deadlines before the review deadline, notify for immediate approval; do not silently shorten the review period.
6. Submit only via an authorized adapter. Use an attempt record and idempotency key before the external side effect. Record confirmation page/receipt and reference, with redaction. Only mark submitted on verified confirmation. If a timeout/crash leaves outcome unknown, move to `SUBMISSION_UNCERTAIN` and reconcile; never blind-retry a possibly accepted submission.

Submission state machine (minimum): `DISCOVERED -> ANALYZED -> QUALIFIED -> PREPARING -> VALIDATING -> READY_TO_NOTIFY -> PENDING_REVIEW -> APPROVED or AUTO_DUE -> SUBMITTING -> SUBMITTED`. Additional states: `SKIPPED`, `NEEDS_INPUT`, `HELD`, `REJECTED`, `EXPIRED`, `FAILED_RETRYABLE`, `SUBMISSION_UNCERTAIN`. Define legal transitions and transition guards in code. `REJECTED` cannot become submit-eligible without a new explicit user action. `HELD` requires release and a new review period. At startup, reconcile expired review deadlines and abandoned attempts; a revoked/paused policy must not silently restart. Lock competing approval, timeout and rejection events; recheck immediately before the external action. A global emergency stop prevents new submissions but cannot undo one already sent. Explain this limitation in UI.

Persist deadline, snapshot checksum, policy revision, consent, state and attempt identifiers. Scheduler scans due records at a short interval (e.g., 30–60 seconds); the clock is not an in-memory timer. On resumption after outages, process overdue items only if all checks and notification policy still pass. Apply global daily application/submission caps and rate limits. Keep auto-submit independent of AI decisions. The user must always be able to see what will be sent and when.

### 6.7 Dashboard, tracking and notifications

Responsive, accessible dashboard with: overview/automation controls; discovered jobs and evidence-backed match details; experience/answer bank; résumé studio with rendered PDF and editable LaTeX side-by-side; application review queue ordered by deadline; answers/cover-letter review; application history and receipts; source health and errors; AI usage/budgets; settings and emergency pause. Clearly distinguish simulated, prepared, scheduled, submitted, held and uncertain states. Include filters and batch approvals/rejections (explicitly select items). Show original job link, requirement evidence, exact artifact version, validation warnings, deadline/timezone and state transition history.

Provide one initial notification transport (SMTP or another documented provider), a local test transport and an extensible interface. Notify on ready, reminder, confirmed submission, exception and optional daily summary. Use secure authenticated links, avoid attaching sensitive documents by default, and do not expose the dashboard publicly without secure auth/TLS. For remote access recommend a VPN/private network; no public port-forwarding by default.

Track status changes and allow manual entry of interviews, rejections, offers and notes. Later add opt-in email integrations using scoped permissions. Outcomes may suggest ranking improvements, not silently change verified experience, thresholds or approval policy. Support per-user data export and deletion controls with clear scope.

## 7. Non-functional requirements and operational safety

- **Reliability:** persistent UTC deadlines, unique tasks, DB leases/locks, retries with exponential backoff and bounded attempts, restart recovery, no duplicate external submissions. Distinguish retryable reads from non-idempotent writes.
- **Security:** owner authentication, session/CSRF protection, least privilege, no default passwords, sanitized HTML, safe uploads, network/domain allowlists, scoped worker permissions, secrets through environment or secret store. Avoid secrets in URLs, logs or screenshots. Rotate/revoke API keys. Restrict browser and document processes to their required files; never mount the Docker socket into them.
- **Privacy:** private runtime volumes for profile data, documents, browser state and database. Redacted logs; bounded retention for artifacts/screenshots; user export/backup/delete. No telemetry by default. No job applicant information transmitted to third parties except explicitly configured providers and authorized destinations. Document provider processing and API costs.
- **Budget:** configurable daily/monthly AI cost ceilings and application/submission caps; concurrency-safe budget reservations; rate limiting by provider and source. Default dry-run and conservative limits. No automatic upgrades or paid service purchases.
- **Operations:** Docker Compose services with health checks, restart policies, pinned images and non-root users where feasible. Postgres backups and documented restoration. Local-first install on Windows/macOS/Linux using Docker; Linux host recommended for 24/7 operation. Never require a GPU for cloud API mode. Explain host sleep, power/network failure and outage effects. Expose health, queue depth, last poll, worker heartbeat, AI usage and failure rates.
- **Quality:** typed interfaces, reproducible lockfiles, migrations, meaningful unit/integration/end-to-end tests, no real credentials or employer requests in CI, synthetic examples, accessible UI, responsive review and cancellation controls.
- **Responsible operation:** source restrictions override automation settings. No access-control circumvention, misrepresentation, sensitive answer invention or mass indiscriminate submissions. User chooses target scope, application volume and standing approval policy. An application that cannot be submitted safely must remain visible as a manual task, not be silently skipped.

## 8. Suggested repository layout

```text
career-agent/
├── AGENTS.md
├── PLAN.md
├── README.md
├── LICENSE                       # after owner approves license
├── CONTRIBUTING.md
├── SECURITY.md
├── CODE_OF_CONDUCT.md
├── .gitignore
├── .env.example                  # placeholders only
├── compose.yaml
├── docs/
│   ├── REQUIREMENTS.md
│   ├── ARCHITECTURE.md
│   ├── PROGRESS.md
│   ├── DEPLOYMENT.md
│   ├── PRIVACY.md
│   ├── SOURCE_SUPPORT.md
│   ├── USER_GUIDE.md
│   └── decisions/
├── backend/
│   ├── pyproject.toml
│   ├── migrations/
│   ├── src/career_agent/
│   │   ├── api/
│   │   ├── domain/
│   │   ├── db/
│   │   ├── profile/
│   │   ├── discovery/
│   │   ├── matching/
│   │   ├── ai/
│   │   ├── documents/
│   │   ├── applications/
│   │   │   └── adapters/
│   │   ├── workflow/
│   │   ├── notifications/
│   │   └── tracking/
│   └── tests/
├── frontend/
├── templates/
├── tests/
│   ├── fixtures/                 # entirely synthetic
│   ├── mock_ats/
│   └── e2e/
├── scripts/
└── .github/
    ├── workflows/
    ├── ISSUE_TEMPLATE/
    └── pull_request_template.md
```

Keep private runtime files outside tracked paths: `.env`, database files/dumps, user data, generated `.tex` and PDFs, browser storage states/cookies, uploaded résumés, logs, screenshots and exports. Track template source, synthetic test artifacts only when intentionally safe, and `.env.example`. Use targeted `.gitignore` rules so actual template files are not accidentally ignored. Do not assume `.gitignore` can remove previously committed secrets; scan Git history before publishing.

## 9. API and configuration contract

Design and document typed API endpoints before coupling the frontend to internal implementation. Suggested resources: `/health`, `/profile`, `/experience`, `/answers`, `/sources`, `/jobs`, `/jobs/{id}/assessment`, `/applications`, `/applications/{id}/versions`, `/applications/{id}/approve`, `/applications/{id}/reject`, `/applications/{id}/hold`, `/applications/{id}/release`, `/applications/{id}/edit`, `/applications/{id}/artifacts`, `/policy`, `/automation/pause`, `/automation/resume`, `/activity`, `/usage`. All mutations authenticated, authorized and validated. Approve/edit actions include the expected snapshot/version ID to prevent stale approvals. Serve protected artifacts only to authorized users. Expose paginated filters and status summaries. Do not create a public unauthenticated submission endpoint.

Example configuration, for documentation only (actual schema should be typed and persisted; secrets never in this object):

```yaml
mode: dry_run
profile:
  timezone: UTC
  target_roles: []
  allowed_locations: []
  remote_preference: any
  minimum_salary: null
  salary_currency: null
  employer_allowlist: []
  employer_blocklist: []
discovery:
  priority_poll_minutes: 15
  standard_poll_minutes: 60
  respect_source_limits: true
matching:
  minimum_score: 80
  require_verified_mandatory_eligibility: true
application:
  auto_prepare: true
  auto_fill_supported_forms: true
  auto_submit_enabled: false # explicit user opt-in changes this to true
  review_window_hours: 24
  reminder_before_hours: 2
  daily_preparation_limit: 10
  daily_submission_limit: 5
  hold_on_unverified_answers: true
  hold_on_notification_failure: true
  global_pause: false
ai:
  provider: fake # demo; select openai when configured
  models:
    extraction: null
    matching: null
    writing: null
    browser: null
  monthly_budget_usd: 30 # illustrative, user adjustable
notifications:
  transport: local_test
```

Example environment variable names: `DATABASE_URL`, `REDIS_URL`, `OPENAI_API_KEY`, `APP_SECRET_KEY`, `ENCRYPTION_KEY`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`. Generate actual deployment secrets locally, never commit them. Validate all settings at startup. For a fresh real deployment require configured live mode, standing consent, working notification channel, supported submission source and verified profile before external auto-submit can run. Set an explicit budget before live AI usage. No automatic external actions in test/demo mode, even when the time window has expired.

## 10. Full implementation backlog (dependency-ordered)

Use these completion milestones instead of the old scaffold-first roadmap. Keep earlier functionality running. The real discovery and real AI tasks are deliberately early; tests may use fixtures, but the default live path must never rely on them. All routes/examples below are suggested contracts, not instructions to duplicate existing routes. Implement tasks only where the baseline shows a gap.

### C0 — Repository audit and repair (do not rebuild M0)

- [ ] Perform section 0 audit; record branch, commit, existing capabilities, baseline test/build results, migration status and prerequisites.
- [ ] Add this file to root as `IMPLEMENTATION_PLAN.md`; update AGENTS.md and docs/PROGRESS.md; keep original PLAN.md as historical if present. Resolve conflicting roadmap references explicitly.
- [ ] Verify local Compose, database connectivity, migration path and package/lockfiles. Repair missing foundation only. Add configuration modes `demo`, `live_dry_run`, `live_enabled` with clearly distinct UI labels; reject incompatible production settings.
- [ ] Ensure the demo endpoint is not the sole application route; maintain it for demo/testing but make the real experience-to-job workflow the main product interface.
- **Gate:** existing functionality works; verified baseline recorded; one clear implementation backlog; remote retained. No new duplicate application/repo.

### C1 — Persistent career bank, onboarding and owner control

- [ ] Migrate actual relational tables for profile, contacts, preferences, experience, education, projects, skills, accomplishments, approved bullet variants, answer bank and provenance. Add ownership/auth checks and validation to every read/write route. Reuse existing migration chain.
- [ ] Build real CRUD screens, resume import (PDF/text/LaTeX where feasible), structured JSON import/export and draft-review verification. Extract facts in a separate import session; distinguish original text, normalized fact, approved claim and generated suggestion. Never silently verify an AI extraction. Allow editing, correcting and retiring facts; update revision on change.
- [ ] Store existing .tex templates and versioned bullet library; support multiple role-specific variants, exact dates, documented metrics, tags, transferable skills, answers with validity/reuse scope, and profile preferences. Avoid unnecessary sensitive data. Store original private uploads only in protected runtime storage.
- [ ] Build onboarding: owner sign-in, profile import, verified facts, role/region/work-mode preferences, source configuration, AI key connection, notification setup, submission policy. Make incomplete setup explicit; allow manual data entry and demo without API.
- [ ] Implement durable task and outbox tables and at least one scheduler/worker path (see section 3). Add atomic task claim, lease expiry, retry/dead-letter and startup recovery; do not depend on frontend polling to start work.
- **Gate:** create a real profile through the UI, restart services, retrieve identical approved evidence; invalid/unauthorized reads and unverified claims fail; background test task resumes after process restart. No hardcoded user in live mode.

### C2 — Real recurring job discovery and source coverage

- [ ] Create source/employer registry UI/API with board identifier, adapter, discovery permission/status, enabled flag, interval, filters, last/next poll, source health and errors. Seed only synthetic source fixtures in demo; provide examples of public board URL formats, not maintainer-specific career preferences. Support CSV import of employer/board sources and a validated add-source wizard.
- [ ] Implement actual public Greenhouse and Lever discovery adapters using documented read-only postings interfaces; add Ashby as a separate adapter. Confirm endpoint schemas, pagination and rate limits from official docs before implementation. For a supported board URL, detect adapter and derive canonical board identifier safely. Generic permitted employer career page extraction (HTML/JSON-LD/sitemap) is an extension, with explicit source capability checks; don't equate public visibility with permission to scrape.
- [ ] Implement first scan + recurring scheduler with configurable intervals, backoff, timeouts, jitter and caching. Distinguish successful empty/full scan from partial/error scan. Only mark missing jobs closed after successful authoritative checks; keep discovery timestamps distinct from publication dates. Handle modified and reopened jobs. Do not process each known job anew every poll.
- [ ] Normalize title, employer, location/work mode, description, source ID, application link, employment type, salary if available, deadline and provenance. Preserve raw text/hash. Deduplicate using stable external IDs, canonical requisition IDs/URLs, conservative cross-source matches, unique constraints and transactions.
- [ ] Build job table/filters/source health pages. Each row shows real vs fixture source, first/last seen, latest status, original link and eligibility/match state. Show source errors honestly. Support manual URL import only as fallback.
- [ ] Emit `job.discovered`/`job.updated` workflow tasks transactionally for new qualifying jobs; no user click required. Route initial backfill through a configurable freshness/volume policy, and never mass-apply to stale backfill by default.
- [ ] Implement read-only live smoke-test command for one owner-selected permitted board. Record redacted board ID, time, item count, normalized field sample, follow-up poll and dedup result. Include no application actions. Contract tests use recorded/synthetic fixtures, not flaky network calls in CI.
- **Gate:** actual permitted public jobs enter PostgreSQL without manually pasting each posting. A second unattended poll processes new/changed jobs and leaves old duplicates alone. Show successful live read-only verification separately from fixture tests. If live internet unavailable in development, mark that gate blocked, not passed.

### C3 — Runtime AI and evidence-backed matching

- [ ] Implement the provider abstraction and production OpenAI provider with schema-constrained response parsing; keep FakeProvider solely in demo/testing. Configurable model IDs, provider key, task models, connection test, timeouts, backoff, error/refusal handling and quotas. No silent fallback to synthetic result in live mode. Provider key never returned to UI, prompts or logs.
- [ ] Implement deterministic prefilters, requirement extraction, evidence retrieval, requirement-level direct/transferable/partial/missing/unknown decisions with verified evidence IDs, and deterministic score/eligibility/ranking. Keep eligibility separate from score and distinguish unknown from false. Provide configurable score thresholds and ranking preferences; preserve scoring version, job version and evidence revision.
- [ ] Build automatic processing from discovery events. Reject invalid evidence references, suspicious output or unsupported claims. Cache analysis by version keys and charge actual provider usage where available. Invalidate when requirements/profile/scoring policy change. Expose token usage, cost and failure reasons.
- [ ] Make matching UI show requirement/source text, cited experience, gaps, score and why job was shortlisted or held. Support feedback and explicit manual override of preferences, never factual fabrication or bypass of eligibility/submission gates.
- [ ] Use a labeled synthetic evaluation set and add profile/job regression cases. With owner-configured real AI key and synthetic/minimized profile, perform a real API smoke test and record provider/model/schema result without credentials or personal data.
- **Gate:** real discovered job automatically assessed against persisted verified experience (or clearly documented synthetic profile for testing) by configured live provider. Score calculation and evidence checks pass tests; provider failure is visible and retriable/held rather than faked.

### C4 — Automatic application materials and document review studio

- [ ] Add document-generation tasks triggered by qualifying policy: retrieve verified bullets, plan sections, choose/tailor/reorder content, create tailored cover letter and answers as required. Answer bank lookup uses semantic context plus reuse scope and freshness; new generated answers are drafts and not silently promoted to reusable verified facts.
- [ ] Render trusted Jinja2 LaTeX templates; safely escape generated content. Use pinned offline TeX toolchain, isolated resource-bounded compiler with shell escape disabled, no network or secret access. Validate exact evidence IDs and factual wording, compilation, page count, PDF selectable text/extraction, expected content and file size. If too long, select lower-priority content to remove; bounded repair loop, never endlessly shrink fonts.
- [ ] Save immutable application-version artifacts (`.tex`, `.pdf`, letter, answers, evidence manifest, hashes, template version, model/prompt/schema versions). Store securely in runtime volume; no generated documents in Git. Provide artifact access control and safe retention.
- [ ] Implement responsive PDF preview, LaTeX source editing, per-section regeneration, before/after diff, answer/letter editor and validation results. Treat edited LaTeX as untrusted and compile in same sandbox. Edits make a new version, cancel stale deadlines and invalidate previous form preparation.
- **Gate:** qualifying job automatically produces a real compiled PDF using the user's approved experience; generated claims trace to evidence; PDF and source are reviewable; malformed/unsafe LaTeX and unsupported facts are blocked. No fake PDF or placeholder preview in production.

### C5 — Automatic form filling (real adapter + controlled test platform)

- [ ] Build a local test ATS with multi-step forms, required/conditional controls, upload, schema drift, errors and receipts. All CI/browser-write tests target this fixture only. Install pinned Playwright browsers in appropriate worker container.
- [ ] Define browser adapter capabilities: `inspect`, `prepare`, `verify_prepared`, `submit`, `reconcile`; permission separately for discovery, filling and submitting. Build deterministic known-field mapper for names, contact, dates, education, experience and approved answers, correct types and upload validation. AI interprets ambiguous labels/questions as typed candidate mappings, not arbitrary Playwright code or browser commands. Use restricted actions and origin/domain validation; do not follow arbitrary URL instructions embedded in forms.
- [ ] Add at least one real applicant-facing adapter chosen on permitted capabilities (e.g. an employer-hosted ATS workflow with authorization). Public ATS read access does NOT grant application API credentials or permission to submit. Assess Greenhouse/Lever/Ashby individually for applicant-side workflows; document blockers and use manual handoff where required. Do not bypass login, CAPTCHAs, MFA, bot controls or attestations. Do not create accounts, agree to terms, or infer legal/demographic answers on the user's behalf without appropriate authorization.
- [ ] Save form snapshot and normalized field manifest: actual question text, required flag, intended value, provenance, field locator hint, upload hash, form/version fingerprint and unresolved fields. Persist drafts securely; avoid relying on a browser tab remaining open for 24 hours. At submission reopen/refill and compare against reviewed manifest; hold on material drift.
- [ ] Add queue for login/verification, ambiguous fields, unsupported portals, changed forms, missing answers and manual handoff. Provide direct link and prepared documents for blocked cases. No silent success or drop.
- **Gate:** controlled ATS multi-step form fills automatically from the profile and tailored PDF without user interaction; required unknown answers hold; a permitted live form can be inspected/prepared where authorized. Separately label live form preparation coverage; do not claim live support from fixture tests.

### C6 — 24-hour review, safe timed submission, receipts and tracking

- [ ] Build state machine and durable review timing in section 6.6. Create `ready_for_review` only when docs, full answer/form manifest and eligibility pass validation. Notify owner with secure link, exact version and UTC deadline rendered in local timezone; start review clock after complete application and confirmed dispatch to configured notification channel (delivery to provider is not proof user read it). Default review duration exactly 24 hours.
- [ ] Add review UI: job link and fit, PDF preview and editable LaTeX, cover letter, answers, verification/gaps, scheduled submission timestamp, approve now, reject, hold/edit, global pause. Explicit opt-in to standing auto-submit; without opt-in no live auto-submit. On edit restart clock after new validated version and notification. Keep immutable versions. Send configurable reminder (proposed 2h before); hold on required notification failure rather than silent submit.
- [ ] Implement deterministic due-task and immediate-approval paths through identical validation gates. Recheck job open, policy revision/opt-in, global pause, cap/budget, exact artifact/form/version hashes, unresolved issues, permitted adapter, verified claims and notification status. Enforce no live submission in demo/dry-run. Short job deadline is a notification/urgent review, not silent shortening of 24h.
- [ ] Protect concurrency using DB transaction + row/version checks, durable attempt ledger and unique application/attempt constraints; arbitrate reject/hold/pause before external action begins. Once irreversible request is in flight, do not claim it can be canceled. Use explicit unknown outcome and reconciliation instead of blind retries. Provider idempotency key only if actually supported. Do not promise exactly-once external delivery where impossible; ensure at-most-one unreconciled attempt.
- [ ] Save confirmation evidence (receipt ID/status/time and redacted proof), exact submitted snapshot and audit events. Show confirmed, failed, held, uncertain and manual statuses distinctly; do not mark submitted solely because button was clicked or HTTP returned 200. Notify after confirmation.
- [ ] Test entire autonomous pipeline using injected clock: discovery -> match -> PDF -> form -> notification -> 24h timeout -> mock receipt, plus immediate approval, cancellation, edit/restart, races, unknown outcome, expired job, changed form and budget/consent restrictions. Never wait a real 24h in CI; never submit real jobs as tests.
- **Gate:** complete unattended fixture vertical slice, persistent review across restart, no duplicate attempt under race, real UI reviews exact content, auto-submit executes by policy without requiring per-application click. Live submission remains blocked until C7 permitted capability verification.

### C7 — Always-on deployment and real-world rollout

- [ ] Extend actual Compose stack with scheduler and workers (discovery, analysis, rendering, browser; separate queues/processes as needed). PostgreSQL durable state, persistent private artifacts, browser profiles and database backups. Add health/restart policies, graceful stop, migration startup strategy and secrets via environment/secret manager. Redis if chosen is transport not authoritative state. Document Windows/macOS development and Linux 24/7 deployment, host sleep/network outage, backup and restore.
- [ ] Add dashboard for worker heartbeats, next/last successful poll per source, queue/backlog, errors, pending reviews and upcoming submissions, caps/AI usage, pause/resume, policy revision and confirmed receipts. Provide remote review via securely authenticated HTTPS/private network (no public unauthenticated UI). Keep polling without dashboard connected.
- [ ] Validate fresh install and a restart/recovery drill. Demonstrate live read-only monitoring, live AI (owner key), real PDF generation and permitted application preparation with an owner-controlled profile/test data as appropriate. Record exact configuration modes and redacted evidence. Use safe dry-run by default; no accidental live submission after reinstall/restart or development config change.
- [ ] Select an explicitly permitted real submission integration, validate in a sanctioned test environment if available, and obtain specific owner authorization before any genuine application used to validate submission. Inspect reviewed version and record actual confirmation or uncertainty. Only declare `live-verified` for capabilities that really passed; if no permitted integration is available, report named blocker and manual handoff. Do not claim full live application support in that case.
- **Gate:** always-on stack actually runs independently of editor, restarts recover deadlines and queues, source polling operates unattended, and at least one permitted live application submission path is verified before describing the product as full live end-to-end. Where blocked, ship honestly labeled dry-run/manual-handoff capability, not a false completion claim.

### C8 — Expand coverage and usability (complete product, not just one adapter)

- [ ] Maintain source capability matrix showing independent discovery/prepare/submit support, tested versions, verification date and restrictions. Add Ashby and other documented feeds if not already completed; evaluate SmartRecruiters, Workday portals, employer career pages, government job feeds and opt-in job-alert ingestion. For LinkedIn/Indeed use only permitted integrations/alert channels; no scraping or login evasion. Add employer-list import, board detection, coverage/health reporting and source disable controls. Never claim all jobs on the web.
- [ ] Implement safe generic HTML/JSON-LD extraction for authorized domains and generic form mapping, then bounded AI fallback with typed actions where permitted. Reuse validated mappings versioned by site/schema. Provide adapter authoring docs and contract tests. If a new site cannot be automated, create actionable manual task with documents and source link.
- [ ] Add batch review and mobile UX, notification preferences, profile import/export, answer-bank correction workflow, outcome/status history, activity summaries and calibration feedback. Tracking emails are optional scoped integrations; manual status entry remains available. Optional embeddings/local AI should not delay core production path.
- [ ] Calibrate ranking using labeled examples and audit false negatives; track discovered, excluded, matched, prepared, blocked, confirmed and uncertain counts separately. Provide source freshness and coverage metrics rather than misleading all-market coverage. Add usage/cost controls, concurrency and load tests appropriate for personal deployments.
- **Gate:** multiple live discovery adapters are verified where network/permissions allow; adapters are pluggable; new jobs move through the supported pipeline automatically; blocked cases are surfaced; user can manage complete workflow through one interface.

### C9 — GitHub release, independent installation and maintenance

- [ ] Reuse https://github.com/Minjunkng/career-agent. Verify visibility, license and remotes; do not create a second repository. If existing public release lacks license, recommend a compatible permissive license (MIT proposal) and obtain owner approval before adding/changing license. No owner personal data or secrets in public files, examples, CI, screenshots, history or issues.
- [ ] Add/update README quickstart, `.env.example`, sample profile and fixture sources, Docker install with demo and live dry-run, onboarding guide, supported-source capability table, AI billing/keys, review policy and opt-in, operations/backups/security/privacy docs, troubleshooting, contributor and adapter guide, SECURITY.md, release/changelog and CI. No actual maintainer credentials required.
- [ ] Fresh-install test from clean clone using only documented steps; run full unit/integration/browser tests; run lint/type checks, secret scan (tracked files/history), dependency/license/security review and test isolated build. CI must not access real job application endpoints or require actual credentials; optional live read-only smoke tests explicitly separated from CI.
- [ ] Publish/commit scoped tested changes to existing remote when authorized; tag release only when its documented scope is accurate. Report commit SHA, actual test results, supported and blocked live capabilities, installation steps and outstanding risks. No public publication or permission changes without authorization; if remote credentials unavailable, continue locally and report next action.
- **Gate:** another person can clone and install their own private instance, populate their own profile, connect their own AI provider and sources, run the autonomous workflow and control 24-hour submission. Release status distinguishes actual live capability from fixture/demo. Keep issue backlog for real integration blockers; no false green status.

### 10.1 Milestone handoff record (append to docs/PROGRESS.md)

```markdown
## Session YYYY-MM-DD
- Starting commit / ending commit:
- Milestone and checked tasks:
- Implementation files and migrations:
- Tests/builds (exact command, exit, pass/fail/skip counts):
- Live checks (read-only / preparation / submission; authorization and redacted evidence):
- Capability status changes (mock / partial / working / live-verified / blocked):
- Decisions and deviations from plan:
- Remaining blockers, risks and owner actions:
- Next smallest testable task:
```

### 10.2 Operational runbook deliverables

Document exact project-specific commands once implemented (do not invent command success): install dependencies, start demo stack, run migrations, create owner, configure profile/source/provider, start always-on workers, inspect source/worker health, run safe live read-only smoke test, preview pending applications, pause/resume, backup/restore, update version, and execute test suites. Include a first-run checklist, a safe dry-run to live transition checklist and a rollback plan. Provide a CLI or authenticated UI action for discovery smoke test and retrying *read-only or idempotent* tasks; ambiguous external submissions require reconciliation, not a retry button.

## 11. Existing GitHub repository and open-source distribution

Target repository: https://github.com/Minjunkng/career-agent. It already exists. Confirm local `origin` matches; reuse the repo and existing project structure. Never execute `gh repo create` for this project unless the owner separately requests a different repository. Public source code must never imply public user data. Implement per-install configuration and isolated data, not a centralized shared applicant profile.

Required files: README.md, AGENTS.md, IMPLEMENTATION_PLAN.md, docs/PROGRESS.md, architecture/decisions and adapter documentation, `.env.example`, `.gitignore`/`.dockerignore`, pinned dependencies and migrations, Compose and CI, CONTRIBUTING.md, SECURITY.md, approved LICENSE, release notes, issue/PR templates where appropriate. Add safe synthetic demo fixtures and a local mock ATS. Preserve any existing approved license; proposed MIT only if no license exists and owner agrees. Do not change visibility or permissions without approval. Before any authorized push, inspect staged diff and run secret/PII scans, including reachable history; stop if leakage is found and ask owner before destructive remediation. No personal career facts, credentials, provider prompts with private data, database dumps, PDFs, browser cookies, logs, or real submission receipts in Git. Ensure fresh-clone instructions don't require the maintainer's API key.

## 12. Critical acceptance test matrix

Use fake provider, synthetic profiles, mock ATS, controlled UTC clock and isolated test infrastructure. Add regression tests for discovered bugs.

| Scenario | Expected behaviour |
|---|---|
| New job arrives between polls | Imported, filtered, assessed and queued automatically |
| Duplicate job or concurrent workers | One canonical application; no duplicate submit |
| Closed/updated job | Expire or re-evaluate; material changes invalidate review |
| AI invents a metric or evidence ID | Reject/hold artifact; no automatic submission |
| Prompt injection in posting/form/PDF | Treated as untrusted data; cannot disclose secrets or alter policy |
| Missing mandatory eligibility/answer | Route to needs-input; do not start auto-submit window |
| PDF compile failure or unsafe LaTeX | Block review readiness; bounded repair/retry |
| Notification fails | Hold/retry; countdown does not start silently |
| User approves before deadline | Exactly one eligible submission attempt immediately |
| User rejects one second before due | Cancellation wins if external submission has not begun |
| User holds or edits | No submission while held; revised snapshot gets fresh review window |
| No response at 23h59m | No automatic submission |
| No response at/after 24h, enabled policy, all gates pass | Exactly one submission attempt |
| Auto-submit not enabled / dry-run | No live submission, regardless of elapsed time |
| Policy disabled, paused or revoked before due | Do not submit |
| Restart before/after deadline | Resume persisted schedule; recheck all guards |
| Reminder or user notification unavailable | Hold according to conservative notification policy |
| Job closes or application deadline is earlier | Hold/expire; request immediate approval where appropriate; no silent shortening |
| Live form/document differs from reviewed snapshot | Hold and re-review |
| CAPTCHA/MFA/unsupported site/required attestation | Human exception, no bypass |
| Timeout after clicking submit | Uncertain state and reconciliation; no blind retry |
| Confirmation received | Save receipt and exact submitted version; notify user |
| AI budget or application cap exhausted | Pause relevant new work; show reason and retain queue |
| User tries stale approval version | Reject stale action and show current snapshot |
| New user clones public repository | Runs demo without secrets or maintainer data |

Test clock advancement, UTC/timezone and daylight-saving presentation, race conditions, worker death, network outage, DB restore, permissions, invalid upload/redirect, credential redaction, accessible UI and backup/restore. Never infer safety from happy-path tests alone.

## 13. Defaults, unresolved decisions and future enhancements

Defaults for now: self-hosted single-user, cloud AI optional, fake AI and dry-run by default, PostgreSQL, proposed 24-hour standing opt-out review after explicit enablement, SMTP or similar notification, 15/60 minute polling where permitted, 80 score threshold, low initial caps, reuse existing GitHub repository and its current visibility. These are configurable; only the 24-hour default review and autonomous workflow/open distribution were explicitly specified. Preserve an audit trail of policy changes.

Owner decisions needed when relevant (do not block synthetic development): license if not already approved; actual user profile and job-search geography/roles; target employer/source list; API provider/models and budget; notification destination; allowed submission sources and activation of standing consent; deployment host and remote-access method. Do not invent these values. Support non-OpenAI providers later without forcing users to migrate data.

Deferred: centralized multi-user SaaS, paid tiers, advanced learning, browser visual agents beyond bounded fallback, email/calendar integration, automated interview preparation, sophisticated vector retrieval, mobile native app and local GPU optimization. They must not delay real discovery, persistent experience and the supported end-to-end workflow.

## 14. Official references for implementation verification

Use current official documentation rather than relying on guessed endpoints, SDK signatures, model names, rate limits or terms. Validate permission separately for discovery, filling and actual submission.

- GitHub CLI and existing repository publishing: https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github
- GitHub CLI quickstart: https://docs.github.com/en/github-cli/github-cli/quickstart
- OpenAI API documentation: https://platform.openai.com/docs/overview
- OpenAI API pricing: https://platform.openai.com/pricing/
- Lever official postings API: https://github.com/lever/postings-api
- Greenhouse Job Board API: https://developers.greenhouse.io/job-board.html
- Playwright Python documentation: https://playwright.dev/python/docs/intro
- Docker Compose documentation: https://docs.docker.com/compose/
- Tectonic documentation: https://tectonic-typesetting.github.io/

## 15. Final definition of done — full implementation

No single test or mock proves production readiness. Report each item with evidence or a specific blocker. Do not announce full completion while a mandatory capability is still simulated or unverified.

- [ ] A new user can install from the existing repository using documented instructions, sign in, import/verify career evidence, store reusable bullets and answers, and manage preferences. Data persists across restart.
- [ ] At least Greenhouse and Lever live read-only discovery adapters implemented, tested and live-verified where access permits; Ashby and authorized employer sources extend coverage. A scheduler polls automatically, handles additions/changes/closures/duplicates, and routes qualifying new jobs without manual URL input. Source coverage and health visible.
- [ ] Live AI provider actually performs schema-validated matching and tailoring using persisted verified experience; production does not silently use FakeProvider. Deterministic ranking and eligibility, budgets and traceability demonstrated.
- [ ] Application pipeline creates real LaTeX/PDF, letter and answers, validates documents and facts, and shows exact immutable reviewed versions; user can edit, approve, reject or hold.
- [ ] Browser automation fills real supported application forms where permitted; generic fallback constrained; unsupported portals clearly marked with manual handoff. At least one permitted live end-to-end application submission path verified with explicit authorization and receipt before claiming full live automation.
- [ ] 24-hour opt-out policy is enabled by explicit standing consent; countdown after readiness and notification; automatic submission after inactivity, immediate approval, cancellation, hold/edit, reminders, restart and reconciliation all validated. No per-application approval required after timeout for an eligible application with valid standing policy.
- [ ] Always-on background services, persistent tasks, monitoring, restart recovery, backups, owner authentication and secure remote review validated. Closing browser/editor does not stop work.
- [ ] Full controlled integration tests and critical negative/race/restart tests pass; live checks and blocked paths honestly documented; no real application writes in CI.
- [ ] Other users can clone the existing public repository, run demo/dry-run, configure their own providers and sources and operate private instances; approved license, CI, documentation, safety limits and clean repository verified.

**Begin now:** audit the current checkout (C0), skip already verified work, implement the next missing tasks in C1 and C2, and proceed through the remaining gates in dependency order. Prioritize an actual stored profile and recurring live discovery, not another demo. Preserve the full product vision even when an integration is blocked. Do not stop at mock completion. Do not claim a capability works until demonstrated with the appropriate evidence.
