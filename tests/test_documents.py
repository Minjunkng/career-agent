import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from threading import Thread
from time import monotonic, sleep
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select

from career_agent import career_pages
from career_agent.discovery import Source, poll_once, update_jobs
from career_agent.documents import (
    SpoolCompiler,
    Tectonic,
    artifacts,
    escaped,
    generate_once,
    relevant_claims,
    render_resume,
)
from career_agent.knowledge import Fact, Profile, profile_row, profiles, save_fact
from career_agent.local_matching import LocalMatchProvider
from career_agent.main import create_app
from career_agent.matching import assessments
from career_agent.review import claim_one, stage_manual_once
from career_agent.settings import Settings
from career_agent.storage import database, jobs, transaction
from scripts.tex_compiler import compile_request


def test_latex_escapes_tex_and_preserves_review_text():
    statement = r"100% coverage \input{file} with A&B"
    assert escaped(statement) == r"100\% coverage \textbackslash{}input\{file\} with A\&B"
    source, expected = render_resume(Profile(name="Synthetic Owner"), [{"text": statement}])
    assert r"\input{file}" not in source
    assert expected == ["Synthetic Owner", "Relevant experience", statement]


def test_custom_style_uses_bounded_directives_and_preserves_claims():
    style = r"\documentclass[12pt]{article}" + "\n" + r"\setlength{\parskip}{4pt}"
    profile = Profile(name="Synthetic Owner", resume_style_source=style)
    tex, expected = render_resume(profile, [{"text": "Created SQL reports."}])
    assert style in tex and expected[-1] == "Created SQL reports."
    with pytest.raises(ValueError, match="Unsupported template command"):
        Profile(name="Synthetic Owner", resume_style_source=r"\input{any-file}")


def test_template_placeholders_control_section_order_without_omitting_claims():
    source = "\n".join([r"\documentclass[12pt]{article}", r"\begin{document}",
                        "{{contact}}", "{{skill}}", "{{experience}}", r"\end{document}"])
    profile = Profile(name="Synthetic Owner", resume_style_source=source)
    _, lines = render_resume(profile, [
        {"kind": "experience", "text": "Created a report."},
        {"kind": "skill", "text": "Used SQL."},
        {"kind": "education", "text": "Completed training."},
    ])
    assert lines == ["Synthetic Owner", "Skills", "Used SQL.", "Experience",
                     "Created a report.", "Education", "Completed training."]


def test_approved_bullet_variants_only_apply_to_their_role():
    source = SimpleNamespace(id="fact", revision=1, kind="experience",
                             data={"text": "Built inventory reports."})
    bullet = SimpleNamespace(id="variant", revision=3, kind="bullet", data={
        "text": "Built stock reporting queries.", "evidence_ids": ["fact"],
        "tags": ["role: Software Developer"],
    })
    requirements = [{"evidence_ids": ["fact"], "priority": "mandatory"}]
    software = relevant_claims([source, bullet], requirements, job_title="Software Engineer")
    accounting = relevant_claims([source, bullet], requirements, job_title="Accountant")
    assert software[0]["id"] == "variant"
    assert accounting[0]["id"] == "fact"


