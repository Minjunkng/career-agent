"""Exercise the built dashboard and API with a disposable private database."""

import contextlib
import os
import secrets
import shutil
import subprocess
import sys
import time
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import select

from career_agent.ai_budget import Budget
from career_agent.discovery import record_postings, stamp
from career_agent.documents import artifacts
from career_agent.knowledge import profile_row
from career_agent.review import now_utc, stage_manual_once
from career_agent.storage import database, jobs, transaction
from career_agent.worker_health import write_heartbeat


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
        page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True,
                                has_touch=True)

        def sign_in():
            page.goto(dashboard)
            page.get_by_label("Owner access token").fill(env["CAREER_AGENT_OWNER_TOKEN"])
            page.get_by_role("button", name="Sign in").click()
            expect(page.get_by_text("Profile and job preferences")).to_be_visible()

        with process(api, env):
            ready(health)
            ready(dashboard)
            sign_in()
            page.get_by_role("button", name="Check setup status").click()
            budget_status = page.get_by_text("No active paid analysis worker")
            expect(budget_status).to_be_visible()
            budget_panel = page.locator("#ai-setup")
            expect(budget_panel.get_by_text("0 shared AI requests in flight")).to_be_visible()
            budget_panel.get_by_text("Usage by AI task", exact=True).click()
            expect(budget_panel.get_by_text("Résumé evidence import", exact=True)).to_be_visible()
            expect(budget_panel.get_by_text("Application drafts", exact=True)).to_be_visible()
            budget = Budget("1", "2", "5", model="fixture-matching")
            write_heartbeat(database(env["DATABASE_URL"]), "analysis", {"analysis": True},
                            now_utc(), ai_limits={
                                **budget.public_limits(), "daily_matching_calls": 10,
                                "matching_concurrency": 1, "matching_model": budget.public_model(),
                            })
            page.get_by_role("button", name="Refresh setup status").click()
            expect(budget_panel.get_by_text(
                "fixture-matching · 2 input / 5 output USD per million tokens",
            )).to_be_visible()
            expect(page.get_by_role("button", name="Send a test notification")).to_be_disabled()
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
            selector = page.locator('#career-import select:has(option[value="pdf"])')
            selector.select_option("pdf")
            page.locator('input[name="pdf"]').set_input_files({
                "name": "synthetic.pdf", "mimeType": "application/pdf", "buffer": sample_pdf(),
            })
            page.locator('select[name="reading_order"]').select_option("visual")
            page.get_by_role("button", name="Preview PDF extraction").click()
            expect(page.get_by_text("Synthetic PDF preview text.", exact=True)).to_be_visible()
            selector.select_option("text")
            page.get_by_label("Paste content").fill(
                "Projects\nSynthetic Study | Example Group\n"
                "- Synthetic project report\n- Discarded sample line.",
            )
            page.get_by_role("button", name="Preview extraction", exact=True).click()
            expect(page.get_by_text("Synthetic Study · project · line 3")).to_be_visible()
            page.get_by_role("button", name="Import drafts").click()
            expect(page.get_by_text("Imported as drafts.")).to_be_visible()
            page.get_by_role("button", name="Load import batches").click()
            page.get_by_role("button", name="TEXT", exact=False).filter(
                has_text="2 records",
            ).click()
            review = page.get_by_role("region", name="Import review")
            expect(review.get_by_text("Synthetic project report").first).to_be_visible()
            review.get_by_text("Edit draft fields").first.click()
            review.get_by_label("Draft wording").first.fill("Corrected synthetic project evidence.")
            review.get_by_label("Decision").nth(0).select_option("verify")
            review.get_by_label("Decision").nth(1).select_option("retire")
            review.get_by_role("button", name="Apply selected decisions").click()
            expect(review.get_by_text("retired", exact=False)).to_be_visible()
            expect(review.get_by_text("Corrected synthetic project evidence.")).to_be_visible()
            careers = page.locator("#career-sites")
            browser_option = careers.get_by_label("Render a public BambooHR page", exact=False)
            expect(browser_option).to_be_visible()
            careers.get_by_label("Employer", exact=True).fill("Synthetic Employer")
            careers.get_by_label("Careers section URL").fill("https://employer.example/careers")
            careers.get_by_label("The employer permits the recurring reads selected above").check()
            careers.get_by_role("button", name="Start monitoring").click()
            expect(page.get_by_text("Source registered.", exact=False)).to_be_visible()
            page.get_by_label("JobNotifier permits recurring reads").check()
            page.get_by_role("button", name="Add JobNotifier").click()
            expect(page.get_by_role("link", name="https://my-job-notifier.vercel.app/")).to_be_visible()

        with process(api, env):
            ready(health)
            sign_in()
            expect(
                page.get_by_role("link", name="https://employer.example/careers"),
            ).to_be_visible()
            expect(
                page.get_by_role("link", name="https://my-job-notifier.vercel.app/"),
            ).to_be_visible()
            expect(page.get_by_label("Name", exact=True)).to_have_value("Synthetic Owner")
            career_records = page.get_by_role("region", name="Career records")
            entry = career_records.get_by_role("listitem").filter(has_text="Inventory reporting")
            expect(entry).to_contain_text("verified")
            expect(entry).to_contain_text("Validated inventory using SQL.")
            engine = database(env["DATABASE_URL"])
            try:
                seed_manual_review(engine)
            finally:
                engine.dispose()
            page.get_by_role("button", name="Load applications").click()
            page.get_by_role("button", name="Synthetic review · Example Labs").click()
            review = page.get_by_role("region", name="Applications and activity")
            handoff = review.get_by_text("Continue this application on the employer site.")
            expect(handoff).to_be_visible()
            review.get_by_text("Résumé evidence and file checksum").click()
            expect(review.get_by_text("PDF SHA-256", exact=False)).to_be_visible()
            review.get_by_role("button", name="Review exact PDF and LaTeX").click()
            expect(review.get_by_title("Reviewed application PDF")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
            privacy = page.get_by_role("region", name="Workspace privacy")
            privacy.get_by_role("button", name="Load privacy settings").click()
            erase = privacy.get_by_role("button", name="Delete workspace data")
            expect(erase).to_be_disabled()
            confirmation = privacy.get_by_label("Type DELETE WORKSPACE DATA to confirm")
            confirmation.fill("DELETE WORKSPACE DATA")
            erase.click()
            expect(page.get_by_label("Owner access token")).to_be_visible()
            expect(page.get_by_text("Workspace data deleted", exact=False)).to_be_visible()
            sign_in()
            expect(page.get_by_label("Name", exact=True)).to_have_value("")
            expect(page.get_by_text("Your career bank is empty.")).to_be_visible()
        browser.close()
    print("Owner persistence, site registration, import, review and workspace erasure passed.")


def sample_pdf():
    writer = PdfWriter()
    page = writer.add_blank_page(500, 500)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }),
        }),
    })
    text = DecodedStreamObject()
    text.set_data(b"BT /F1 12 Tf 30 420 Td (Synthetic PDF preview text.) Tj ET")
    page.replace_contents(text)
    binary = BytesIO()
    writer.write(binary)
    return binary.getvalue()


def seed_manual_review(engine):
    now = now_utc()
    binary = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    writer.write(binary)
    pdf = binary.getvalue()
    tex = "Synthetic review source"
    with transaction(engine) as conn:
        record_postings(conn, "smoke", {"review": {
            "title": "Synthetic review", "employer": "Example Labs", "description": "SQL",
            "url": "https://example.invalid/review",
        }}, now)
        job = conn.execute(select(jobs).where(jobs.c.source == "smoke")).mappings().one()
        conn.execute(artifacts.insert().values(
            id="smoke-review", job_id=job.id, job_version=job.version,
            profile_revision=profile_row(conn).revision, status="ready", config_key="smoke",
            data={"generated_at": stamp(now), "pdf": b64encode(pdf).decode(), "tex": tex,
                  "pdf_sha256": sha256(pdf).hexdigest(),
                  "tex_sha256": sha256(tex.encode()).hexdigest(),
                  "verified_claims": []},
        ))
    assert stage_manual_once(engine, now)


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
