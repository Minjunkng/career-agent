"""Exercise review progress with a backlog and a PostgreSQL outage in a disposable demo."""

import argparse
import os
import re
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlsplit

import httpx


def seed(snapshot_id, count):
    from sqlalchemy import select

    from career_agent.controlled_demo import FIXTURE_ID
    from career_agent.discovery import record_postings, stamp
    from career_agent.knowledge import profile_row
    from career_agent.storage import applications, database, database_url, jobs, outbox, transaction

    engine = database(database_url())
    if os.getenv("CAREER_AGENT_MODE") != "demo" or engine.dialect.name != "postgresql":
        raise RuntimeError("The drill requires a disposable PostgreSQL demo")
    with transaction(engine) as conn:
        app = conn.execute(select(applications)).mappings().one()
        job = conn.execute(select(jobs)).mappings().one()
        if (app.status != "pending_review" or app.data["snapshot_id"] != snapshot_id
                or app.job_id != job.id or job.source != "fixture"
                or job.external_id != FIXTURE_ID):
            raise RuntimeError("The drill requires a fresh controlled demo awaiting review")
        now = datetime.now(UTC)
        revision = profile_row(conn).revision
        record_postings(conn, "fixture", {
            f"queue-drill-{i}": {
                "title": f"Synthetic workload {i}", "employer": "Example Labs",
                "description": "Synthetic workload without matching requirements.",
                "url": job.data["url"], "fixture_profile_revision": revision,
            } for i in range(count)
        }, now, complete=False)
        conn.execute(outbox.insert(), [{
            "id": f"queue-drill-notice:{i:05}", "status": "queued", "data": {
                "type": "review_notice", "kind": "test", "application_id": None,
                "snapshot_id": None, "due": stamp(now - timedelta(minutes=1)),
                "queued_at": stamp(now - timedelta(minutes=1)), "tries": 0,
            },
        } for i in range(count)])
        reminder_id = f"review:{snapshot_id}:reminder"
        reminder = conn.execute(select(outbox.c.data).where(
            outbox.c.id == reminder_id, outbox.c.status == "queued",
        )).scalar_one()
        conn.execute(outbox.update().where(outbox.c.id == reminder_id).values(
            data={**reminder, "due": stamp(now), "queued_at": stamp(now)},
        ))


def wait_ready(client, status, seconds):
    end = monotonic() + seconds
    while monotonic() < end:
        try:
            if client.get("/ready").status_code == status:
                return
        except httpx.RequestError:
            pass
        sleep(0.5)
    raise RuntimeError(f"Readiness failed to reach HTTP {status}")


def run_drill(client, compose, count):
    from scripts.smoke_controlled_compose import fixture, read, wait_for

    if read(client, "/mode")["mode"] != "demo":
        raise RuntimeError("Use a disposable demo deployment")
    row = wait_for(client, "pending_review")
    subprocess.run(
        [*compose, "exec", "-T", "controlled-worker", "python", "-", "--seed",
         row["snapshot_id"], "--count", str(count)],
        input=Path(__file__).read_bytes(), check=True, timeout=90,
    )
    before = read(client, "/api/operations")
    if min(before["queue"].get("pending", 0), before["queue"].get("queued", 0)) < count // 2:
        raise RuntimeError("The matching and notification queues did not build up")
    try:
        subprocess.run([*compose, "stop", "db"], check=True, timeout=30)
        wait_ready(client, 503, 15)
        sleep(6)
    finally:
        recovery_started = monotonic()
        subprocess.run([*compose, "start", "db"], check=True, timeout=30)
    wait_ready(client, 200, 30)
    recovery_time = monotonic() - recovery_started
    reminder_end = monotonic() + 30
    while monotonic() < reminder_end:
        recovered = fixture(client)
        if not recovered or (
            recovered["status"], recovered["snapshot_id"], recovered["deadline"]
        ) != ("pending_review", row["snapshot_id"], row["deadline"]):
            raise RuntimeError("The review snapshot or deadline changed during recovery")
        if recovered["reminder_sent"]:
            break
        sleep(0.5)
    else:
        raise RuntimeError("The due reminder did not progress after database recovery")

    approval_started = monotonic()
    read(client, f"/api/applications/{row['id']}/decision", "POST", {
        "version": recovered["version"], "snapshot_id": recovered["snapshot_id"],
        "action": "approve",
    })
    confirmed = wait_for(client, "submitted")
    approval_time = monotonic() - approval_started
    after = read(client, "/api/operations")
    pending = after["queue"].get("pending", 0)
    notices = after["queue"].get("queued", 0)
    if (confirmed["snapshot_id"] != row["snapshot_id"]
            or not (confirmed.get("receipt") or {}).get("reference", "").startswith("demo-")
            or after["daily"]["confirmed"] != 1):
        raise RuntimeError("The demo did not record exactly one confirmed submission")
    if approval_time > 45 or not count // 2 <= pending < count or notices < count // 2:
        raise RuntimeError("Review did not complete within 45 seconds while queues were backlogged")
    print(f"Readiness recovered in {recovery_time:.1f}s. "
          f"Approval confirmed in {approval_time:.1f}s.")
    print(f"One receipt with {pending} matching jobs and {notices} notices still queued.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--compose-exe", help="Standalone Compose executable, if needed")
    parser.add_argument("--project", default="career-agent-queue-drill")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 200 <= args.count <= 5000:
        parser.error("Choose between 200 and 5000 entries per queue")
    if args.seed:
        seed(args.seed, args.count)
        return
    if not args.env_file:
        parser.error("Provide the disposable Compose project's environment file")
    if not re.fullmatch(r"career-agent-queue-drill(?:-[a-z0-9]{1,20})?", args.project):
        parser.error("Use the reserved queue drill Compose project name")
    address = os.environ["CAREER_AGENT_COMPOSE_SMOKE_URL"]
    url = urlsplit(address)
    if (url.scheme, url.hostname, url.path, url.query, url.fragment) != (
        "http", "127.0.0.1", "", "", "",
    ) or url.username or url.password:
        parser.error("Use the dedicated loopback API URL")
    compose = [args.compose_exe] if args.compose_exe else ["docker", "compose"]
    compose += ["-p", args.project, "--env-file", str(args.env_file),
                "--profile", "materials", "--profile", "controlled"]
    with httpx.Client(base_url=address, trust_env=False, timeout=5, headers={
        "Authorization": "Bearer " + os.environ["CAREER_AGENT_OWNER_TOKEN"],
    }) as client:
        run_drill(client, compose, args.count)


if __name__ == "__main__":
    main()
