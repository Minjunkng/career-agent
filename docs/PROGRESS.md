# Implementation progress

## M0 · Repository and demo scaffold

- [x] Inspect the empty Windows workspace and initialize local Git on `main`.
- [x] Add safe ignore rules, dependency locks and a synthetic-data CI workflow.
- [x] Build the FastAPI health and assessment routes, Next.js dashboard and
  deterministic fake provider.
- [x] Add an Alembic baseline and a PostgreSQL Compose configuration.
- [x] Install the project dependencies in the workspace.
- [ ] Run the PostgreSQL container smoke test. The Compose configuration
  validates, but the Docker engine is unavailable in this session.
- [ ] Verify hosted CI after the repository has an authorized GitHub remote.

Local checks passed for dependency consistency, Ruff, two pytest tests,
the SQLite baseline migration, the running API health endpoint, the production
frontend build, and TypeScript. A local HTTP smoke test confirmed the production
dashboard rendered the job, matched evidence, and unmatched requirement from the
running API. The Compose smoke test is configured in CI.

The first GitHub push is intended for private staging. A public release and
license choice remain owner decisions.

## Next milestone · M1

The initial workflow storage migration has been added and applied to a local
SQLite demo database. Implement the profile and evidence schema, provenance,
revision tracking, authenticated access, and a durable task/outbox worker.
Test verification rules, duplicate constraints and restart recovery with
synthetic data.
