from base64 import b64encode
from hashlib import sha256
from io import BytesIO
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from career_agent.demo import FakeProvider
from career_agent.main import create_app
from career_agent.settings import Settings

TOKEN = "local-test-owner-token-with-over-32-chars"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


def test_owner_career_bank_persists_and_requires_explicit_verification(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'bank.db').as_posix()}")
    settings = Settings("live_dry_run", TOKEN)
    client = TestClient(create_app(FakeProvider(), settings), headers=HEADERS)
    assert client.get("/ready").status_code == 503
    command.upgrade(Config("alembic.ini"), "head")
    assert client.get("/ready").json() == {"status": "ready"}
    assert client.get("/demo/assessment").status_code == 404
    assert client.get("/api/profile", headers={"Authorization": "Bearer wrong"}).status_code == 401
    profile = {"name": "Synthetic Owner", "target_roles": ["Analyst"]}
    assert client.put("/api/profile?revision=0", json=profile).status_code == 200
    assert client.put("/api/profile?revision=0", json=profile).status_code == 409

    fact = {
        "kind": "experience", "title": "Analyst", "text": "Validated inventory.",
        "provenance": "Synthetic work log",
    }
    draft = client.post("/api/imports/records", json={"records": [fact]}).json()[0]
    assert draft["state"] == "draft"
    assert client.post("/api/experience", json=fact).status_code == 409
    path = f"/api/experience/{draft['id']}"
    reviewed = client.post(path + "/verify?revision=1").json()
    assert reviewed["state"] == "verified" and reviewed["revision"] == 2
    restarted = TestClient(create_app(FakeProvider(), settings), headers=HEADERS)
    assert restarted.get("/api/experience").json() == [reviewed]
    saved_profile = restarted.get("/api/profile")
    assert saved_profile.headers["Cache-Control"] == "no-store"
    assert saved_profile.json()["profile"]["name"] == "Synthetic Owner"
    assert restarted.put(path + "?revision=1", json=fact).status_code == 409
    edited = restarted.put(path + "?revision=2", json={**fact, "text": "Corrected."}).json()
    assert edited["state"] == "draft"


def test_unsupported_live_submission_mode_fails_closed(monkeypatch):
    monkeypatch.setenv("CAREER_AGENT_MODE", "live_enabled")
    monkeypatch.setenv("CAREER_AGENT_OWNER_TOKEN", TOKEN)
    try:
        Settings.from_environment()
    except ValueError as error:
        assert "authorized adapter" in str(error)
    else:
        raise AssertionError("Live submission mode must reject this configuration")



def test_pdf_import_extracts_text_only_as_drafts(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'resume.db').as_posix()}")
    command.upgrade(Config("alembic.ini"), "head")
    client = TestClient(create_app(FakeProvider(), Settings("demo", TOKEN)), headers=HEADERS)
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
    text.set_data(b"BT /F1 14 Tf 40 440 Td (Verified inventory records.) Tj ET")
    page.replace_contents(text)
    output = BytesIO()
    writer.write(output)
    response = client.post("/api/imports/resume-pdf", json={
        "encoded": b64encode(output.getvalue()).decode(),
    })
    assert response.status_code == 201
    [record] = response.json()
    assert record["state"] == "draft" and record["text"] == "Verified inventory records."
    [batch] = client.get("/api/imports/batches").json()
    current = client.get("/api/imports/batches/" + batch["id"]).json()
    assert current["source_hash"] == sha256(output.getvalue()).hexdigest()
    assert current["entries"][0]["source"]["page"] == 1
    assert client.post("/api/imports/resume-pdf", json={"encoded": "bad"}).status_code == 422


