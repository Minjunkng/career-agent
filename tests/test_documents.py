import os
from datetime import UTC, datetime
from threading import Thread
from time import monotonic, sleep

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select

from career_agent.demo import FakeProvider
from career_agent.discovery import Source, update_jobs
from career_agent.documents import SpoolCompiler, Tectonic, escaped, generate_once, render_resume
from career_agent.knowledge import Fact, Profile, profile_row, profiles, save_fact
from career_agent.main import create_app
from career_agent.matching import assessments
from career_agent.settings import Settings
from career_agent.storage import database, jobs, transaction
from scripts.tex_compiler import compile_request


def test_latex_escapes_tex_and_preserves_review_text():
    statement = r"100% coverage \input{file} with A&B"
    assert escaped(statement) == r"100\% coverage \textbackslash{}input\{file\} with A\&B"
    source, expected = render_resume(Profile(name="Synthetic Owner"), [{"text": statement}])
    assert r"\input{file}" not in source
    assert expected == ["Synthetic Owner", "Relevant experience", statement]


@pytest.mark.skipif(
    not (os.getenv("CAREER_AGENT_TECTONIC_EXE") and os.getenv("CAREER_AGENT_TECTONIC_CACHE")),
    reason="Requires the pinned Tectonic binary and prewarmed resource cache",
)
def test_local_tectonic_produces_private_versioned_pdf(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'artifacts.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    engine = database(url)
    statement = "Validated inventory records using SQL."
    with transaction(engine) as conn:
        conn.execute(profiles.update().where(profiles.c.id == 1).values(
            data=Profile(name="Synthetic Owner").model_dump(mode="json"),
        ))
        fact = Fact(kind="experience", title="Analyst", text=statement, provenance="Work log",
                    organization="Synthetic Company")
        save_fact(conn, fact, "evidence", 1, "verified", insert=True)
        answer = Fact(kind="answer", title="What tools have you used?", text="SQL.",
                      provenance="Work log", evidence_ids=[], reuse_scope="employer: Sample")
        save_fact(conn, answer, "approved-answer", 1, "verified", insert=True)
        update_jobs(conn, Source(adapter="greenhouse", board="sample", employer="Sample"), {
            "42": {"title": "Analyst", "employer": "Sample", "description": "SQL required"},
        }, datetime.now(UTC))
        job_id = conn.execute(select(jobs.c.id)).scalar_one()
        conn.execute(assessments.insert().values(
            job_id=job_id, job_version=1, profile_revision=profile_row(conn).revision,
            config_key="synthetic-match", data={
                "score": 100, "eligibility": "met", "recorded_at": "2026-11-28",
                "requirements": [{"evidence_ids": ["evidence"]}],
            },
        ))
    compiler = Tectonic(
        os.environ["CAREER_AGENT_TECTONIC_EXE"], os.environ["CAREER_AGENT_TECTONIC_CACHE"],
    )
    assert generate_once(engine, compiler, 80)
    assert not generate_once(engine, compiler, 80)
    token = "synthetic-test-token-at-least-32-characters"
    client = TestClient(create_app(FakeProvider(), Settings("live_dry_run", token)))
    auth = {"Authorization": f"Bearer {token}"}
    resume = client.get(f"/api/jobs/{job_id}/assessment", headers=auth).json()["resume"]
    assert resume["status"] == "ready"
    path = f"/api/jobs/{job_id}/artifacts/{resume['id']}"
    assert client.get(path).status_code == 401
    assert statement in client.get(path + "?pdf=false", headers=auth).text
    pdf = client.get(path, headers=auth)
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF-")
    package = client.post(path + "/materials", headers=auth, json={
        "cover_letter": True,
        "questions": [{"question": "What tools have you used?"}, {"question": "Unknown"}],
    }).json()
    assert package["cover_letter"]["status"] == "draft"
    assert statement in package["cover_letter"]["text"]
    assert package["answers"][0]["value"] == "SQL."
    assert package["answers"][1]["status"] == "held"
    assert package["verified_claims"][0]["evidence_revisions"] == {"evidence": 1}
    with transaction(engine) as conn:
        row = conn.execute(select(jobs.c.data).where(jobs.c.id == job_id)).scalar_one()
        conn.execute(jobs.update().where(jobs.c.id == job_id).values(data={**row, "open": False}))
    assert client.post(path + "/materials", headers=auth, json={}).status_code == 409
    assert client.get(f"/api/jobs/{job_id}/assessment", headers=auth).json()["status"] == "closed"
    compiler.compact = not compiler.compact
    assert not generate_once(engine, compiler, 80)


@pytest.mark.skipif(
    not (os.getenv("CAREER_AGENT_TECTONIC_EXE") and os.getenv("CAREER_AGENT_TECTONIC_CACHE")),
    reason="Requires the pinned Tectonic binary and prewarmed resource cache",
)
def test_compiler_spool_transfers_real_pdf(tmp_path, monkeypatch):
    monkeypatch.setenv("TECTONIC_CACHE_DIR", os.environ["CAREER_AGENT_TECTONIC_CACHE"])
    executable = os.environ["CAREER_AGENT_TECTONIC_EXE"]
    spool = SpoolCompiler(tmp_path)
    spool.compact = True

    def serve_one():
        deadline = monotonic() + 3
        while monotonic() < deadline:
            for source in tmp_path.glob("*.tex"):
                compile_request(source, tmp_path, source.stem, executable)
                return
            sleep(0.05)

    worker = Thread(target=serve_one, daemon=True)
    worker.start()
    try:
        tex, pdf = spool.compile_resume(
            Profile(name="Synthetic Owner"), [{"text": "Validated inventory records using SQL."}],
        )
        assert "[10pt]" in tex
        assert pdf.startswith(b"%PDF-")
    finally:
        worker.join(timeout=25)
