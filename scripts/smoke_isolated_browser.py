"""Exercise the controlled browser in a credential-free, networkless container."""

import os
from hashlib import sha256
from io import BytesIO
from threading import Thread
from time import monotonic, sleep

import uvicorn
from playwright.sync_api import sync_playwright
from pypdf import PdfWriter

from career_agent.browser import ControlledATS
from career_agent.controlled_demo import SCREENING_ANSWER
from career_agent.demo_portal import create_portal


def main():
    origin = "http://127.0.0.1:3210"
    server = uvicorn.Server(uvicorn.Config(create_portal(), host="127.0.0.1", port=3210))
    portal = Thread(target=server.run, daemon=True)
    portal.start()
    try:
        deadline = monotonic() + 5
        while not server.started:
            if monotonic() >= deadline or not portal.is_alive():
                raise RuntimeError("The synthetic portal did not start")
            sleep(0.05)
        output = BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(612, 792)
        writer.write(output)
        pdf = output.getvalue()
        fields = {"name": "Synthetic Owner", "email": "owner@example.invalid",
                  "tools": SCREENING_ANSWER}
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                channel=os.getenv("CAREER_AGENT_BROWSER_TEST_CHANNEL"),
            )
            try:
                prepared = ControlledATS(origin).prepare(browser, fields, pdf,
                                                        sha256(pdf).hexdigest())
                if prepared.fields != fields or prepared.unresolved:
                    raise RuntimeError("Synthetic form preparation failed")
            finally:
                browser.close()
    finally:
        server.should_exit = True
        portal.join(timeout=5)
    print("Controlled browser staged the synthetic form and PDF.")


if __name__ == "__main__":
    main()