def test_import_review_preserves_original_and_applies_decisions_atomically(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'import-review.db').as_posix()}")
    config = Config("alembic.ini")
    command.upgrade(config, "0007_application_attempts")
    apps = Settings("demo", TOKEN)
    client = TestClient(create_app(FakeProvider(), apps), headers=HEADERS)
    old = client.post("/api/experience", json={
        "kind": "experience", "title": "Existing", "text": "Prior draft", "provenance": "Owner",
    }).json()
    command.upgrade(config, "head")
    assert client.get("/api/experience").json() == [old]
    payload = {"text": "  Original line  \n\nOther line."}
    added = client.post("/api/imports/resume-text", json=payload)
    assert added.status_code == 201
    first, second = added.json()
    assert client.post("/api/imports/resume-text", json=payload).status_code == 409
    denied = client.get("/api/imports/batches", headers={"Authorization": "Bearer wrong"})
    assert denied.status_code == 401
    [batch] = client.get("/api/imports/batches").json()
    path = "/api/imports/batches/" + batch["id"]
    edited = client.put("/api/experience/" + second["id"] + "?revision=1", json={
        "kind": "experience", "title": second["title"], "text": "Corrected.",
        "provenance": second["provenance"],
    })
    assert edited.status_code == 200
    changes = [
        {"record_id": first["id"], "revision": 1, "action": "verify"},
        {"record_id": second["id"], "revision": 1, "action": "retire"},
    ]
    assert client.post(path + "/review", json={"decisions": changes}).status_code == 409
    detail = client.get(path)
    assert detail.headers["Cache-Control"] == "no-store"
    original, corrected = detail.json()["entries"]
    assert original["source"]["text"] == "  Original line  "
    assert original["record"]["state"] == "draft"
    assert corrected["source"]["line"] == 3 and corrected["source"]["text"] == "Other line."
    assert corrected["record"]["text"] == "Corrected."
    changes[1]["revision"] = 2
    reviewed = client.post(path + "/review", json={"decisions": changes}).json()
    assert [row["state"] for row in reviewed] == ["verified", "retired"]
    restarted = TestClient(create_app(FakeProvider(), apps), headers=HEADERS)
    assert restarted.get(path).json()["entries"][1]["record"]["state"] == "retired"


def test_grouped_resume_import_keeps_original_heading_and_flags_duplicate(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'grouped.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    client = TestClient(create_app(FakeProvider(), Settings("demo", TOKEN)), headers=HEADERS)
    original = client.post("/api/experience", json={
        "kind": "experience", "title": "Inventory Analyst", "organization": "Example Labs",
        "text": "Created inventory reports.", "provenance": "Synthetic owner entry",
    }).json()
    added = client.post("/api/imports/resume-text", json={
        "text": "Experience:\nInventory Analyst | Example Labs\n  Created inventory reports."
                "\n\nSkills\nSQL"
    })
    assert added.status_code == 201
    _, experience, skill = added.json()
    assert experience["organization"] == "Example Labs" and experience["state"] == "draft"
    assert skill["kind"] == "skill" and skill["organization"] is None
    [batch] = client.get("/api/imports/batches").json()
    _, grouped, _ = client.get("/api/imports/batches/" + batch["id"]).json()["entries"]
    assert grouped["source"]["heading"]["text"] == "Experience:"
    assert grouped["source"]["text"] == "  Created inventory reports."
    assert grouped["suggestions"] == [{
        "kind": "duplicate", "id": original["id"], "title": "Inventory Analyst",
    }]


def test_latex_import_preserves_source_and_rejects_unsupported_body_commands(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'latex.db').as_posix()}")
    command.upgrade(Config("alembic.ini"), "head")
    client = TestClient(create_app(FakeProvider(), Settings("demo", TOKEN)), headers=HEADERS)
    source = "\n".join([
        r"\documentclass{article}", r"\begin{document}", r"\section*{Skills}",
        r"\textbf{SQL} \& reporting", r"\end{document}",
    ])
    path = "/api/imports/resume-latex"
    rejected = source.replace(r"\textbf{SQL}", r"\input{local-file}")
    assert client.post(path, json={"text": rejected}).status_code == 422
    imported = client.post(path, json={"text": source})
    assert imported.status_code == 201
    assert imported.json()[0]["text"] == "SQL & reporting"
    [batch] = client.get("/api/imports/batches").json()
    [entry] = client.get("/api/imports/batches/" + batch["id"]).json()["entries"]
    assert entry["source"]["latex_source"] == r"\textbf{SQL} \& reporting"
    assert entry["record"]["state"] == "draft" and entry["record"]["kind"] == "skill"


