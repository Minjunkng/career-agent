from base64 import b64encode
from io import BytesIO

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
    command.upgrade(Config("alembic.ini"), "head")
    settings = Settings("live_dry_run", TOKEN)
    client = TestClient(create_app(FakeProvider(), settings), headers=HEADERS)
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
    assert restarted.get("/api/profile").json()["profile"]["name"] == "Synthetic Owner"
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
    assert client.post("/api/imports/resume-pdf", json={"encoded": "bad"}).status_code == 422
