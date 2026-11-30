"""Confirm an isolated controlled submission through the local owner API."""

import os
from time import monotonic, sleep

import httpx


def wait_for(client, status):
    deadline = monotonic() + 105
    while monotonic() < deadline:
        response = client.get("/api/applications")
        response.raise_for_status()
        rows = response.json()
        for row in rows:
            if row["status"] == status:
                return row
            if row["status"] in {"held", "uncertain"}:
                raise RuntimeError("The controlled application needs investigation")
        sleep(1)
    raise RuntimeError(f"Controlled application did not reach {status}")


def main():
    with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False, timeout=5,
                      headers={"Authorization": "Bearer " + os.environ[
                          "CAREER_AGENT_OWNER_TOKEN"
                      ]}) as client:
        row = wait_for(client, "pending_review")
        client.post(f"/api/applications/{row['id']}/decision", json={
            "version": row["version"], "snapshot_id": row["snapshot_id"], "action": "approve",
        }).raise_for_status()
        confirmed = wait_for(client, "submitted")
        if confirmed["id"] != row["id"] or not confirmed.get("receipt", {}).get("reference"):
            raise RuntimeError("The isolated controlled receipt was not recorded")
    print("The isolated controlled worker recorded a synthetic receipt.")


if __name__ == "__main__":
    main()
