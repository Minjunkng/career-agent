import os
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from threading import Thread

import pytest
from pypdf import PdfWriter

from career_agent.browser import ControlledATS


def test_controlled_adapter_rejects_external_and_noncanonical_origins():
    for origin in ("https://example.com:443", "http://localhost:4000", "http://127.0.0.1:4000/x"):
        with pytest.raises(ValueError, match="loopback"):
            ControlledATS(origin)


@pytest.mark.skipif(
    not os.getenv("CAREER_AGENT_BROWSER_TEST_CHANNEL"),
    reason="Requires the optional Playwright dependencies and installed Chromium channel",
)
def test_browser_prepares_two_pages_without_sending_application():
    playwright = pytest.importorskip("playwright.sync_api")
    visits = []
    pages = {
        "/contact": """<form data-controlled-ats method="post" action="/submit">
          <label>Name <input name="name" required></label>
          <label>Email <input name="email" type="email" required></label>
          <button type="submit">Submit</button></form>""",
        "/documents": """<form data-controlled-ats method="post" action="/submit">
          <label>Résumé <input type="file" name="resume" required></label>
          <label>What skills do you have?
          <textarea name="skills" maxlength="30" required></textarea>
          </label><label>Legal declaration <input type="checkbox" name="attest" required></label>
          <button type="submit">Submit</button></form>""",
    }

    class Portal(BaseHTTPRequestHandler):
        def do_GET(self):
            visits.append(self.path)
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
                              "skills": "Verified SQL."}, pdf, digest,
                )
                assert prepared.fields["skills"] == "Verified SQL."
                assert prepared.fields["email"] == "owner@example.invalid"
                assert prepared.upload_fingerprint == digest
                assert prepared.unresolved == ("attest",)
                assert visits == ["/contact", "/documents"]
                browser.close()
        finally:
            server.shutdown()
            thread.join()
