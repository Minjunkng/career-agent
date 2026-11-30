"""Loopback ATS for the synthetic worker demo and integration tests."""

import argparse
import json
import sqlite3
from contextlib import closing
from email import policy
from email.parser import BytesParser
from uuid import UUID

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse

from career_agent.controlled_demo import SCREENING_ANSWER, SCREENING_QUESTION

MAX_REQUEST = 1_030_000


def create_portal(receipt_path=None):
    portal = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    receipts = {}
    if receipt_path is not None:
        with closing(sqlite3.connect(receipt_path)) as database, database:
            database.execute("CREATE TABLE IF NOT EXISTS receipts (intent TEXT PRIMARY KEY, "
                             "payload TEXT NOT NULL)")

    def save_receipt(intent, receipt):
        if receipt_path is None:
            if intent in receipts:
                return False
            receipts[intent] = receipt
            return True
        with closing(sqlite3.connect(receipt_path)) as database, database:
            result = database.execute("INSERT OR IGNORE INTO receipts VALUES (?, ?)",
                                      (intent, json.dumps(receipt)))
            return result.rowcount == 1

    def find_receipt(intent):
        if receipt_path is None:
            return receipts.get(intent)
        with closing(sqlite3.connect(receipt_path)) as database:
            row = database.execute("SELECT payload FROM receipts WHERE intent = ?",
                                   (intent,)).fetchone()
        return json.loads(row[0]) if row else None

    @portal.get("/contact", response_class=HTMLResponse)
    def contact():
        return ('<form data-controlled-ats><label>Name <input name="name" required></label>'
                '<label>Email <input name="email" type="email" required></label></form>')

    @portal.get("/documents", response_class=HTMLResponse)
    def documents():
        return ('<form data-controlled-ats><label>Résumé '
                '<input name="resume" type="file" required></label>'
                f'<label>{SCREENING_QUESTION} '
                '<textarea name="tools" maxlength="100" required></textarea></label></form>')

    @portal.post("/submit")
    async def submit(request: Request):
        content_type = request.headers.get("content-type", "")
        if not content_type.startswith("multipart/form-data;"):
            raise HTTPException(415, "Expected a local multipart form")
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > MAX_REQUEST:
                raise HTTPException(413, "The synthetic package exceeded the size limit")
        message = BytesParser(policy=policy.default).parsebytes(
            f"Content-Type: {content_type}\r\n\r\n".encode() + data,
        )
        parts = {part.get_param("name", header="content-disposition"): part.get_payload(decode=True)
                 for part in message.iter_parts()}
        try:
            intent = str(UUID(parts["intent"].decode()))
            snapshot_hash = parts["snapshot_hash"].decode()
            valid = (len(bytes.fromhex(snapshot_hash)) == 32 and len(snapshot_hash) == 64
                     and parts["resume"].startswith(b"%PDF-")
                     and json.loads(parts["fields"]) == {
                         "name": "Synthetic Owner", "email": "owner@example.invalid",
                         "tools": SCREENING_ANSWER,
                     })
        except (AttributeError, KeyError, TypeError, ValueError):
            valid = False
        if not valid:
            raise HTTPException(422, "The synthetic package did not pass validation")
        receipt = {"intent": intent, "snapshot_hash": snapshot_hash,
                   "reference": "demo-" + intent}
        if not save_receipt(intent, receipt):
            raise HTTPException(409, "The local portal has already recorded this intent")
        return receipt

    @portal.get("/receipts/{intent}")
    def read_receipt(intent: UUID):
        receipt = find_receipt(str(intent))
        if receipt is None:
            raise HTTPException(404, "No local receipt")
        return receipt

    return portal


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Serve the synthetic loopback ATS")
    parser.add_argument("--port", type=int, default=3210)
    args = parser.parse_args()
    uvicorn.run(create_portal(), host="127.0.0.1", port=args.port)
