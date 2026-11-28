# Deployment and recovery

Run the services independently of the editor with
`docker compose --profile materials up --build --wait`. The API's `/health`
checks the process, and `/ready` checks the database migration head. Check
`docker compose --profile materials ps` and the discovery health and
application activity views after a restart.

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
