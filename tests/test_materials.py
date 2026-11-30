from datetime import date
from types import SimpleNamespace

from career_agent.knowledge import Profile
from career_agent.materials import PreviewRequest, ScreeningQuestion, plan_answer, preview_package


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


def test_cover_letter_ranking_reorders_only_verified_text():
    facts = [
        {"id": "one", "text": "Created inventory reports.", "evidence_ids": ["fact-1"]},
        {"id": "two", "text": "Verified invoice records.", "evidence_ids": ["fact-2"]},
    ]
    result = preview_package(PreviewRequest(cover_letter=True), {
        "verified_claims": facts, "letter_evidence_order": ["fact-2", "unavailable"],
        "pdf_sha256": "fixture",
    }, Profile(name="Synthetic Owner"), {"title": "Analyst", "employer": "Example"}, [],
        {}, date(2026, 11, 30))
    assert result["cover_letter"]["claim_ids"] == ["two", "one"]
    letter = result["cover_letter"]["text"]
    assert "Verified invoice records.\n\nCreated inventory reports." in letter
    assert result["verified_claims"] == facts


def test_screening_preview_quotes_current_evidence_and_preserves_sensitive_holds():
    result = preview_package(PreviewRequest(questions=[
        ScreeningQuestion(question="Describe your experience with SQL"),
        ScreeningQuestion(question="Are you authorized to work here?"),
    ]), {
        "verified_claims": [{"id": "claim", "text": "Built SQL reports.",
                             "evidence_revisions": {"fact": 2}}],
        "pdf_sha256": "fixture",
    }, Profile(name="Synthetic Owner"), {"title": "Analyst", "employer": "Example"},
        [], {"fact": 2}, date(2026, 11, 30))
    draft, held = result["answers"]
    assert draft["status"] == "draft_for_review" and draft["value"] == "Built SQL reports."
    assert held["status"] == "held"