def test_portable_profile_restore_checks_explicit_revision(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'portable.db').as_posix()}")
    command.upgrade(Config("alembic.ini"), "head")
    client = TestClient(create_app(FakeProvider(), Settings("demo", TOKEN)), headers=HEADERS)
    data = {"records": [], "profile_revision": 0, "profile": {
        "name": "Synthetic Owner", "phone": "+1 555 0100",
        "portfolio_url": "https://portfolio.example",
    }}
    assert client.post("/api/imports/records", json=data).status_code == 201
    assert client.post("/api/imports/records", json=data).status_code == 409
    saved = client.get("/api/profile").json()
    assert saved["revision"] == 1
    assert saved["profile"]["portfolio_url"] == "https://portfolio.example"


def test_pdf_preview_preserves_column_provenance_without_persisting(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'pdf-preview.db').as_posix()}")
    command.upgrade(Config("alembic.ini"), "head")
    client = TestClient(create_app(FakeProvider(), Settings("demo", TOKEN)), headers=HEADERS)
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
    text.set_data(b"\n".join([
        b"BT /F1 12 Tf 310 420 Td (Skills) Tj ET",
        b"BT /F1 12 Tf 30 420 Td (Experience) Tj ET",
        b"BT /F1 12 Tf 310 400 Td (SQL reporting) Tj ET",
        b"BT /F1 12 Tf 30 400 Td (Checked stock.) Tj ET",
    ]))
    page.replace_contents(text)
    data = BytesIO()
    writer.write(data)
    payload = {"encoded": b64encode(data.getvalue()).decode(), "reading_order": "columns"}
    path = "/api/imports/resume-pdf"
    response = client.post(path + "/preview", json=payload)
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "no-store"
    assert client.get("/api/imports/batches").json() == []
    assert client.get("/api/experience").json() == []
    entries = response.json()
    assert [(row["record"]["kind"], row["source"]["column"]) for row in entries] == [
        ("experience", 1), ("skill", 2),
    ]
    saved = client.post(path, json=payload)
    assert saved.status_code == 201
    assert [(row["kind"], row["text"].strip(), row["state"]) for row in saved.json()] == [
        ("experience", "Checked stock.", "draft"), ("skill", "SQL reporting", "draft"),
    ]


def test_structured_import_remaps_exported_evidence_links(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'roundtrip.db').as_posix()}")
    command.upgrade(Config("alembic.ini"), "head")
    client = TestClient(create_app(FakeProvider(), Settings("demo", TOKEN)), headers=HEADERS)
    linked = str(uuid4())
    claims = [
        {"kind": "bullet", "title": "Approved wording", "text": "Reviewed stock levels.",
         "provenance": "Export", "evidence_ids": [linked]},
        {"kind": "experience", "title": "Inventory audit", "text": "Reviewed stock levels.",
         "provenance": "Export"},
    ]
    bad = client.post("/api/imports/records", json={"records": claims, "source_ids": [None, None]})
    assert bad.status_code == 422 and client.get("/api/imports/batches").json() == []
    response = client.post("/api/imports/records", json={
        "records": claims, "source_ids": [str(uuid4()), linked],
    })
    assert response.status_code == 201
    bullet, source = response.json()
    assert bullet["evidence_ids"] == [source["id"]] and source["id"] != linked
    [batch] = client.get("/api/imports/batches").json()
    reviewed = client.post("/api/imports/batches/" + batch["id"] + "/review", json={
        "decisions": [{"record_id": row["id"], "revision": 1, "action": "verify"}
                      for row in (bullet, source)],
    })
    assert reviewed.status_code == 200
    assert all(row["state"] == "verified" for row in reviewed.json())
