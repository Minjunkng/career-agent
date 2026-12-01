"""Conservative evidence matching for real jobs without an external provider."""

import re

from career_agent.matching import DIRECTIVE, STOP_WORDS, EvidenceExcerpt, Findings, Requirement

HEADINGS = {
    "minimum qualifications": "mandatory", "required qualifications": "mandatory",
    "minimum requirements": "mandatory", "what you'll need": "mandatory",
    "basic qualifications": "mandatory", "requirements": "mandatory",
    "qualifications": "mandatory", "required skills": "mandatory",
    "preferred qualifications": "preferred", "preferred skills": "preferred",
    "nice to have": "preferred", "bonus points": "preferred",
    "responsibilities": None, "benefits": None, "about us": None,
    "what you'll do": None, "what we offer": None,
}
HEADING = re.compile(
    r"\b(" + "|".join(map(re.escape, HEADINGS)) + r")\s*:",
    re.IGNORECASE,
)
CLAUSE_BOUNDARY = re.compile(r"[\r\n;•]+|(?<=[.!?])\s+")
MANDATORY = re.compile(r"\b(required|mandatory|essential|must|we require|prerequisite)\b", re.I)
PREFERRED = re.compile(r"\b(preferred|desirable|desired|nice to have|a plus)\b", re.I)
QUALIFIED = re.compile(
    r"\b(no|not|never|without|lacks?|lacking|learning|beginner|wanted|interested|planned)\b", re.I,
)
TECH = set("""
    python javascript typescript sql java c# c++ rust kotlin swift ruby php scala
    bash powershell html css react vue angular docker kubernetes terraform ansible
    linux git aws azure gcp snowflake spark kafka redis tableau matlab excel postgresql mysql
""".split())
SPELLINGS = {"js": "javascript", "k8s": "kubernetes", "postgres": "postgresql"}


def local_words(text):
    return {SPELLINGS.get(word, word) for word in re.findall(r"[a-z0-9+#]+", text.casefold())
            if word not in STOP_WORDS}
QUALIFICATION_WORDS = set("""
    an be required mandatory essential preferred desirable desired must have we require a plus
    experience skill skills familiarity knowledge understanding use using hands on working
    ability proficiency proficient practical basic and or strong good nice
""".split())


def qualification_clauses(description):
    priority = None
    for segment in CLAUSE_BOUNDARY.split(description):
        if DIRECTIVE.match(segment.lstrip(" -\t")):
            continue
        pieces = HEADING.split(segment)
        for index, piece in enumerate(pieces):
            if index % 2:
                priority = HEADINGS[piece.casefold()]
                continue
            quote = piece.strip(" -\t")
            if not quote:
                continue
            if quote.casefold() in HEADINGS:
                priority = HEADINGS[quote.casefold()]
                continue
            if MANDATORY.search(quote):
                yield quote, "mandatory"
            elif PREFERRED.search(quote):
                yield quote, "preferred"
            elif priority:
                yield quote, priority


def verified_skill_excerpts(evidence):
    found = {}
    for fact in evidence:
        for clause in CLAUSE_BOUNDARY.split(fact["text"]):
            text = clause.strip()[:500]
            if QUALIFIED.search(text):
                continue
            skills = TECH & local_words(text)
            if skills & {"postgresql", "mysql"}:
                skills.add("sql")
            for skill in skills:
                found.setdefault(skill, EvidenceExcerpt(evidence_id=fact["id"], text=text))
    return found


class LocalMatchProvider:
    model = "local-evidence-v1"
    requires_evidence_excerpts = True
    requires_mandatory_criteria = True

    def assess(self, description, evidence):
        if len(description) > 20000:
            return Findings(requirements=[]), None
        clauses = {}
        for quote, priority in qualification_clauses(description):
            if quote not in clauses or priority == "mandatory":
                clauses[quote] = priority
        if len(clauses) > 40 or any(len(quote) > 600 for quote in clauses):
            return Findings(requirements=[]), None
        verified = verified_skill_excerpts(evidence)
        requirements = []
        ranking = {}
        for quote, priority in clauses.items():
            if QUALIFIED.search(quote):
                excerpts = {}
                supported = False
            else:
                needed = local_words(quote) - QUALIFICATION_WORDS
                excerpts = {(verified[skill].evidence_id, verified[skill].text): verified[skill]
                            for skill in sorted(needed & verified.keys())}
                supported = bool(needed) and needed <= verified.keys() and len(excerpts) <= 8
                excerpts = dict(list(excerpts.items())[:8])
            evidence_ids = list(dict.fromkeys(excerpt.evidence_id for excerpt in excerpts.values()))
            level = "direct" if supported else "partial" if excerpts else "unknown"
            requirements.append(Requirement(
                quote=quote, priority=priority, level=level, evidence_ids=evidence_ids,
                evidence_quotes=list(excerpts.values()),
                rationale=("Verified evidence names the requested skills" if supported else
                           "The local matcher could not verify the complete requirement"),
            ))
            for ident in evidence_ids:
                weight = 2 if priority == "mandatory" else 1
                ranking[ident] = ranking.get(ident, 0) + weight
        order = sorted(ranking, key=lambda ident: (-ranking[ident], ident))[:12]
        return Findings(requirements=requirements, resume_evidence_order=order), None
