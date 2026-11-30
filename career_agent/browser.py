"""Browser preparation and receipt handling for the controlled ATS."""

import json
from dataclasses import asdict, dataclass
from datetime import date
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
    options: list[str]
    accept: str


@dataclass(frozen=True)
class PreparedForm:
    fingerprint: str
    fields: dict[str, str]
    upload_fingerprint: str
    unresolved: tuple[str, ...]


def valid_date(value):
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


class ControlledATS:
    """Prepare the two known fixture pages and keep all changes in the browser."""

    def __init__(self, origin: str):
        url = urlsplit(origin)
        if (url.scheme != "http" or url.hostname != "127.0.0.1" or not url.port
                or url.netloc != f"127.0.0.1:{url.port}" or url.path or url.query or url.fragment):
            raise ValueError("The controlled adapter requires a loopback HTTP origin and port")
        self.origin = origin

    def accepts(self, target):
        return target == self.origin + "/contact"

    def verify(self, browser, frozen, pdf):
        if not self.accepts(frozen["job_url"]):
            return False
        expected = frozen["form"]
        replay = self.prepare(browser, expected["fields"], pdf, frozen["pdf_sha256"])
        return (not replay.unresolved and replay.fingerprint == expected["fingerprint"]
                and replay.fields == expected["fields"]
                and replay.upload_fingerprint == expected["upload_fingerprint"])

    def submit(self, intent, frozen, pdf):
        if not self.accepts(frozen["job_url"]):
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
        if not self.accepts(frozen["job_url"]):
            return None
        with httpx.Client(timeout=5, trust_env=False, follow_redirects=False) as client:
            response = client.get(self.origin + "/receipts/" + str(UUID(intent)))
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return response.json()

    def prepare(self, browser, values, pdf: bytes, expected_pdf_hash: str, *, answer=None):
        digest = sha256(pdf).hexdigest()
        if digest != expected_pdf_hash or not pdf.startswith(b"%PDF-") or len(pdf) > 1_000_000:
            raise ValueError("The planned upload is invalid")
        pages = {self.origin + "/contact", self.origin + "/documents"}
        context = browser.new_context(accept_downloads=False, service_workers="block")
        try:
            def serve_allowed(route):
                if route.request.method != "GET" or route.request.url not in pages:
                    route.abort()
                    return
                response = route.fetch(max_redirects=0, timeout=3000)
                try:
                    if response.ok:
                        route.fulfill(response=response)
                    else:
                        route.abort()
                finally:
                    response.dispose()

            context.route("**/*", serve_allowed)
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
                seen = set()
                while True:
                    if controls.count() > 40:
                        raise ValueError("Too many form fields")
                    active = [control for control in controls.all()
                              if control.is_visible() and control.is_enabled()]
                    names = [control.get_attribute("name") for control in active]
                    if not all(names) or len(names) != len(set(names)):
                        raise ValueError("Invalid or duplicate form field")
                    control = next((item for name, item in zip(names, active, strict=True)
                                    if name not in seen), None)
                    if control is None:
                        break
                    raw = control.evaluate("""el => ({
                        name: el.name,
                        label: Array.from(el.labels ?? [], l => l.innerText).join(' '),
                        kind: el.type, required: el.required,
                        max_length: el.maxLength >= 0 ? el.maxLength : null,
                        options: Array.from(el.options ?? [])
                            .filter(o => !o.disabled && !o.parentElement?.disabled)
                            .map(o => o.value),
                        accept: el.accept ?? ''
                    })""")
                    field = Field(**raw)
                    if field.name in {item.name for item in observed}:
                        raise ValueError("Invalid or duplicate form field")
                    seen.add(field.name)
                    observed.append(field)
                    if field.kind == "file" and field.name == "resume":
                        accepted = {item.strip().lower() for item in field.accept.split(",")}
                        if field.accept and not accepted & {".pdf", "application/pdf", "*/*"}:
                            blockers.append(field.name)
                            continue
                        control.set_input_files({
                            "name": "resume.pdf", "mimeType": "application/pdf", "buffer": pdf,
                        })
                        staged = control.evaluate("""async el => {
                            if (el.files.length !== 1) return '';
                            const bytes = await el.files[0].arrayBuffer();
                            const hash = await crypto.subtle.digest('SHA-256', bytes);
                            return Array.from(new Uint8Array(hash), n =>
                                n.toString(16).padStart(2, '0')).join('');
                        }""")
                        if staged != digest:
                            raise ValueError("The browser did not stage the upload")
                        uploaded = True
                        continue
                    text_field = field.kind in {"text", "email", "tel", "textarea", "date"}
                    select_field = field.kind == "select-one"
                    value = values.get(field.name)
                    if (value is None and answer and field.required and field.label
                            and (text_field or select_field)):
                        value = answer(field)
                    if value and (field.max_length is None or len(value) <= field.max_length):
                        if text_field and (field.kind != "date" or valid_date(value)):
                            control.fill(value)
                        elif select_field and value in field.options:
                            control.select_option(value)
                        if control.input_value() == value and control.evaluate(
                            "el => el.validity.valid",
                        ) and (text_field or select_field):
                            resolved[field.name] = value
                            continue
                    if field.required:
                        blockers.append(field.name)
            if not uploaded and "resume" not in blockers:
                blockers.append("resume")
            schema = json.dumps([asdict(item) for item in observed], sort_keys=True)
            return PreparedForm(
                sha256(schema.encode()).hexdigest(), resolved, digest if uploaded else "",
                tuple(blockers),
            )
        finally:
            context.close()
