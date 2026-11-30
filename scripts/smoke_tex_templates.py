"""Compile synthetic imported templates through the Compose material worker."""

import argparse
import os
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import select

from career_agent.demo import FakeProvider
from career_agent.discovery import Source, update_jobs
from career_agent.documents import SpoolCompiler, configured_compiler, generate_once
from career_agent.knowledge import Fact, Profile, profile_row, profiles, save_fact
from career_agent.main import create_app
from career_agent.matching import assessments
from career_agent.settings import Settings
from career_agent.storage import database, jobs, transaction


def seed(engine):
    with transaction(engine) as conn:
        profile = Profile(name="Synthetic Owner", email="owner@example.invalid")
        conn.execute(profiles.update().values(data=profile.model_dump()))
        facts = (
            ("experience", "Inventory Analyst", "Reconciled synthetic inventory using SQL."),
            ("skill", "SQL", "Validated reports with PostgreSQL."),
            ("education", "Example certificate", "Completed a synthetic statistics course."),
        )
        for kind, title, text in facts:
            save_fact(conn, Fact(kind=kind, title=title, text=text, provenance="Synthetic fixture"),
                      kind, 1, "verified", insert=True)
        update_jobs(conn, Source(adapter="greenhouse", board="fixture", employer="Example"), {
            "sample": {"title": "Analyst", "description": "SQL reporting"},
        }, datetime.now(UTC))
        job = conn.execute(select(jobs.c.id)).scalar_one()
        conn.execute(assessments.insert().values(
            job_id=job, job_version=1, profile_revision=profile_row(conn).revision,
            config_key="template-smoke", data={
                "score": 100, "eligibility": "met",
                "requirements": [{"evidence_ids": [kind]} for kind, _, _ in facts],
            },
        ))
    return job


def check_pdf(pdf, sections):
    reader = PdfReader(BytesIO(pdf), strict=True)
    assert len(reader.pages) == 1, "Expected a one-page synthetic résumé"
    page = reader.pages[0]
    positions = []

    def visitor(text, cm, tm, *_):
        if text.strip():
            positions.append((
                tm[4] * cm[0] + tm[5] * cm[2] + cm[4],
                tm[4] * cm[1] + tm[5] * cm[3] + cm[5],
            ))

    text = page.extract_text(visitor_text=visitor)
    assert positions and all(
        24 <= x <= float(page.mediabox.width) - 24
        and 24 <= y <= float(page.mediabox.height) - 24
        for x, y in positions
    ), "A text origin is outside the expected page margins"
    order = [text.index(section) for section in sections]
    assert order == sorted(order), "The PDF section order differs from the imported template"
    for expected in ("Synthetic Owner", "owner@example.invalid", "synthetic inventory",
                     "PostgreSQL", "synthetic statistics"):
        assert expected in text, "The PDF omitted expected selectable text"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    compiler = configured_compiler()
    assert isinstance(compiler, SpoolCompiler), "Run through the isolated Compose compiler"
    # Exercise the spool's rejection path with a bounded, incomplete document.
    try:
        compiler.compile_source(r"\documentclass{article}")
    except ValueError:
        pass
    else:
        raise AssertionError("The incomplete document unexpectedly compiled")

    with TemporaryDirectory(prefix="career-template-smoke-") as temp:
        url = f"sqlite:///{Path(temp).as_posix()}/templates.db"
        os.environ["DATABASE_URL"] = url
        command.upgrade(Config("alembic.ini"), "head")
        engine = database(url)
        job = seed(engine)
        token = "synthetic-template-smoke-owner-token"
        with TestClient(create_app(FakeProvider(), Settings("live_dry_run", token))) as client:
            auth = {"Authorization": f"Bearer {token}"}
            root = f"/api/jobs/{job}"

            def read_active():
                response = client.get(root + "/assessment", headers=auth)
                response.raise_for_status()
                resume = response.json()["resume"]
                assert resume["status"] == "ready"
                path = root + "/artifacts/" + resume["id"]
                assert client.get(path).status_code == 401
                pdf = client.get(path, headers=auth)
                pdf.raise_for_status()
                assert pdf.headers["cache-control"] == "no-store"
                return path, pdf.content

            assert generate_once(engine, compiler, 80)
            baseline_path, baseline_pdf = read_active()
            cases = [
                ("skills-first", 12, ["skill", "experience"],
                 ["Skills", "Experience", "Education"]),
                ("education-first", 10, ["education", "experience"],
                 ["Education", "Experience", "Skills"]),
            ]
            for version, (name, size, slots, order) in enumerate(cases, 1):
                source = "\n".join([
                    rf"\documentclass[{size}pt]{{article}}", r"\setlength{\parskip}{3pt}",
                    r"\begin{document}", "{{contact}}",
                    *["{{" + slot + "}}" for slot in slots], r"\end{document}",
                ])
                updated = client.put(root + "/resume-style", headers=auth,
                                     json={"version": version, "source": source})
                assert updated.json() == {"version": version + 1}
                assert generate_once(engine, compiler, 80)
                path, pdf = read_active()
                check_pdf(pdf, order)
                tex = client.get(path + "?pdf=false", headers=auth).text
                assert f"[{size}pt]" in tex
                if args.output_dir:
                    args.output_dir.mkdir(parents=True, exist_ok=True)
                    (args.output_dir / f"{name}.pdf").write_bytes(pdf)

            previous_hash = sha256(pdf).digest()
            rejected = client.put(root + "/resume-style", headers=auth, json={
                "version": 3, "source": r"\usepackage{multicol}",
            })
            assert rejected.status_code == 422
            assert "Unsupported template command" in rejected.json()["detail"]
            active_path, current = read_active()
            assert active_path == path and sha256(current).digest() == previous_hash
            assert client.get(baseline_path, headers=auth).content == baseline_pdf
        engine.dispose()
    print("Imported templates compiled in Docker, and rejected edits preserved both PDF versions.")


if __name__ == "__main__":
    main()
