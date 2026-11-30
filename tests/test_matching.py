from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Event
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select

from career_agent.discovery import Source, update_jobs
from career_agent.knowledge import Fact, Profile, save_fact
from career_agent.matching import (
    Budget,
    Findings,
    Requirement,
    activate_match_config,
    analyze_once,
    assessments,
    evaluate,
    matches_preferences,
    preference_fit,
    select_evidence,
    synthetic_provider_smoke,
)
from career_agent.storage import database, outbox, transaction


def example(evidence_id, **updates):
    return Requirement(**{
        "quote": "SQL required", "priority": "mandatory", "level": "direct",
        "evidence_ids": [evidence_id], "rationale": "Verified SQL work",
        **updates,
    })


def test_scoring_rejects_unknown_evidence_and_holds_unknown_mandatory():
    assert evaluate(
        Findings(requirements=[example("unused", level="unknown", evidence_ids=[])]),
        "SQL required", [],
    )["eligibility"] == "unknown"
    with pytest.raises(ValueError, match="evidence"):
        evaluate(Findings(requirements=[example("invented")]), "SQL required", [])
    with pytest.raises(ValueError, match="quotation"):
        evaluate(Findings(requirements=[example("verified")]), "Other", [{"id": "verified"}])
    with pytest.raises(ValueError, match="résumé evidence ranking"):
        evaluate(
            Findings(requirements=[example("verified")], resume_evidence_order=["uncited"]),
            "SQL required", [{"id": "verified"}, {"id": "uncited"}],
        )
    with pytest.raises(ValueError, match="cover letter evidence ranking"):
        evaluate(
            Findings(requirements=[example("verified")], letter_evidence_order=["unsupported"]),
            "SQL required", [{"id": "verified"}],
        )
    with pytest.raises(ValueError, match="evidence excerpt"):
        evaluate(Findings(requirements=[example("verified", evidence_quotes=[
            {"evidence_id": "verified", "text": "Invented experience"},
        ])]), "SQL required", [{"id": "verified", "text": "Built SQL reports."}])


@pytest.mark.parametrize(("level", "evidence_ids", "score", "eligibility"), [
    ("direct", ["verified"], 100, "met"),
    ("transferable", ["verified"], 75, "unknown"),
    ("partial", ["verified"], 40, "unknown"),
    ("missing", [], 0, "unmet"),
    ("unknown", [], 0, "unknown"),
], ids=["exact", "transferable", "partial", "missing", "unverified"])
def test_labeled_mandatory_requirements(level, evidence_ids, score, eligibility):
    assessment = evaluate(
        Findings(requirements=[example("verified", level=level, evidence_ids=evidence_ids)]),
        "SQL required", [{"id": "verified"}],
    )
    assert (assessment["score"], assessment["eligibility"]) == (score, eligibility)


def test_role_aliases_and_rare_late_evidence_survive_retrieval():
    profile = Profile(target_roles=["Software Developer"])
    posting = {"title": "Software Engineer"}
    assert matches_preferences(profile, posting)
    assert preference_fit(profile, posting) == 100
    assert matches_preferences(profile, {"title": "Platform Architect"})
    low = [SimpleNamespace(id=str(i), kind="experience", revision=1, data={
        "title": "Analyst", "text": "Documented operations and reports.",
    }) for i in range(32)]
    project = SimpleNamespace(id="useful", kind="project", revision=3, data={
        "title": "Inventory",
        "text": "Background. " * 60 + "Built inventory queries in PostgreSQL.",
    })
    results = select_evidence([*low, project], "Experience writing SQL queries")
    assert results[0]["id"] == "useful"
    assert results[0]["revision"] == 3 and "PostgreSQL" in results[0]["text"]


def test_resume_focus_covers_all_supported_mandatory_requirements():
    requirements = [example("sql"), example("python", quote="Python required")]
    description = "SQL required. Python required."
    evidence = [{"id": "sql"}, {"id": "python"}]
    with pytest.raises(ValueError, match="missing mandatory evidence"):
        evaluate(Findings(requirements=requirements, resume_focus=["sql"]), description, evidence)
    result = evaluate(
        Findings(requirements=requirements, resume_focus=["python", "sql"]), description, evidence,
    )
    assert result["resume_focus"] == ["python", "sql"]


def test_explicit_hard_preferences_and_soft_fit():
    posting = {"title": "Analyst", "location": "Toronto", "work_mode": "onsite"}
    profile = Profile(target_roles=["Analyst"], regions=["Vancouver"], work_mode="remote")
    assert matches_preferences(profile, posting)
    assert preference_fit(profile, posting) == 33
    hard = profile.model_copy(update={"require_region": True, "require_work_mode": True})
    assert not matches_preferences(hard, posting)
    assert matches_preferences(hard, {"title": "Analyst"})


def test_paid_smoke_checks_cost_before_provider_call(tmp_path, monkeypatch):
    class Provider:
        def assess(self, *_):
            pytest.fail("Request should not be made")

    url = f"sqlite:///{(tmp_path / 'smoke.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    with pytest.raises(ValueError, match="budget"):
        synthetic_provider_smoke(Provider(), Budget("0.001", "2", "5"), database(url))


def test_matching_worker_uses_only_verified_evidence_and_persists_usage(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'matching.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    engine = database(url)
    fact = Fact(kind="skill", title="SQL", text="SQL inventory reports.", provenance="Work log")
    source = Source(board="test", adapter="greenhouse", employer="Test")
    with transaction(engine) as conn:
        save_fact(conn, fact, "verified", 1, "verified", insert=True)
        save_fact(conn, fact.model_copy(update={"text": "Draft"}), "draft", 1, "draft", insert=True)
        update_jobs(conn, source, {
            "101": {"title": "Analyst", "description": "SQL required"},
            "102": {"title": "Engineer", "description": "SQL required"},
        }, datetime.now(UTC))

    started, release = Event(), Event()

    class Provider:
        model = "test-model"

        def assess(self, description, evidence):
            assert description == "SQL required"
            assert [fact["id"] for fact in evidence] == ["verified"]
            started.set()
            assert release.wait(timeout=5)
            return Findings(requirements=[example("verified")]), {
                "input_tokens": 12, "output_tokens": 8,
            }

    budget = Budget("1", "2", "5")
    with ThreadPoolExecutor(1) as worker:
        first = worker.submit(analyze_once, engine, Provider(), 1, budget)
        try:
            assert started.wait(timeout=5)
            assert not analyze_once(engine, Provider(), 1, budget)
            assert not analyze_once(engine, Provider(), 10, budget)
        finally:
            release.set()
        assert first.result(timeout=5)
    assert not analyze_once(engine, Provider(), 1, budget)
    with engine.connect() as conn:
        assessment = conn.execute(select(assessments.c.data)).scalar_one()
        assert assessment["score"] == 100
        assert assessment["usage"] == {
            "input_tokens": 12, "output_tokens": 8, "estimated_cost_micros": 64,
        }
        assert set(conn.execute(select(outbox.c.status)).scalars()) == {
            "pending", "assessed", "quota",
        }
    assert not analyze_once(engine, Provider(), 2, Budget("0.001", "2", "5"))
    provider = Provider()
    provider.model = "replacement"
    activate_match_config(engine, provider, False)
    assert not analyze_once(engine, Provider(), 10, budget)
    assert analyze_once(engine, provider, 10, budget)
    with engine.connect() as conn:
        versions = conn.execute(select(assessments.c.config_key)).scalars().all()
        assert len(set(versions)) == 2
