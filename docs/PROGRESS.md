# Implementation progress

[IMPLEMENTATION_PLAN.md](../IMPLEMENTATION_PLAN.md) is the current roadmap.
The earlier M0 scaffold is retained. This tracker uses C0–C9.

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
