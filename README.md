# Career Agent

Career Agent stores résumé evidence and screening answers in a private career
bank. Its background worker checks approved career sites, supported public job
boards, and Canadian listings from JobNotifier. It can assess recognized
requirements against verified evidence and compile a tailored LaTeX résumé and
PDF for review.

The live dry-run workflow prepares qualifying applications for manual handoff.
Controlled demo portals exercise browser form filling, document upload, and
submission review. Source-specific capabilities and live acceptance status are
documented in [Source support](docs/SOURCE_SUPPORT.md) and the
[completion plan](COMPLETION_PLAN_V3.md).

External AI is off by default. The optional OpenAI API integration uses
separate API billing. Sign in with ChatGPT plan usage is planned.
Cover letters are optional. Supply your own when a portal requires one.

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

For a clean Docker walkthrough with synthetic onboarding and a confirmed
application receipt, see the [clean-install walkthrough](docs/OPERATIONS.md#clean-install-walkthrough).

## Use the private career bank and live discovery

Copy `.env.example` to `.env` for Compose. Set a private PostgreSQL password
before storing personal data, generate an owner token with
`python -c "import secrets; print(secrets.token_urlsafe(32))"`, and place it in
`CAREER_AGENT_OWNER_TOKEN`. Use `CAREER_AGENT_MODE=live_dry_run` for public
board discovery, or `demo` for the private career bank and controlled portal.
For native development, set the same values as environment variables in the
API and worker terminals. Set the same `DATABASE_URL` for migration, API and
worker, then run the migration before starting the API.

Sign in on the dashboard with the owner token. Save your profile and role
preferences, add career facts, or import résumé text, a selectable-text PDF
(up to 2 MB and 20 pages) or structured JSON records. Edit and verify each draft
before allowing matching to use it. The bank also supports evidence-backed
bullets, scoped answers and a private JSON export.

Use **Import review** to compare original PDF or text segments with current
drafts. Apply verify or reject decisions together, or edit a draft in the
career records and reopen its import batch. Structured exports preserve
evidence links when reimported as a complete batch. Imported records always
begin as drafts. Original PDF binaries are discarded after text extraction.
The LaTeX text import accepts document sections, paragraphs and basic list
items. It extracts draft text without compiling the source and preserves
the original line for review.

In live dry run, register a board slug or supported hosted board URL. The
worker polls independently of the dashboard. Compose starts it alongside the
API. For the native setup, run `python -m career_agent.worker` with the same
virtual environment and database settings. Use **Refresh results** to see
source health and discovered jobs. For a read-only feed check, run
`python -m career_agent.worker --smoke <adapter> <board>` with an approved board
slug. The command does not write to the database.

For other employer pages, paste saved HTML into **Import a public career
page snapshot**. The importer reads bounded JobPosting JSON-LD and suggests
recognized board links for owner approval. Later imports preserve previously
seen postings absent from the supplied page. Regions and work mode influence
preference fit by default. Select **Require** on the profile for a strict
preference.

To enroll several employers at once, use **Enroll an employer list** with
CSV headers `employer,board_url`. Each URL must point to a recognized public
board. Existing registered boards keep their settings.

To discover jobs directly from an employer's site, use **Monitor a company
careers site**. Enter an approved HTTPS careers section URL such as
`https://example.com/careers` and confirm that the employer permits recurring
reads. With **Follow links within this careers section** enabled, the worker
rotates through up to five linked job pages per poll, checks robots rules,
and reads structured `JobPosting` data. Previously seen postings stay visible
after partial scans. For a permitted BambooHR careers URL, select **Render a
public BambooHR page** and start Compose with
`docker compose -f compose.yaml -f compose.public-browser.yaml --profile materials up --build --wait`.

Use **Monitor Canadian listings from JobNotifier** to add the Canadian and
Canada–US listings from its public feed. The discovery worker checks supported
employer boards for descriptions. Aggregator-only listings stay visible
with an unverified-details hold. Initial inventory and unknown publication
dates follow the settings in your profile.

Qualifying Greenhouse applications can include a private preview of the
employer's public screening form. The preview uses verified information,
references the prepared PDF, and marks required questions still needing an
answer. Complete the application on the employer site.

For paid matching, configure `OPENAI_API_KEY`, a structured-output-capable
`CAREER_AGENT_MATCH_MODEL`, `CAREER_AGENT_MATCH_DAILY_LIMIT` (1–100),
`CAREER_AGENT_AI_MONTHLY_USD`, and the model's input and output USD rates per
million tokens in `CAREER_AGENT_MATCH_INPUT_USD_PER_MILLION` and
`CAREER_AGENT_MATCH_OUTPUT_USD_PER_MILLION`. The worker sends a bounded job
description and selected verified facts to OpenAI. It excludes profile contact
fields, drafts, answers and bullets. Spend estimates use your configured rates
and can differ from your bill. The application waits for verified facts before
starting paid matching. Without external AI configuration the live worker
uses local matching. The local matcher cites verified technical evidence
and holds requirements it cannot verify.

Use `CAREER_AGENT_AI_TASK_MODELS` to override the model ID and both rates for
`matching`, `material-drafting`, `resume-evidence-extraction`, or
`synthetic-smoke`. Compose passes the same configuration to the API and
analysis worker. Tasks without an override use the effective matching model
and its rates. The matching task uses the existing `CAREER_AGENT_MATCH_*`
settings when it has no override. An owner action with its own override
can run with its API key and budget even when paid matching is disabled.

```dotenv
CAREER_AGENT_AI_TASK_MODELS='{"material-drafting":{"model":"your-model-id","input_usd_per_million":"2","output_usd_per_million":"5"}}'
```

The model ID and prices here are illustrative. Supply a model with Structured
Outputs support and its input and output rates in USD per million tokens.
The dashboard shows the active analysis model and configured owner-action
models under **Usage by AI task**. Each request records its selected rates
when it reserves budget and uses those rates to settle reported token usage.
[OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) ·
[OpenAI pricing](https://platform.openai.com/pricing/)

With an authorized key, model and budget configured, run
`python -m career_agent.worker --paid-ai-smoke` for one bounded synthetic
request. This command may incur a charge and sends no profile information.
Point it at the same migrated database as the worker so both share the
monthly allowance. The signed-in dashboard shows the effective limits,
estimated spend and outstanding reservations under **AI connection and
budget**. When the provider does not report usage, the request's estimated
reservation remains charged against the applicable allowances. Set
`CAREER_AGENT_AI_DAILY_USD` for a daily allowance below the monthly cap.

Set `CAREER_AGENT_AI_DAILY_CALLS` to cap paid requests across all tasks per
UTC day. For independent ceilings, set `CAREER_AGENT_AI_TASK_LIMITS` to a JSON
object in the API and analysis worker environments. Compose passes the same
value to both. This example caps matching and leaves budget for owner actions.

```dotenv
CAREER_AGENT_AI_DAILY_USD=1
CAREER_AGENT_AI_MONTHLY_USD=10
CAREER_AGENT_AI_DAILY_CALLS=30
CAREER_AGENT_AI_TASK_LIMITS='{"matching":{"daily_usd":0.25,"monthly_usd":5,"daily_calls":20}}'
```

Task names are `matching`, `material-drafting`, `resume-evidence-extraction`,
and `synthetic-smoke`. Each task can set any of `daily_usd`, `monthly_usd`,
or `daily_calls`. Unset task limits inherit the shared ceilings. A call cap
of zero blocks new requests within its scope. The separate matching call
and concurrency settings still apply. A denied request makes no provider
call. **Usage by AI task** shows counts, estimated spend, and reservations
from the time this version starts recording split usage. Existing shared
spend is retained.

Set `CAREER_AGENT_AI_CONCURRENCY` to an integer from 1 to 100 to limit the
simultaneous paid requests across the analysis worker, owner AI actions and
the synthetic provider check. Leave it unset to allow the existing matching
concurrency setting and spend limits to govern admission. Compose shares
the setting across services. For native commands, use the same environment
settings and database. The dashboard reports occupied slots. When all slots
are busy, matching stays queued and owner actions return a retryable message.
A returned request releases its slot. If its process exits without reporting
completion, the slot becomes available after five minutes. Financial
reservations remain allocated whenever the provider reports no usage.

### Review structured résumé imports

Choose **Group recognized career sections** when importing résumé text,
selectable PDFs, or bounded LaTeX. The extractor groups explicit headings
such as `Inventory Analyst | Example Labs | 2021-01-01 – 2024-01-31` under
their career section and keeps wrapped bullet lines together. Use
`YYYY-MM-DD – Present` for an ongoing role. Partial or ambiguous dates
stay in the original text for review.

Preview the extraction before saving drafts. In **Import review**, compare
the original lines and their group with the extracted record, correct
fields if needed, then save the edits as a draft or verify the record.
Use **Extract one draft per line** to review source text line by line.
Both local extraction modes work without a paid provider.

For optional AI evidence selection in live dry run, set
`CAREER_AGENT_AI_IMPORTS_ENABLED=1`, supply the API service key described under
**Draft application materials with AI**, and configure the model, rates and
shared budget above. The setting is off by default. The preview runs locally.
**Extract drafts with AI** sends candidate résumé
statements for selection and charges the shared budget. Common contact
patterns and recognizable instruction lines are filtered before sending.
Selected statements keep their original wording and source references,
and still require owner verification.

### Workspace privacy

Use **Workspace privacy** in the signed-in dashboard to set an optional
retention period for reviewed import originals or delete active workspace
data. **Export private JSON** saves a portable copy of the profile and
career records. For deletion scope and backup handling, see
[deployment and recovery](docs/OPERATIONS.md#retention-and-deletion).

### Draft application materials with AI

Matching can select a focused set of verified résumé statements. The
compiler preserves coverage of supported mandatory requirements when it
fits the résumé to the page limit.

In live dry run, set `CAREER_AGENT_AI_DRAFTS_ENABLED=1` and configure the
model, rates and shared budget above. For Compose, supply the API service key via
`CAREER_AGENT_DRAFT_OPENAI_API_KEY`. For a native API process, use
`OPENAI_API_KEY`. The feature is disabled by default.

Open a manual application, choose a cover letter or enter experience questions,
then select **Draft with AI for review**. The provider receives the role title,
verified statements and eligible questions. It returns selections of complete
statements, which Career Agent assembles into drafts with saved citations.
Existing approved answers and your edits take precedence. Legal and sensitive
questions stay owner-resolved. The action uses the shared AI budget and saves a
new manual package for review.

### Compile résumés with the native worker

Install Tectonic 0.17.0 from the official release and set
`CAREER_AGENT_TECTONIC_EXE` to the executable path and
`CAREER_AGENT_TECTONIC_CACHE` to a private local directory. With those
environment variables set, run `python -m scripts.prewarm_tex` once with
network access. The prewarm step contains only a synthetic résumé. Subsequent
worker compilations use the local cache.

With matching and the compiler configured, the worker generates a sectioned
résumé for current assessments that pass mandatory eligibility and reach
`CAREER_AGENT_RESUME_MINIMUM_SCORE` (default 80). The model can rank cited
evidence; the résumé uses the owner's verified wording. Configure
`CAREER_AGENT_RESUME_LAYOUT` as `standard` or `compact`, and
`CAREER_AGENT_RESUME_MAX_PAGES` from 1 to 3 (default 1).
Open **View compatibility** to preview PDF and LaTeX and check screening
questions against approved answers. Use `global`, `employer: Name` or
`role: Title` for answer reuse scope.
The career profile can choose the versioned standard or compact template.
**Custom LaTeX style** accepts an article document-class font size of 10,
11, or 12 pt and optional paragraph spacing from 0 to 8 pt. The renderer
applies these settings to the trusted template. Saved style changes produce
new résumé versions after matching and compilation.
Open a job's compatibility view to override the layout for that posting.
Standard section declarations control the order. Saving creates a new
version, preserves the previous PDF, and requires fresh review.
The editor also accepts a template with approved placeholders, for example

~~~tex
\documentclass[11pt]{article}
\begin{document}
{{contact}}
{{skill}}
{{experience}}
\end{document}
~~~

Available section placeholders are `{{experience}}`, `{{education}}`, `{{project}}`,
`{{skill}}`, `{{accomplishment}}` and `{{bullet}}`. The renderer appends
verified sections omitted from the order. To scope a verified résumé bullet,
add a tag such as `role: Software Developer`.
If a current résumé is held after a compiler failure, select **Retry résumé
generation** from its compatibility view after correcting the issue.

The Compose materials profile adds a dedicated renderer and a networkless
compiler. Run `docker compose --profile materials up --build --wait` to
exercise it on a Docker host. The image verifies the Tectonic release digest,
warms its cache during build, and exchanges only source and PDF files over a
private spool volume at runtime. See the audit for current verification.

Keep the dashboard on loopback or an authenticated private HTTPS deployment.
Treat JSON exports as private. PDF imports extract selectable text and do not
retain the uploaded document.

## Checks

Run `python -m pip check`, `python -m ruff check .` and `python -m pytest -q`
with the virtual environment's Python. In `web`, run `npm run build` followed
by `npm run typecheck`.

## Application review and tracking

The review worker creates a manual handoff when a current résumé is ready for
a real posting. Use **Applications and activity** to open the original posting,
review the exact PDF and LaTeX, save screening answers and any owner-authored
letter, and record outcomes. Each version keeps the original
artifact references and hashes. Run `python -m career_agent.worker --role review`
as a separate native process, or use the Compose review service.

The authenticated dashboard is the default notification inbox. To deliver
notices to the owner over TLS, set `CAREER_AGENT_SMTP_HOST`,
`CAREER_AGENT_SMTP_PORT` (default 465), `CAREER_AGENT_NOTIFICATION_FROM`,
`CAREER_AGENT_NOTIFICATION_TO`, and an SMTP username/password pair if required.
The recipient is an owner-configured address. It is never taken from a posting.

The controlled ATS integration exercises exact form replay, PDF upload, a
persistent 24-hour clock, hold/reject/pause, and receipt verification. The
application keeps ambiguous attempts for reconciliation without another send.
Automatic submission is off by default and limited to demo-mode, loopback
fixture jobs. Live dry run offers manual handoff, and `live_enabled` remains
guarded pending a permitted live adapter and production acceptance.

### Run the controlled worker demo

Use a newly migrated, disposable demo database. Configure a private owner
token and the native compiler as above. Install the locked browser test
dependencies and a supported Chromium browser once.

```powershell
python -m pip install -r requirements-browser.lock
python -m playwright install chromium
New-Item -ItemType Directory -Force runtime | Out-Null
$env:DATABASE_URL = "sqlite:///runtime/controlled-demo.db"
$env:CAREER_AGENT_MODE = "demo"
$env:CAREER_AGENT_CONTROLLED_ATS_ORIGIN = "http://127.0.0.1:3210"
python -m alembic upgrade head
python -m career_agent.worker --seed-controlled-demo
```

Start `python -m career_agent.demo_portal` and `python -m career_agent.worker`
in separate terminals. Use the same database and mode for the worker and
your API. Keep the portal running for receipt lookup. The worker ranks the
seeded posting locally, compiles a PDF, fills an approved sample answer, and
creates an inbox review without paid AI. Sign in and open **Applications and
activity** to inspect the exact package. Approve the controlled submission to
complete the demo immediately, or enable the 24-hour policy before preparation
to exercise the deadline. A policy change during review requires fresh form
preparation. The local portal keeps only synthetic receipts in memory. Career
Agent persists its confirmed receipts in the demo database.

To verify this workflow with an accelerated clock after a clean install, set
`CAREER_AGENT_BROWSER_TEST_CHANNEL=chromium` and run `python -m pytest -q`.
Run `python -m scripts.smoke_career_bank` after the frontend build to exercise
the signed-in dashboard at a mobile viewport. Set `SMOKE_BROWSER_CHANNEL`
to `chromium` for the Playwright-managed browser or `chrome` for installed Chrome.

See [the production completion plan](COMPLETION_PLAN_V3.md),
[the supporting requirements](IMPLEMENTATION_PLAN.md),
[implementation progress](docs/PROGRESS.md),
[deployment and recovery](docs/OPERATIONS.md),
[supported sources](docs/SOURCE_SUPPORT.md) and the
[demo architecture decision](docs/decisions/0001-demo-runtime.md).
