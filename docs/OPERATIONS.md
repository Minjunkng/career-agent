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

The optional controlled profile connects the regular worker to a separate
browser through a shared Unix socket. Use a fresh Compose project and port
bindings, demo mode, and a synthetic owner token.

```sh
docker compose -p career-controlled --profile materials --profile controlled up --build --wait
python -m scripts.smoke_controlled_compose
```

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
