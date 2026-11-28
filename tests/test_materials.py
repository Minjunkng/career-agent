from datetime import date
from types import SimpleNamespace

from career_agent.materials import ScreeningQuestion, plan_answer


def test_answer_reuse_checks_scope_expiry_evidence_length_and_disagreement():
    question = ScreeningQuestion(question="Which tool?", max_length=10)
    job = {"title": "Analyst", "employer": "Example"}
    base = {
        "title": "Which tool?", "text": "SQL", "reuse_scope": "employer: Example",
        "valid_until": "2026-11-28", "evidence_ids": ["evidence"],
    }
    today = date(2026, 11, 28)
    evidence = {"evidence": 9}

    def row(ident, **changes):
        return SimpleNamespace(id=ident, revision=2, data={**base, **changes})

    assert plan_answer(question, job, [row("one")], evidence, today)["value"] == "SQL"
    for bank, refs in (
        ([row("one", valid_until="2026-11-27")], evidence),
        ([row("one", reuse_scope="role: Engineer")], evidence),
        ([row("one")], {}),
        ([row("one", text="A much longer answer")], evidence),
        ([row("one"), row("two", text="Python")], evidence),
    ):
        assert plan_answer(question, job, bank, refs, today)["status"] == "held"