def test_owner_can_retry_held_material_without_replacing_ready_history(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'retry.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    engine = database(url)
    with transaction(engine) as conn:
        conn.execute(profiles.update().values(data=Profile(name="Synthetic Owner").model_dump()))
        save_fact(conn, Fact(kind="skill", title="SQL", text="Built reports.",
                             provenance="Synthetic"), "verified", 1, "verified", insert=True)
        update_jobs(conn, Source(adapter="greenhouse", board="sample", employer="Sample"), {
            "42": {"title": "Analyst", "description": "SQL"},
        }, datetime.now(UTC))
        ident = conn.execute(select(jobs.c.id)).scalar_one()
        conn.execute(assessments.insert().values(
            job_id=ident, job_version=1, profile_revision=profile_row(conn).revision,
            config_key="synthetic", data={"score": 100, "eligibility": "met",
                                          "requirements": [{"evidence_ids": ["verified"]}]},
        ))

    class Compiler:
        variant = "fixture"
        failed = True

        def compile_resume(self, profile, claims):
            if self.failed:
                raise ValueError("Fixture compile failure")
            return render_resume(profile, claims)[0], b"%PDF- fixture"

    compiler = Compiler()
    assert generate_once(engine, compiler, 80)
    with engine.connect() as conn:
        held = conn.execute(select(artifacts)).mappings().one()
        assert held.status == "held"
    token = "synthetic-retry-token-32-characters"
    client = TestClient(create_app(Settings("live_dry_run", token)))
    path = f"/api/jobs/{ident}/artifacts/{held.id}/retry"
    auth = {"Authorization": f"Bearer {token}"}
    assert client.post(path).status_code == 401
    assert client.post(path, headers=auth).status_code == 200
    assert client.post(path, headers=auth).status_code == 409

    compiler.failed = False
    assert generate_once(engine, compiler, 80)
    assert not generate_once(engine, compiler, 80)
    with engine.connect() as conn:
        assert conn.execute(select(artifacts.c.status)).scalar_one() == "ready"
    assert client.post(path, headers=auth).status_code == 409
    style = r"\section*{Skills}"
    response = client.put(f"/api/jobs/{ident}/resume-style", headers=auth, json={
        "version": 1, "source": style,
    })
    assert response.json() == {"version": 2}
    assert generate_once(engine, compiler, 80)
    active = client.get(f"/api/jobs/{ident}/assessment", headers=auth).json()
    assert active["resume_style"] == style and active["resume"]["id"] != held.id
    assert client.get(path.removesuffix("/retry"), headers=auth).status_code == 200
    feedback = f"/api/jobs/{ident}/assessment/feedback"
    rating = {"job_version": 2, "rating": "missed_evidence"}
    assert client.post(feedback, json=rating).status_code == 401
    assert client.post(feedback, json={**rating, "job_version": 1}, headers=auth).status_code == 409
    assert client.post(feedback, json=rating, headers=auth).json() == {"recorded": True}


@pytest.mark.skipif(
    not (os.getenv("CAREER_AGENT_TECTONIC_EXE") and os.getenv("CAREER_AGENT_TECTONIC_CACHE")),
    reason="Requires the pinned Tectonic binary and prewarmed resource cache",
)
def test_employer_scan_prepares_local_application_package(database_target, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_target)
    command.upgrade(Config("alembic.ini"), "head")
    token = "synthetic-career-pipeline-owner-token"
    client = TestClient(create_app(Settings("live_dry_run", token)),
                        headers={"Authorization": f"Bearer {token}"})
    employer = "https://example-company.example"
    posting_url = employer + "/careers/analyst"
    profile = client.put("/api/profile?revision=0", json={"name": "Synthetic Owner"})
    assert profile.status_code == 200
    engine = database(database_target)
    fact = Fact(kind="experience", title="Analyst", text="Built synthetic SQL reports.",
                provenance="Synthetic work log", organization="Synthetic Lab")
    with transaction(engine) as conn:
        save_fact(conn, fact, "verified", 1, "verified", insert=True)
    assert client.put("/api/sources", json={
        "adapter": "career_page", "board": employer + "/careers", "employer": "Example",
        "scan_linked_pages": True, "page_polling_permitted": True,
    }).status_code == 200

    def response(host, address, target, *_args, **_options):
        assert (host, address) == ("example-company.example", "8.8.8.8")
        if target == "/robots.txt":
            return "User-agent: *\nAllow: /careers"
        if target == "/careers":
            return '<a href="/careers/analyst">Analyst</a>'
        assert target == "/careers/analyst"
        return '<script type="application/ld+json">' + json.dumps({
            "@type": "JobPosting", "title": "Analyst", "url": posting_url,
            "description": "<h2>Required qualifications</h2><ul><li>SQL experience</li></ul>",
        }) + "</script>"

    monkeypatch.setattr(career_pages, "public_address", lambda _: "8.8.8.8")
    monkeypatch.setattr(career_pages, "read_page_response", response)
    assert poll_once(engine, None)
    [job] = client.get("/api/jobs").json()
    assessment_url = f"/api/jobs/{job['id']}/assessment"
    worker_env = {
        **os.environ, "CAREER_AGENT_MODE": "live_dry_run", "CAREER_AGENT_OWNER_TOKEN": token,
        "OPENAI_API_KEY": "", "CAREER_AGENT_MATCH_MODEL": "", "CAREER_AGENT_AI_TASK_MODELS": "",
        "CAREER_AGENT_CONTROLLED_ATS_ORIGIN": "", "CAREER_AGENT_CONTROLLED_BROWSER_SOCKET": "",
    }
    with subprocess.Popen(
        [sys.executable, "-m", "career_agent.worker", "--role", "analysis"],
        env=worker_env, stdout=subprocess.DEVNULL,
    ) as worker:
        deadline = monotonic() + 15
        try:
            while monotonic() < deadline and worker.poll() is None:
                if client.get(assessment_url).json()["status"] == "assessed":
                    break
                sleep(0.1)
            else:
                pytest.fail("The local analysis worker did not assess the discovered job")
        finally:
            if worker.poll() is None:
                worker.terminate()
            worker.wait(timeout=10)
    compiler = Tectonic(
        os.environ["CAREER_AGENT_TECTONIC_EXE"], os.environ["CAREER_AGENT_TECTONIC_CACHE"],
    )
    assert generate_once(engine, compiler, 80)
    assessment = client.get(assessment_url).json()
    assert assessment["assessment"]["model"] == LocalMatchProvider.model
    assert assessment["assessment"]["score"] == 100 and assessment["resume"]["status"] == "ready"
    resume_url = f"/api/jobs/{job['id']}/artifacts/{assessment['resume']['id']}"
    assert client.get(resume_url).content.startswith(b"%PDF-")
    assert fact.text in client.get(resume_url + "?pdf=false").text
    now = datetime.now(UTC)
    assert stage_manual_once(engine, now)
    assert not stage_manual_once(engine, now)
    [application] = client.get("/api/applications").json()
    detail = client.get("/api/applications/" + application["id"]).json()
    assert detail["status"] == "manual" and detail["snapshot"]["job_url"] == posting_url
    assert detail["snapshot"]["artifact_id"] == assessment["resume"]["id"]
    assert not claim_one(engine, "live_dry_run", now)
    assert client.get("/api/operations").json()["ai_budget"]["today"]["calls"] == 0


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
    client = TestClient(create_app(Settings("live_dry_run", token)))
    auth = {"Authorization": f"Bearer {token}"}
    resume = client.get(f"/api/jobs/{job_id}/assessment", headers=auth).json()["resume"]
    assert resume["status"] == "ready"
    path = f"/api/jobs/{job_id}/artifacts/{resume['id']}"
    assert client.get(path).status_code == 401
    assert statement in client.get(path + "?pdf=false", headers=auth).text
    pdf = client.get(path, headers=auth)
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF-")
    package = client.post(path + "/materials", headers=auth, json={
        "questions": [{"question": "What tools have you used?"}, {"question": "Unknown"}],
    }).json()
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
