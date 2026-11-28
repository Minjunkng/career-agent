"""Browser preparation and receipt handling for the controlled ATS."""

import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from urllib.parse import urlsplit
from uuid import UUID

import httpx


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    kind: str
    required: bool
    max_length: int | None


@dataclass(frozen=True)
class PreparedForm:
    fingerprint: str
    fields: dict[str, str]
    upload_fingerprint: str
    unresolved: tuple[str, ...]


class ControlledATS:
    """Prepare the two known fixture pages and keep all changes in the browser."""

    def __init__(self, origin: str):
        url = urlsplit(origin)
        if (url.scheme != "http" or url.hostname != "127.0.0.1" or not url.port
                or url.netloc != f"127.0.0.1:{url.port}" or url.path or url.query or url.fragment):
            raise ValueError("The controlled adapter requires a loopback HTTP origin and port")
        self.origin = origin

    def verify(self, browser, frozen, pdf):
        if frozen["job_url"] != self.origin + "/contact":
            return False
        expected = frozen["form"]
        replay = self.prepare(browser, expected["fields"], pdf, frozen["pdf_sha256"])
        return (not replay.unresolved and replay.fingerprint == expected["fingerprint"]
                and replay.fields == expected["fields"]
                and replay.upload_fingerprint == expected["upload_fingerprint"])

    def submit(self, intent, frozen, pdf):
        if frozen["job_url"] != self.origin + "/contact":
            raise ValueError("The controlled submission target changed")
        with httpx.Client(timeout=8, trust_env=False, follow_redirects=False) as client:
            response = client.post(
                self.origin + "/submit",
                data={
                    "intent": intent, "snapshot_hash": frozen["hash"],
                    "fields": json.dumps(frozen["form"]["fields"], sort_keys=True),
                },
                files={"resume": ("resume.pdf", pdf, "application/pdf")},
            )
            response.raise_for_status()
            return response.json()

    def reconcile(self, intent, frozen):
        if frozen["job_url"] != self.origin + "/contact":
            return None
        with httpx.Client(timeout=5, trust_env=False, follow_redirects=False) as client:
            response = client.get(self.origin + "/receipts/" + str(UUID(intent)))
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return response.json()

    def prepare(self, browser, values, pdf: bytes, expected_pdf_hash: str):
        digest = sha256(pdf).hexdigest()
        if digest != expected_pdf_hash or not pdf.startswith(b"%PDF-") or len(pdf) > 1_000_000:
            raise ValueError("The planned upload is invalid")
        pages = {self.origin + "/contact", self.origin + "/documents"}
        context = browser.new_context(accept_downloads=False, service_workers="block")
        try:
            context.route("**/*", lambda route: route.continue_() if (
                route.request.method == "GET" and route.request.url in pages
            ) else route.abort())
            page = context.new_page()
            page.set_default_timeout(3000)
            observed = []
            resolved = {}
            blockers = []
            uploaded = False
            for path in ("/contact", "/documents"):
                response = page.goto(self.origin + path, timeout=3000)
                if not response or not response.ok or page.url != self.origin + path:
                    raise ValueError("The controlled form page was not available")
                form = page.locator("form[data-controlled-ats]")
                if form.count() != 1:
                    raise ValueError("Unexpected form or authentication challenge")
                controls = form.locator("input, textarea, select")
                if controls.count() > 40:
                    raise ValueError("Too many form fields")
                for control in controls.all():
                    raw = control.evaluate("""el => ({
                        name: el.name,
                        label: Array.from(el.labels ?? [], l => l.innerText).join(' '),
                        kind: el.type, required: el.required,
                        max_length: el.maxLength > 0 ? el.maxLength : null
                    })""")
                    field = Field(**raw)
                    if not field.name or field.name in {item.name for item in observed}:
                        raise ValueError("Invalid or duplicate form field")
                    observed.append(field)
                    if field.kind == "file" and field.name == "resume":
                        control.set_input_files({
                            "name": "resume.pdf", "mimeType": "application/pdf", "buffer": pdf,
                        })
                        if control.evaluate("el => el.files.length") != 1:
                            raise ValueError("The browser did not stage the upload")
                        uploaded = True
                        continue
                    value = values.get(field.name)
                    if value and field.kind in {"text", "email", "tel", "textarea"} and (
                        field.max_length is None or len(value) <= field.max_length
                    ):
                        control.fill(value)
                        if control.input_value() == value and control.evaluate(
                            "el => el.validity.valid",
                        ):
                            resolved[field.name] = value
                            continue
                    if field.required:
                        blockers.append(field.name)
            if not uploaded:
                blockers.append("resume")
            schema = json.dumps([asdict(item) for item in observed], sort_keys=True)
            return PreparedForm(
                sha256(schema.encode()).hexdigest(), resolved, digest if uploaded else "",
                tuple(blockers),
            )
        finally:
            context.close()
