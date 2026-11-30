# Deployment and recovery

Run the services independently of the editor with
`docker compose --profile materials up --build --wait`. The API's `/health`
checks the process, and `/ready` checks the database migration head. Check
`docker compose --profile materials ps` and the discovery health and
application activity views after a restart.

## Worker recovery

Use **Worker health and backlog** in the authenticated dashboard to check
the last heartbeat, queue counts, and oldest recorded queue time. Inspect
the held application for the failure reason, required fields, and current
material snapshot. A controlled preparation lease is recoverable by another
worker. For a held controlled package, **Prepare form again** queues a new
attempt and clears the old deadline. Once the new snapshot is valid and the
inbox notification is recorded, it receives a fresh 24-hour review window.

Restart the affected worker with the same database and configuration. A
missed reminder or overdue review may require fresh preparation. Treat an
uncertain submission as pending reconciliation. Keep the original receipts
available and use the application's activity timeline to check the recorded
outcome before taking further action.

When changing the matching model, stop analysis workers using the previous
configuration and restart them together with the new configuration. A model
change requeues current open jobs and holds any review that still references
the old matching output. Historical files and receipts remain available.

## Isolated browser acceptance check

Run `docker compose --profile browser-check run --rm --build browser-check`
to build the pinned browser dependencies and exercise controlled preparation.
The check runs in a non-root, networkless container with a read-only root
filesystem. A synthetic portal listens on the container's own loopback.
The container is given no database settings, AI key, or host file mounts.

## Imported template acceptance

With the materials profile running, send the synthetic acceptance script
to the material worker. It uses its own temporary SQLite database and
compiles through the shared spool.

```sh
docker compose --profile materials exec -T materials-worker python - < scripts/smoke_tex_templates.py
```

The image and native prewarm script populate the offline cache for every
supported font size. The check covers complete templates with reordered
sections, selectable text, page count and text origins, owner-only
downloads, and an unsupported edit that preserves the current PDF.

## Clean-install walkthrough

Use a fresh checkout, two empty Compose projects, and two environment files
based on `.env.example`. Set `CAREER_AGENT_MODE=demo`, a synthetic owner
token and a PostgreSQL password in each file. Give each project distinct
loopback ports with `CAREER_AGENT_API_PORT` and `CAREER_AGENT_WEB_PORT`.
Host Python and Node dependencies are only needed for native development
or optional verification scripts.

Start the onboarding project and open its dashboard. Sign in, save a
synthetic owner profile, preview and import one résumé statement, verify it
in **Import review**, and download **Export private JSON**.

```sh
docker compose -p career-onboarding --env-file /private/onboarding.env up --build --wait
```

Start the second project with the controlled and materials profiles. The
controlled seed creates its own fixed synthetic profile and verified
answers in the empty database. Sign in there, load applications, open
**Inventory Analyst · Example Labs**, review the exact PDF and answers,
and choose **Approve controlled submission**. Reload applications and open
the record to see the confirmed synthetic receipt.

```sh
docker compose -p career-controlled --env-file /private/controlled.env \
  --profile materials --profile controlled up --build --wait --wait-timeout 180
```

For a repeatable browser check, install the browser test lockfile and run
`python -m scripts.smoke_clean_install onboarding --dashboard http://127.0.0.1:3041`
or use the `controlled` phase with the second dashboard URL. Export the
corresponding owner token before each run. The script defaults to Chrome.
Run `python -m playwright install chromium` and set
`SMOKE_BROWSER_CHANNEL=chromium` to use Playwright-managed Chromium.

The controlled worker connects to a separate browser through a shared Unix socket.
The native runner uses its existing local browser path. The Compose browser
owns a synthetic loopback portal and accepts only preparation, submission,
and receipt requests through the shared socket. Its synthetic receipt store
survives browser-service restarts on that private volume. Keep this profile
on a separate disposable demo database.

