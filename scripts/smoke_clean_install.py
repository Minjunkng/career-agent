"""Walk through a fresh Compose demo using the owner dashboard."""

import argparse
import json
import os
from datetime import datetime, timedelta
from hashlib import sha256
from time import monotonic, sleep
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

JOB = "Inventory Analyst · Example Labs"


def api(page, path, token):
    response = page.request.get("/api/owner/" + path, headers={"Authorization": f"Bearer {token}"})
    if not response.ok:
        raise RuntimeError(f"Owner API returned {response.status} for {path}")
    return response.json()


def wait_for_review(page, token, status):
    limit = monotonic() + 90
    while monotonic() < limit:
        rows = api(page, "applications", token)
        if rows:
            if len(rows) != 1 or (rows[0]["title"], rows[0]["employer"]) != (
                "Inventory Analyst", "Example Labs",
            ):
                raise RuntimeError("Use a fresh project with only the controlled fixture")
            row = rows[0]
            if row["status"] == status:
                return row
            if row["status"] in {"held", "uncertain", "rejected"}:
                raise RuntimeError(f"Controlled review entered {row['status']}")
        sleep(1)
    raise RuntimeError(f"Controlled review did not reach {status}")


def onboarding(page, token):
    assert api(page, "experience", token) == []
    expect(page.get_by_label("Name", exact=True)).to_have_value("")
    page.get_by_label("Name", exact=True).fill("Synthetic New Owner")
    page.locator('input[name="target_roles"]').fill("Inventory Analyst")
    page.get_by_role("button", name="Save profile").click()
    expect(page.get_by_text("Profile saved.")).to_be_visible()
    profile = api(page, "profile", token)["profile"]
    assert profile["name"] == "Synthetic New Owner"
    assert profile["target_roles"] == ["Inventory Analyst"]

    page.get_by_label("Paste content").fill(
        "Experience\nAnalyst | Example Labs\n- Reconciled sample inventory records.",
    )
    page.get_by_role("button", name="Preview extraction", exact=True).click()
    expect(page.get_by_text("Analyst · experience · line 3")).to_be_visible()
    assert api(page, "experience", token) == []
    page.get_by_role("button", name="Import drafts").click()
    expect(page.get_by_text("Imported as drafts.")).to_be_visible()
    assert api(page, "experience", token)[0]["state"] == "draft"
    review = page.get_by_role("region", name="Import review")
    review.get_by_role("button", name="Load import batches").click()
    review.get_by_role("button", name="TEXT", exact=False).click()
    review.get_by_label("Decision").select_option("verify")
    review.get_by_role("button", name="Apply selected decisions").click()
    expect(review.get_by_text("Analyst · verified")).to_be_visible()
    with page.expect_download() as download:
        page.get_by_role("button", name="Export private JSON").click()
    with download.value.path().open(encoding="utf-8") as exported:
        data = json.load(exported)
    assert data["profile"]["name"] == profile["name"]
    assert data["records"][0]["state"] == "verified"
    print("Fresh onboarding preserved the profile, verified imported evidence, and exported JSON.")


def controlled_receipt(page, token):
    policy = api(page, "review-policy", token)
    assert policy["controlled"] and not policy["auto_submit"]
    expect(page.get_by_label("Name", exact=True)).to_have_value("Synthetic Owner")
    expect(page.get_by_text("Built SQL reports for sample inventory.", exact=True)).to_be_visible()
    pending = wait_for_review(page, token, "pending_review")
    deadline = datetime.fromisoformat(pending["deadline"])
    assert deadline - datetime.fromisoformat(pending["review_started_at"]) == timedelta(hours=24)
    detail = api(page, "applications/" + pending["id"], token)
    snapshot = detail["snapshot"]
    assert snapshot["adapter"] == "controlled" and snapshot["form"]["fields"]["tools"] == "SQL"
    path = f"/api/owner/jobs/{pending['job_id']}/artifacts/{snapshot['artifact_id']}"
    assert page.request.get(path).status == 401
    pdf = page.request.get(path, headers={"Authorization": f"Bearer {token}"})
    assert pdf.ok and pdf.headers["cache-control"] == "no-store"
    contents = pdf.body()
    assert contents.startswith(b"%PDF-")
    assert sha256(contents).hexdigest() == snapshot["pdf_sha256"]

    review = page.get_by_role("region", name="Applications and activity")
    review.get_by_role("button", name="Load applications").click()
    review.get_by_role("button", name=JOB).click()
    expect(review.get_by_text("Review notice delivered", exact=True)).to_be_visible()
    expect(review.get_by_text("Approved answer revision 1", exact=True)).to_be_visible()
    review.get_by_role("button", name="Review exact PDF and LaTeX").click()
    expect(review.get_by_title("Reviewed application PDF")).to_be_visible()
    review.get_by_role("button", name="Approve controlled submission").click()
    result = wait_for_review(page, token, "submitted")
    assert result["snapshot_id"] == pending["snapshot_id"]
    receipt = result["receipt"]["reference"]
    assert receipt.startswith("demo-")
    review.get_by_role("button", name="Load applications").click()
    review.get_by_role("button", name=JOB).click()
    expect(review.get_by_text(f"Controlled receipt {receipt}", exact=True)).to_be_visible()
    assert api(page, "operations", token)["daily"]["confirmed"] == 1
    print("Fresh controlled deployment recorded one confirmed receipt from dashboard approval.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["onboarding", "controlled"])
    parser.add_argument("--dashboard", required=True)
    args = parser.parse_args()
    url = urlsplit(args.dashboard)
    if (url.scheme != "http" or url.hostname != "127.0.0.1" or url.path not in {"", "/"}
            or url.query or url.fragment or url.username or url.password):
        parser.error("Use the loopback URL of a fresh synthetic demo dashboard")
    token = os.environ["CAREER_AGENT_OWNER_TOKEN"]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.getenv("SMOKE_BROWSER_CHANNEL", "chrome"))
        try:
            context = browser.new_context(base_url=args.dashboard, accept_downloads=True)
            page = context.new_page()
            page.goto("/")
            expect(page.get_by_text("Controlled mode", exact=True)).to_be_visible()
            assert page.request.get("/api/owner/profile").status == 401
            page.get_by_label("Owner access token").fill(token)
            page.get_by_role("button", name="Sign in").click()
            expect(page.get_by_text("Profile and job preferences")).to_be_visible()
            if args.phase == "onboarding":
                onboarding(page, token)
            else:
                controlled_receipt(page, token)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
