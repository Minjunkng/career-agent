import os
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from json import dumps
from threading import Thread
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from career_agent.browser import ControlledATS, FormChallenge
from career_agent.controlled_demo import SCREENING_ANSWER
from career_agent.demo_portal import create_portal


def test_controlled_adapter_rejects_external_and_noncanonical_origins():
    for origin in ("https://example.com:443", "http://localhost:4000", "http://127.0.0.1:4000/x"):
        with pytest.raises(ValueError, match="loopback"):
            ControlledATS(origin)


def test_demo_portal_rejects_invalid_upload_and_keeps_one_receipt(tmp_path):
    database = tmp_path / "receipts.sqlite"
    client = TestClient(create_portal(database))
    intent = str(uuid4())
    data = {"intent": intent, "snapshot_hash": "a" * 64, "fields": dumps({
        "name": "Synthetic Owner", "email": "owner@example.invalid", "tools": SCREENING_ANSWER,
    })}
    path = f"/receipts/{intent}"
    invalid = client.post("/submit", data=data, files={"resume": ("resume.pdf", b"invalid")})
    assert invalid.status_code == 422 and client.get(path).status_code == 404
    output = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    writer.write(output)
    files = {"resume": ("resume.pdf", output.getvalue(), "application/pdf")}
    accepted = client.post("/submit", data=data, files=files)
    assert accepted.status_code == 200
    restarted = TestClient(create_portal(database))
    assert restarted.post("/submit", data=data, files=files).status_code == 409
    assert restarted.get(path).json() == accepted.json()


@pytest.mark.skipif(
    not os.getenv("CAREER_AGENT_BROWSER_TEST_CHANNEL"),
    reason="Requires the optional Playwright dependencies and installed Chromium channel",
)
def test_browser_prepares_two_pages_without_sending_application():
    playwright = pytest.importorskip("playwright.sync_api")
    visits = []
    redirect_contact = False
    deny_contact = False
    pages = {
        "/contact": """<form data-controlled-ats method="post" action="/submit">
          <label>Name <input name="name" required></label>
          <label>Email <input name="email" type="email" required></label>
          <button type="submit">Submit</button></form>""",
        "/documents": """<form data-controlled-ats method="post" action="/submit">
          <label>Résumé <input type="file" name="resume" required></label>
          <label>What skills do you have?
          <textarea name="skills" maxlength="30" required></textarea>
          </label><label id="old">Previous location
          <input name="previous_location" required></label>
          <label>Delivery preference <select name="preference" required
            onchange="document.querySelector('#detail').hidden = this.value !== 'remote';
              document.querySelector('#old').hidden = this.value === 'remote';
              document.querySelector('textarea').maxLength = 40">
            <option value="">Choose</option><option value="remote">Remote</option>
          </select></label><label id="detail" hidden>Available date
            <input type="date" name="available_date" required></label>
          <label>Legal declaration <input type="checkbox" name="attest" required></label>
          <button type="submit">Submit</button></form>""",
    }

    class Portal(BaseHTTPRequestHandler):
        def do_GET(self):
            visits.append(self.path)
            if self.path == "/contact" and deny_contact:
                self.send_error(401)
                return
            if self.path == "/contact" and redirect_contact:
                self.send_response(302)
                self.send_header("Location", "/unapproved")
                self.end_headers()
                return
            payload = pages.get(self.path, "").encode()
            self.send_response(200 if payload else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(payload)

        def do_POST(self):
            visits.append(self.path)
            self.send_error(500)

    with ThreadingHTTPServer(("127.0.0.1", 0), Portal) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            adapter = ControlledATS(f"http://127.0.0.1:{server.server_port}")
            with playwright.sync_playwright() as session:
                browser = session.chromium.launch(
                    channel=os.environ["CAREER_AGENT_BROWSER_TEST_CHANNEL"],
                )
                output = BytesIO()
                writer = PdfWriter()
                writer.add_blank_page(612, 792)
                writer.write(output)
                pdf = output.getvalue()
                digest = sha256(pdf).hexdigest()
                prepared = adapter.prepare(
                    browser, {"name": "Synthetic Owner", "email": "owner@example.invalid",
                              "skills": "Verified SQL.", "preference": "remote",
                              "previous_location": "Synthetic office",
                              "available_date": "2026-11-30"}, pdf, digest,
                )
                assert prepared.fields["skills"] == "Verified SQL."
                assert prepared.fields["email"] == "owner@example.invalid"
                assert prepared.upload_fingerprint == digest
                assert prepared.fields["available_date"] == "2026-11-30"
                assert "previous_location" not in prepared.fields
                skills = next(field for field in prepared.schema if field["name"] == "skills")
                assert skills["max_length"] == 40
                assert prepared.unresolved == ("attest",)
                assert visits == ["/contact", "/documents"]
                pages["/contact"] += '<div data-controlled-challenge>Verify your identity</div>'
                with pytest.raises(FormChallenge):
                    adapter.prepare(browser, {}, pdf, digest)
                assert visits[-1] == "/contact" and len(visits) == 3
                redirect_contact = True
                with pytest.raises((ValueError, playwright.Error)):
                    adapter.prepare(browser, {}, pdf, digest)
                assert visits == ["/contact", "/documents", "/contact", "/contact"]
                deny_contact = True
                with pytest.raises(FormChallenge):
                    adapter.prepare(browser, {}, pdf, digest)
                assert visits[-1] == "/contact" and len(visits) == 5
                browser.close()
        finally:
            server.shutdown()
            thread.join()
