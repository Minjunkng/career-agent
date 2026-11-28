"""Exercise the built dashboard and API with a disposable private database."""

import contextlib
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from playwright.sync_api import expect, sync_playwright


def ready(url):
    for _ in range(50):
        try:
            if httpx.get(url, trust_env=False, timeout=1).is_success:
                return
        except httpx.RequestError:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"Service unavailable at {url}")


@contextlib.contextmanager
def process(args, env, cwd=None):
    with subprocess.Popen(args, env=env, cwd=cwd, stdout=subprocess.DEVNULL) as child:
        try:
            yield child
        finally:
            child.terminate()
            child.wait(timeout=10)


def check_browser(env):
    api = [sys.executable, "-m", "uvicorn", "career_agent.main:app", "--port", "8129"]
    dashboard = "http://127.0.0.1:3129"
    health = "http://127.0.0.1:8129/health"
    web = [
        shutil.which("node"), "node_modules/next/dist/bin/next", "start",
        "--hostname", "127.0.0.1", "--port", "3129",
    ]
    with process(web, env, "web"), sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.getenv("SMOKE_BROWSER_CHANNEL", "chrome"))
        page = browser.new_page()

        def sign_in():
            page.goto(dashboard)
            page.get_by_label("Owner access token").fill(env["CAREER_AGENT_OWNER_TOKEN"])
            page.get_by_role("button", name="Sign in").click()
            expect(page.get_by_text("Profile and job preferences")).to_be_visible()

        with process(api, env):
            ready(health)
            ready(dashboard)
            sign_in()
            page.get_by_label("Name", exact=True).fill("Synthetic Owner")
            page.get_by_role("button", name="Save profile").click()
            expect(page.get_by_text("Profile saved.")).to_be_visible()
            page.get_by_label("Title or question").fill("Inventory reporting")
            page.get_by_label("Provenance").fill("Synthetic work log")
            page.get_by_label("Fact, bullet or answer").fill("Validated inventory using SQL.")
            page.get_by_role("button", name="Save draft").click()
            expect(page.get_by_text("Draft saved.")).to_be_visible()
            page.get_by_role("button", name="verify", exact=True).click()
            expect(page.get_by_text("Record verified.")).to_be_visible()
            page.get_by_label("Paste content").fill(
                "Synthetic project report\nDiscarded sample line.",
            )
            page.get_by_role("button", name="Import drafts").click()
            expect(page.get_by_text("Imported as drafts.")).to_be_visible()
            page.get_by_role("button", name="Load import batches").click()
            page.get_by_role("button", name="TEXT", exact=False).filter(
                has_text="2 records",
            ).click()
            review = page.get_by_role("region", name="Import review")
            expect(review.get_by_text("Synthetic project report").first).to_be_visible()
            review.get_by_label("Decision").nth(0).select_option("verify")
            review.get_by_label("Decision").nth(1).select_option("retire")
            review.get_by_role("button", name="Apply selected decisions").click()
            expect(review.get_by_text("retired", exact=False)).to_be_visible()

        with process(api, env):
            ready(health)
            sign_in()
            expect(page.get_by_label("Name", exact=True)).to_have_value("Synthetic Owner")
            career_records = page.get_by_role("region", name="Career records")
            entry = career_records.get_by_role("listitem").filter(has_text="Inventory reporting")
            expect(entry).to_contain_text("verified")
            expect(entry).to_contain_text("Validated inventory using SQL.")
        browser.close()
    print("Owner profile and verified evidence persisted across API restart.")


def main():
    Path("runtime").mkdir(exist_ok=True)
    with TemporaryDirectory(dir="runtime") as temporary:
        env = {
            **os.environ,
            "DATABASE_URL": f"sqlite:///{(Path(temporary) / 'smoke.db').resolve().as_posix()}",
            "CAREER_AGENT_MODE": "live_dry_run",
            "CAREER_AGENT_OWNER_TOKEN": secrets.token_urlsafe(32),
            "API_BASE_URL": "http://127.0.0.1:8129",
            "NEXT_TELEMETRY_DISABLED": "1",
        }
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True)
        check_browser(env)


if __name__ == "__main__":
    main()
