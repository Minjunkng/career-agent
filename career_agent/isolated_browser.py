"""Narrow Unix-socket service for the controlled application worker."""

import os
from base64 import b64decode
from dataclasses import asdict
from pathlib import Path
from threading import Lock, Thread
from time import monotonic, sleep
from uuid import UUID

import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from career_agent.browser import ControlledATS, FormChallenge
from career_agent.browser_broker import field_key
from career_agent.demo_portal import create_portal

ORIGIN = "http://127.0.0.1:3210"


class Preparation(BaseModel):
    fields: dict[str, str] = Field(max_length=80)
    answers: dict[str, str] = Field(max_length=80)
    pdf: str = Field(max_length=1_333_340)
    pdf_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class ReceiptRequest(BaseModel):
    intent: UUID


class Submission(ReceiptRequest):
    snapshot_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    fields: dict[str, str] = Field(max_length=80)
    pdf: str = Field(max_length=1_333_340)


def create_broker(adapter, browser_channel=None):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, max_body_size=2_000_000)
    browser_slot = Lock()
    frozen = {"job_url": adapter.origin + "/contact"}

    @app.get("/health")
    def health():
        return {"status": "ready"}

    @app.post("/prepare")
    def prepare(package: Preparation):
        from playwright.sync_api import sync_playwright

        questions = []

        def answer(field):
            questions.append(asdict(field))
            return package.answers.get(field_key(field))

        if not browser_slot.acquire(blocking=False):
            raise HTTPException(503, "The isolated browser is busy")
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel=browser_channel, timeout=7000)
                try:
                    result = adapter.prepare(browser, package.fields, b64decode(
                        package.pdf, validate=True,
                    ), package.pdf_hash, answer=answer)
                finally:
                    browser.close()
        except FormChallenge:
            raise HTTPException(409, "Controlled portal requires owner interaction") from None
        except ValueError:
            raise HTTPException(422, "Invalid controlled form or upload") from None
        finally:
            browser_slot.release()
        return {"form": asdict(result), "questions": questions}

    @app.post("/submit")
    def submit(package: Submission):
        return adapter.submit(str(package.intent), {
            **frozen, "hash": package.snapshot_hash, "form": {"fields": package.fields},
        }, b64decode(package.pdf, validate=True))

    @app.post("/receipt")
    def receipt(package: ReceiptRequest):
        return adapter.reconcile(str(package.intent), frozen)

    return app


def main():
    socket_path = os.environ["CAREER_AGENT_CONTROLLED_BROWSER_SOCKET"]
    os.umask(0o007)
    receipt_path = Path(socket_path).with_name("synthetic-receipts.sqlite")
    portal = uvicorn.Server(uvicorn.Config(create_portal(receipt_path), host="127.0.0.1",
                                          port=3210, access_log=False))
    thread = Thread(target=portal.run, daemon=True)
    thread.start()
    try:
        deadline = monotonic() + 5
        while not portal.started:
            if monotonic() >= deadline or not thread.is_alive():
                raise RuntimeError("The isolated demo portal failed to start")
            sleep(0.05)
        uvicorn.run(create_broker(ControlledATS(ORIGIN)), uds=socket_path,
                    access_log=False, limit_concurrency=8)
    finally:
        portal.should_exit = True
        thread.join(timeout=5)


if __name__ == "__main__":
    main()
