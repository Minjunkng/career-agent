# Career Agent

Career Agent is a self-hosted recruitment assistant under development. It stores
an owner’s career evidence, polls public employer job boards and can assess
discovered roles against verified facts with a configured OpenAI model.

## Run the demo

Use Python 3.14 and Node.js 24. In PowerShell, install the locked dependencies
and start the API from the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
npm.cmd --prefix web ci
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn career_agent.main:app --host 127.0.0.1
```

In a second terminal, run `npm.cmd --prefix web run dev -- --hostname 127.0.0.1`.
Open the dashboard at <http://127.0.0.1:3000> and the API health endpoint at
<http://127.0.0.1:8000/health>. On macOS or Linux, use `.venv/bin/python` and
`npm` in the same commands.

For the containerized demo, start a Docker engine with Compose v2 and run
`docker compose up --build --wait`. On Windows with Rancher Desktop, select
the Moby engine and use `docker-compose.exe` if the Docker CLI cannot find the
plugin. The API applies migrations to PostgreSQL before serving traffic. Both
published ports bind to loopback.

## Use the private career bank and live discovery

Copy `.env.example` to `.env` for Compose. Set a private PostgreSQL password
before storing personal data, generate an owner token with
`python -c "import secrets; print(secrets.token_urlsafe(32))"`, and place it in
`CAREER_AGENT_OWNER_TOKEN`. Use `CAREER_AGENT_MODE=live_dry_run` for public
board discovery, or `demo` to keep only the career bank and sample assessment.
For native development, set the same values as environment variables in the
API and worker terminals. Set the same `DATABASE_URL` for migration, API and
worker, then run the migration before starting the API.

Sign in on the dashboard with the owner token. Save your profile and role
preferences, add career facts, or import résumé text, a selectable-text PDF
(up to 2 MB and 20 pages) or structured JSON records. Edit and verify each draft
before allowing matching to use it. The bank also supports evidence-backed
bullets, scoped answers and a private JSON export.

In live dry run, register a board slug or supported hosted board URL. The
worker polls independently of the dashboard. Compose starts it alongside the
API. For the native setup, run `python -m career_agent.worker` with the same
virtual environment and database settings. Use **Refresh results** to see
source health and discovered jobs. For a read-only feed check, run
`python -m career_agent.worker --smoke <adapter> <board>` with an approved board
slug. The command does not write to the database.

For paid matching, configure `OPENAI_API_KEY`, a structured-output-capable
`CAREER_AGENT_MATCH_MODEL`, `CAREER_AGENT_MATCH_DAILY_LIMIT` (1–100),
`CAREER_AGENT_AI_MONTHLY_USD`, and the model's input and output USD rates per
million tokens in `CAREER_AGENT_MATCH_INPUT_USD_PER_MILLION` and
`CAREER_AGENT_MATCH_OUTPUT_USD_PER_MILLION`. The worker sends a bounded job
description and selected verified facts to OpenAI. It excludes profile contact
fields, drafts, answers and bullets. Spend estimates use your configured rates
and can differ from your bill. The application waits for verified facts before
starting paid matching. Without AI configuration it continues public discovery
and keeps the jobs queued.

### Compile résumés with the native worker

Install Tectonic 0.17.0 from the official release and set
`CAREER_AGENT_TECTONIC_EXE` to the executable path and
`CAREER_AGENT_TECTONIC_CACHE` to a private local directory. With those
environment variables set, run `python -m scripts.prewarm_tex` once with
network access. The prewarm step contains only a synthetic résumé. Subsequent
worker compilations use the local cache.

With matching and the compiler configured, the worker generates a one-page
résumé for current assessments that pass mandatory eligibility and reach
`CAREER_AGENT_RESUME_MINIMUM_SCORE` (default 80). Open **View compatibility**
to preview the compiled PDF and its LaTeX source once the artifact is ready.
The optional compiler test uses the same paths. Compose does not package
the compiler yet.

Keep the dashboard on loopback or an authenticated private HTTPS deployment.
Treat JSON exports as private. PDF imports extract selectable text and do not
retain the uploaded document.

## Checks

Run `python -m pip check`, `python -m ruff check .` and `python -m pytest -q`
with the virtual environment's Python. In `web`, run `npm run build` followed
by `npm run typecheck`.

The public demo assessment uses synthetic data. The document studio currently
supports read-only previews. Cover letters, form preparation, review deadlines
and submission are pending. The application rejects `live_enabled` until a
permitted, verified submission adapter exists.

See [the implementation plan](IMPLEMENTATION_PLAN.md),
[implementation progress](docs/PROGRESS.md),
[supported sources](docs/SOURCE_SUPPORT.md) and the
[demo architecture decision](docs/decisions/0001-demo-runtime.md).
