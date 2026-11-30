"""Seed only synthetic input for the optional loopback worker demo."""

from uuid import uuid4

from sqlalchemy import select

from career_agent.discovery import record_postings
from career_agent.knowledge import Fact, Profile, profile_row, profiles, records, save_fact
from career_agent.matching import Findings, Requirement
from career_agent.storage import jobs, transaction

REQUIREMENT = "SQL required"
FIXTURE_ID = "controlled-demo"
SCREENING_QUESTION = "What did you use to build inventory reports?"
SCREENING_ANSWER = "SQL"


class ControlledMatchProvider:
    model = "controlled-demo-v1"

    def assess(self, description, evidence):
        fact = next((item for item in evidence if item["title"] == "SQL"), None)
        requirements = []
        if REQUIREMENT in description:
            requirements.append(Requirement(
                quote=REQUIREMENT, priority="mandatory", level="direct" if fact else "unknown",
                evidence_ids=[fact["id"]] if fact else [], rationale="Synthetic SQL requirement",
            ))
        return Findings(requirements=requirements), {"input_tokens": 0, "output_tokens": 0}


def seed_controlled_demo(engine, adapter, now):
    target = adapter.origin + "/contact"
    with transaction(engine) as conn:
        owner = profile_row(conn)
        existing = conn.execute(select(jobs.c.data).where(
            jobs.c.source == "fixture", jobs.c.external_id == FIXTURE_ID,
        )).scalar_one_or_none()
        if existing and (existing.get("url"), existing.get("fixture_profile_revision")) == (
            target, owner.revision,
        ):
            return False
        if owner.revision or conn.execute(select(records.c.id).limit(1)).first() or (
            conn.execute(select(jobs.c.id).limit(1)).first()
        ):
            raise ValueError("Seed the controlled demo in a newly migrated, empty database")
        profile = Profile(name="Synthetic Owner", email="owner@example.invalid")
        conn.execute(profiles.update().where(profiles.c.id == 1).values(data=profile.model_dump()))
        evidence_id = uuid4()
        save_fact(conn, Fact(
            kind="skill", title="SQL", text="Built SQL reports for sample inventory.",
            provenance="Controlled demo fixture",
        ), str(evidence_id), 1, "verified", insert=True)
        save_fact(conn, Fact(
            kind="answer", title=SCREENING_QUESTION, text=SCREENING_ANSWER,
            provenance="Controlled demo fixture", reuse_scope="employer: Example Labs",
            evidence_ids=[evidence_id],
        ), str(uuid4()), 1, "verified", insert=True)
        record_postings(conn, "fixture", {FIXTURE_ID: {
            "title": "Inventory Analyst", "employer": "Example Labs", "description": REQUIREMENT,
            "url": target, "fixture_profile_revision": profile_row(conn).revision,
        }}, now)
    return True
