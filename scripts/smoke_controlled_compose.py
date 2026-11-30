"""Confirm an isolated controlled submission through the local owner API."""

import argparse
import os
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from urllib.parse import urlsplit

import httpx


def read(client, path, method="GET", body=None):
    response = client.request(method, path, json=body)
    response.raise_for_status()
    return response.json()


def fixture(client):
    rows = read(client, "/api/applications")
    if not rows:
        return None
    if len(rows) != 1 or rows[0]["title"] != "Inventory Analyst":
        raise RuntimeError("Use a separate database seeded with only the controlled demo")
    item = read(client, f"/api/applications/{rows[0]['id']}")
    if item["snapshot"]["adapter"] != "controlled":
        raise RuntimeError("The application does not use the controlled portal")
    return item


def wait_for(client, status):
    deadline = monotonic() + 105
    while monotonic() < deadline:
        if row := fixture(client):
            if row["status"] == status:
                return row
            if row["status"] == "uncertain" or (
                row["status"] == "held" and row.get("reason") != "Waiting for form preparation"
            ):
                raise RuntimeError("The controlled application needs investigation")
        sleep(1)
    raise RuntimeError(f"Controlled application did not reach {status}")


def check_timed(client):
    row = fixture(client)
    if not row or row["status"] not in {"pending_review", "submitted"}:
        raise RuntimeError("The timed controlled application is not reviewable or confirmed")
    started = datetime.fromisoformat(row["review_started_at"])
    due = datetime.fromisoformat(row["deadline"])
    if due - started != timedelta(hours=24):
        raise RuntimeError("The review deadline does not equal 24 elapsed hours")
    if row["status"] == "pending_review":
        if datetime.now(UTC) >= due + timedelta(seconds=30):
            raise RuntimeError("The worker did not confirm a receipt by the deadline")
        print(f"Controlled review started {started.isoformat()} and is due {due.isoformat()}.")
        return
    if datetime.now(UTC) < due or row.get("decision") != "policy_timeout":
        raise RuntimeError("The controlled application did not submit on policy timeout")
    if not row.get("receipt", {}).get("reference") or not row.get("reminder_sent"):
        raise RuntimeError("The timed submission is missing a reminder or confirmed receipt")
    confirmed = [event for event in read(client, "/api/activity")
                 if event["kind"] == "application.submitted"
                 and event["application_id"] == row["id"]]
    if len(confirmed) != 1 or datetime.fromisoformat(confirmed[0]["at"]) < due:
        raise RuntimeError("The confirmed activity does not show one timely submission")
    print("The 24-hour controlled workflow recorded a synthetic receipt.")


def wait_timed(client):
    row = fixture(client)
    if row and row["status"] == "pending_review":
        due = datetime.fromisoformat(row["deadline"])
        while (seconds := (due - datetime.now(UTC)).total_seconds()) > 0:
            sleep(min(60, seconds))
        wait_for(client, "submitted")
    check_timed(client)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--start-timed", action="store_true")
    action.add_argument("--check-timed", action="store_true")
    action.add_argument("--wait-timed", action="store_true")
    args = parser.parse_args()
    address = os.getenv("CAREER_AGENT_COMPOSE_SMOKE_URL", "http://127.0.0.1:8000")
    url = urlsplit(address)
    if url.scheme != "http" or url.hostname != "127.0.0.1" or url.path not in ("", "/") or (
        url.username or url.password or url.query or url.fragment
    ):
        raise ValueError("Use only the dedicated Compose smoke API on loopback")
    with httpx.Client(base_url=address, trust_env=False, timeout=5,
                      headers={"Authorization": "Bearer " + os.environ[
                          "CAREER_AGENT_OWNER_TOKEN"
                      ]}) as client:
        if args.check_timed:
            check_timed(client)
            return
        if args.wait_timed:
            wait_timed(client)
            return
        row = wait_for(client, "pending_review")
        if args.start_timed:
            policy = read(client, "/api/review-policy")
            if not policy["controlled"] or policy["paused"]:
                raise RuntimeError("The controlled demo must be unpaused")
            if not policy["auto_submit"]:
                read(client, "/api/review-policy", "PUT", {
                    "revision": policy["revision"], "auto_submit": True, "paused": False,
                })
                row = fixture(client)
                read(client, f"/api/applications/{row['id']}/prepare", "POST", {
                    "version": row["version"], "snapshot_id": row["snapshot_id"],
                })
                wait_for(client, "pending_review")
            check_timed(client)
            return
        client.post(f"/api/applications/{row['id']}/decision", json={
            "version": row["version"], "snapshot_id": row["snapshot_id"], "action": "approve",
        }).raise_for_status()
        confirmed = wait_for(client, "submitted")
        if confirmed["id"] != row["id"] or not confirmed.get("receipt", {}).get("reference"):
            raise RuntimeError("The isolated controlled receipt was not recorded")
    print("The isolated controlled worker recorded a synthetic receipt.")


if __name__ == "__main__":
    main()
