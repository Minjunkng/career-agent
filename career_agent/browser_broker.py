"""Worker-side client for the isolated controlled browser."""

import json
from base64 import b64encode
from dataclasses import asdict

from career_agent.browser import ControlledATS, Field, FormChallenge, PreparedForm


def field_key(field):
    return json.dumps(asdict(field), sort_keys=True, separators=(",", ":"))


class IsolatedATS(ControlledATS):
    def __init__(self, origin, client):
        super().__init__(origin)
        self.client = client

    def request(self, route, body):
        response = self.client.post(route, json=body)
        if route == "/prepare" and response.status_code == 409:
            raise FormChallenge("The controlled portal requires owner interaction")
        if response.status_code == 422:
            raise ValueError("The isolated browser rejected the controlled package")
        response.raise_for_status()
        return response.json()

    def prepare(self, browser, values, pdf, expected_pdf_hash, *, answer=None):
        planned = {}
        previous = {}
        body = {"fields": values, "pdf": b64encode(pdf).decode(), "pdf_hash": expected_pdf_hash}
        for _ in range(4):
            result = self.request("/prepare", {**body, "answers": planned})
            payload = result["form"]
            form = PreparedForm(**{
                **payload, "unresolved": tuple(payload["unresolved"]),
                "schema": tuple(payload.get("schema", ())),
            })
            if not form.unresolved or not answer:
                return form
            for raw in result["questions"]:
                field = Field(**raw)
                key = field_key(field)
                if key not in previous:
                    previous[key] = answer(field)
                if previous[key] is not None:
                    planned[key] = previous[key]
            if planned == body.get("answers", {}):
                break
            body["answers"] = planned.copy()
        return form

    def submit(self, intent, frozen, pdf):
        if not self.accepts(frozen["job_url"]):
            raise ValueError("The controlled submission target changed")
        return self.request("/submit", {
            "intent": intent, "snapshot_hash": frozen["hash"], "fields": frozen["form"]["fields"],
            "pdf": b64encode(pdf).decode(),
        })

    def reconcile(self, intent, frozen):
        if not self.accepts(frozen["job_url"]):
            return None
        return self.request("/receipt", {"intent": intent})
