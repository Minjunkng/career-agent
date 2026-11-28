# Career Agent

Career Agent is a self-hosted recruitment assistant under development. The first
milestone displays a synthetic job and the evidence a deterministic provider
found for each requirement. The demo uses no credentials or personal profile.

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
plugin. The API container applies the baseline migration to PostgreSQL before
serving traffic. Both published ports bind to loopback.

## Checks

Run `python -m pip check`, `python -m ruff check .` and `python -m pytest -q`
with the virtual environment's Python. In `web`, run `npm run build` followed
by `npm run typecheck`.

The demo exposes only synthetic data. Authentication, persistent profile and
workflow records, real discovery, PDF generation and application submission are
future milestones. The fake provider works offline. A future OpenAI integration
will require separately configured API credentials and billing.

See [implementation progress](docs/PROGRESS.md) and the
[demo architecture decision](docs/decisions/0001-demo-runtime.md).
