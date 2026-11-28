# Production completion audit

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
| A01 | PARTIAL | Existing workspace passed locked dependency checks and frontend build/type checking. Clean-clone installation pending. |
| A02 | INTEGRATION_VERIFIED | PostgreSQL 17.12 ran fresh schema migrations, a populated upgrade from 0006 to 0007, concurrent claims and backup/restore. |
| A03 | PARTIAL | Browser import review, PostgreSQL migration and API smoke passed. Grouped extraction and full second-owner onboarding remain open. |
| A04 | PARTIAL | Changed job or profile versions hold current review, and policy revisions prevent a stale send. Broader evidence and form edit cases remain. |
| A05 | LIVE_READ_VERIFIED (historical) | Source counts and exact scope in [source support](SOURCE_SUPPORT.md). Live reads were not repeated this session. |
| A06 | FIXTURE_VERIFIED | Discovery recurrence and lease recovery exercised in `tests/test_discovery.py`. |
| A07 | MISSING | Generic discovery and employer enrollment. |
| A08 | PARTIAL | Application deduplication for exact canonical URLs and tracking-only aliases is tested. Discovery-level identity and employer requisition matching remain. |
| A09 | PARTIAL | Closed postings cannot generate or preview new materials. Backfill and submission gates pending. |
| A10 | PARTIAL | Alias-aware lexical retrieval, rare-term weighting and relevant-passage regression tested. Embeddings and broader evaluation pending. |
| A11 | FIXTURE_VERIFIED | `tests/test_matching.py` rejects unsupported evidence and material rankings. Full injection/adversarial suite pending. |
| A12 | BLOCKED | No authorized paid AI configuration for a scoped live smoke. |
| A13 | PARTIAL | SQLite quota, reservation and usage tests. PostgreSQL concurrency pending. |
| A14 | FIXTURE_VERIFIED | Current synthetic assessment automatically generates a native PDF and preserves history. |
| A15 | PARTIAL | Standard native PDF and compact PDF through the real compiler spool verified locally. Isolated Compose image and generated output need running Docker. |
| A16 | PARTIAL | Trusted template escapes values; limits and OS isolation configured. Template imports, hostile TeX and runtime isolation tests pending. |
| A17 | PARTIAL | Evidence revisions and original wording bound to PDF. Draft letter and exact approved answers exercised in `tests/test_documents.py` and `tests/test_materials.py`. Rewriting and generated screening answers pending. |
| A18 | FIXTURE_VERIFIED | Headless Chrome visits two local pages, fills known fields and stages PDF bytes. The fixture saw GET requests only. |
| A19 | PARTIAL | Required declaration stays unresolved and answer reuse checks expiry, length, evidence and scope. Conditional fields and challenge coverage pending. |
| A20 | FIXTURE_VERIFIED | Form drift and job closure block the send boundary; manual material versions remain immutable. |
| A21 | FIXTURE_VERIFIED | Delivery starts the clock; failed review notifications hold the application. |
| A22 | FIXTURE_VERIFIED | Fake clock tests the exact boundary; Chrome and the loopback portal exercise the timed send. |
| A23 | PARTIAL | Concurrent due claims and repeated execution yield one intent. Full approval-versus-timeout stress testing remains. |
| A24 | FIXTURE_VERIFIED | Hold, reject, pause and disabled live sends exercised; manual edits create separate snapshots. |
| A25 | FIXTURE_VERIFIED | UTC deadline survives SQLite engine restart and retains 24 elapsed hours across Toronto daylight-saving time. Dashboard uses the configured timezone. |
| A26 | INTEGRATION_VERIFIED | Review concurrency passed on SQLite and PostgreSQL. Controlled intents are unique and interrupted sends reconcile through receipt evidence. |
| A27 | FIXTURE_VERIFIED | Expired sending lease enters uncertain and matches a receipt without another send. |
| A28 | PARTIAL | Closed and revoked-policy cases tested. Real ATS and requisition identity gates pending. |
| A29 | PARTIAL | Durable outbox, retries, reminders and owner review UI implemented. SMTP and mobile acceptance pending. |
| A30 | PARTIAL | Owner-only artifact and material previews, local-origin browser restrictions and escaped TeX. Full release security checks pending. |
| A31 | BLOCKED | Split worker and migration services configured. Docker runtime and recovery untested. |
| A32 | INTEGRATION_VERIFIED | Actual pg_dump and pg_restore preserved a confirmed receipt. Freezing the restored queue prevented replay. |
| A33 | BLOCKED | Unattended release run still needs a Docker host and complete production configuration. |
| A34 | BLOCKED | No permitted real applicant-side preparation target established. |
| A35 | BLOCKED | No sanctioned live submission target and authorization. |
| A36 | BLOCKED | Independent installation gate and owner license and publication decisions. |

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
