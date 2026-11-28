# Demo runtime

The native demo runs two processes: FastAPI serves the deterministic assessment,
and Next.js fetches it server-side and renders the dashboard. The provider
contract takes typed jobs and evidence. The API has no submission route.

Alembic can run against a disposable SQLite database during native development
and against PostgreSQL in Compose. The baseline tracks the schema revision.
Business tables will begin in M1, with PostgreSQL as the durable store.

The demo stays local and unauthenticated because it exposes only synthetic
fixtures. Add authentication before introducing personal records. Introduce
workers and durable scheduling with workflow persistence in M1.