Set `CAREER_AGENT_API_PORT` and `CAREER_AGENT_WEB_PORT` in the temporary
environment file to avoid conflicts with an existing stack. Both still
bind to loopback. Export the matching synthetic owner token and set
`CAREER_AGENT_COMPOSE_SMOKE_URL` to the chosen loopback API URL before
running the smoke script. Windows installations with the standalone Compose
CLI can use `docker-compose.exe` for the same commands.

For the real elapsed-time check, start with a fresh controlled database and
run `python -m scripts.smoke_controlled_compose --start-timed` in place of
the immediate approval smoke. It prints the persisted UTC deadline. Restart
the worker or database during the window, then run
`python -m scripts.smoke_controlled_compose --check-timed` to check that
deadline. Run it again after the deadline to verify the reminder and confirmed
receipt. Use `--wait-timed` to wait for and verify the receipt in one process.
Keep the Docker host awake and the controlled stack running through the
deadline.

## Queue load and database recovery drill

Start a fresh controlled demo in a reserved project such as
`career-agent-queue-drill` with separate loopback ports. The drill requires
one synthetic application awaiting review and writes to that disposable
database. Set the two port variables and the owner token in the temporary
environment file. Export the same owner token and loopback API URL before
running the script.

```sh
docker compose -p career-agent-queue-drill --env-file /tmp/career-queue.env \
  --profile materials --profile controlled up --build --wait --wait-timeout 180
python -m scripts.smoke_queue_recovery --env-file /tmp/career-queue.env --count 1000
```

The drill adds matching tasks and inbox notices, advances the synthetic
reminder's due time, and interrupts PostgreSQL. It verifies readiness
recovery, preservation of the review deadline, reminder progress, and one
confirmed receipt after owner approval while both queues are backlogged.
Pass `--compose-exe docker-compose.exe` when using standalone Compose on
Windows, and select a fresh reserved project with `--project` for a new run.

## Backup and restore

Keep database dumps in an encrypted private directory. They include profile
facts, documents, screening answers, and receipts. Store deployment secrets
separately. The compiler spool contains transient files and is excluded from
backup.

With the database running, create a custom-format backup inside the database
container, then copy it to a private location. Run the commands from the
repository directory and replace the example destination with your private path.

```sh
docker compose exec db pg_dump --format=custom --no-owner \
  --username=career_agent --file=/tmp/career-agent.backup career_agent
docker compose cp db:/tmp/career-agent.backup /private/backups/career-agent.backup
```

Test restoration into a separate empty PostgreSQL database while application
workers are stopped. Use `pg_restore --exit-on-error --no-owner` and point
`DATABASE_URL` at the restored database. Run migrations, then freeze restored
submission work before starting the API or workers.

```sh
python -m alembic upgrade head
python -m career_agent.worker --freeze-restored-queue
```

Check the preserved application snapshots and receipts through the dashboard.
The freeze command preserves history, holds pending review work, and marks
in-flight sends uncertain. Review the restored state before adjusting policy.

To roll back revision 0009 after a new intent has been recorded for an
application with a cancelled predecessor, restore a private pre-upgrade
backup. Revision 0008's uniqueness constraint cannot represent both intents.

## Retention and deletion

Workspace privacy keeps import originals indefinitely by default. An owner
can set a number of days measured from import. The review worker checks the
policy hourly and removes up to 100 eligible batches per check. A batch
becomes eligible once its age reaches the retention period and all its
records have been reviewed. Structured records, evidence revisions, and
application snapshots survive this scheduled cleanup.

The dashboard requires the owner token and the exact phrase
`DELETE WORKSPACE DATA` for a complete workspace reset. The reset clears
the profile, facts, record revisions, import originals, generated documents,
applications, receipts, sources, job history, and queued work from the
active database. It resets retention settings, pauses submission, and
preserves worker configuration, sign-in, and AI budget accounting. Retry
after any active submission or notification finishes.

Use **Export private JSON** for a portable career-bank copy before deletion.
Backup files, downloaded copies, data at outside providers, and historical
database storage or logs have their own deletion lifecycle. Database row
deletion does not sanitize storage media. The compiler spool removes
temporary artifacts separately. A restore from a pre-deletion backup can
restore the deleted records, so keep each backup aligned with your
retention and deletion policy.
