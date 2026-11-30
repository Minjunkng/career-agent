import re
from datetime import date
from hashlib import sha256
from typing import Annotated
from unicodedata import normalize

from pydantic import BaseModel, Field, StringConstraints

from career_agent.matching import terms

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class ScreeningQuestion(BaseModel):
    question: Question
    max_length: int = Field(default=1500, ge=1, le=16000)


class PreviewRequest(BaseModel):
    cover_letter: bool = False
    questions: list[ScreeningQuestion] = Field(default_factory=list, max_length=30)


def normalized_question(text):
    return " ".join(normalize("NFKC", text).casefold().split()).rstrip("?")


def applicable_scope(value, job):
    if value == "global":
        return True
    for kind, field in (("employer", "employer"), ("role", "title")):
        prefix, _, target = (value or "").partition(":")
        if prefix.casefold() == kind and target.strip().casefold() == job[field].casefold():
            return True
    return False


def plan_answer(question, job, bank, evidence, today):
    key = normalized_question(question.question)
    matches = [
        row for row in bank
        if normalized_question(row.data["title"]) == key
        and applicable_scope(row.data.get("reuse_scope"), job)
        and (not row.data.get("valid_until")
             or date.fromisoformat(row.data["valid_until"]) >= today)
        and len(row.data["text"]) <= question.max_length
        and set(row.data.get("evidence_ids", [])) <= evidence.keys()
    ]
    if len({row.data["text"] for row in matches}) != 1:
        return {
            "question": question.question, "status": "held",
            "reason": "No unique, current approved answer fits this scope and field length.",
        }
    row = min(matches, key=lambda entry: entry.id)
    return {
        "question": question.question, "status": "approved_reuse", "value": row.data["text"],
        "answer_id": row.id, "answer_revision": row.revision,
        "evidence_revisions": {ref: evidence[ref] for ref in row.data.get("evidence_ids", [])},
        "valid_until": row.data.get("valid_until"),
    }


def preview_answer(question, job, bank, evidence, today, claims):
    resolved = plan_answer(question, job, bank, evidence, today)
    if resolved["status"] != "held":
        return resolved
    subject = screening_subject(question.question)
    if not subject:
        return resolved
    for claim in claims:
        text = claim["text"]
        refs = claim.get("evidence_revisions", {})
        if (len(text) <= question.max_length and refs and subject <= terms(text)
                and all(evidence.get(ref) == version for ref, version in refs.items())):
            return {"question": question.question, "status": "draft_for_review", "value": text,
                    "evidence_revisions": refs}
    return resolved


def sensitive_screening(question):
    return re.search(
        r"\b(?:authori[sz]\w*|citizen\w*|visa\w*|sponsor\w*|salary|compensation|"
        r"disabilit\w*|demographic\w*|clearance|gender|religion|race|ethnicity|"
        r"criminal|conviction|consent|attest\w*|medical|health|age|veteran\w*)\b",
        normalized_question(question),
    ) is not None


def screening_subject(question):
    inquiry = normalized_question(question)
    if sensitive_screening(question):
        return set()
    for prefix in ("describe your experience with ", "tell us about your experience with ",
                   "what experience do you have with ", "describe a project using ",
                   "tell us about a project using "):
        if inquiry.startswith(prefix):
            return terms(inquiry.removeprefix(prefix))
    return set()


def draft_letter(profile, job, claims):
    opening = (
        f"Dear {job['employer']} hiring team,\n\n"
        f"I am applying for the {job['title']} position. The following experience "
        "is relevant to the requirements listed in the posting:\n\n"
    )
    body = "\n\n".join(claim["text"] for claim in claims)
    content = opening + body + f"\n\nThank you for your consideration.\n\n{profile.name}"
    return {"text": content, "status": "draft", "claim_ids": [item["id"] for item in claims],
            "sha256": sha256(content.encode()).hexdigest()}


def preview_package(request, artifact, profile, job, bank, evidence, today):
    letter = None
    claims = artifact["verified_claims"]
    if request.cover_letter:
        ranks = {ref: index for index, ref in enumerate(artifact.get("letter_evidence_order", []))}
        selected = sorted(claims, key=lambda claim: min(
            (ranks.get(ref, len(ranks)) for ref in claim.get("evidence_ids", [])),
            default=len(ranks),
        ))[:3]
        letter = draft_letter(profile, job, selected)
    return {
        "cover_letter": letter,
        "answers": [preview_answer(field, job, bank, evidence, today, claims)
                    for field in request.questions],
        "resume_sha256": artifact["pdf_sha256"],
        "verified_claims": claims,
    }
