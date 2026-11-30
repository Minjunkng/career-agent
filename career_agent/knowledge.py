import re
from base64 import b64decode
from binascii import Error as Base64Error
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from io import BytesIO
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy import (
    JSON,
    Column,
    ForeignKey,
    Integer,
    String,
    Table,
    UniqueConstraint,
    cast,
    func,
    select,
)

from career_agent.resume_import import extracted_claims, pdf_segments
from career_agent.storage import database, database_url, jobs, metadata, outbox, transaction

profiles = Table(
    "profiles", metadata,
    Column("id", Integer, primary_key=True),
    Column("revision", Integer, nullable=False),
    Column("data", JSON, nullable=False),
)
records = Table(
    "career_records", metadata,
    Column("id", String(36), primary_key=True),
    Column("profile_id", ForeignKey("profiles.id"), nullable=False),
    Column("kind", String(24), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("state", String(12), nullable=False),
    Column("fingerprint", String(64), unique=True),
    Column("data", JSON, nullable=False),
)
versions = Table(
    "career_record_versions", metadata,
    Column("record_id", ForeignKey("career_records.id"), primary_key=True),
    Column("revision", Integer, primary_key=True),
    Column("data", JSON, nullable=False),
)
import_batches = Table(
    "career_import_batches", metadata,
    Column("id", String(36), primary_key=True),
    Column("profile_id", Integer, ForeignKey("profiles.id"), nullable=False),
    Column("source_hash", String(64), nullable=False),
    Column("format", String(12), nullable=False),
    Column("created_at", String(40), nullable=False),
    UniqueConstraint("profile_id", "format", "source_hash"),
)
import_segments = Table(
    "career_import_segments", metadata,
    Column("batch_id", String(36), ForeignKey("career_import_batches.id"), primary_key=True),
    Column("position", Integer, primary_key=True),
    Column("record_id", String(36), ForeignKey("career_records.id"), unique=True, nullable=False),
    Column("source", JSON, nullable=False),
)

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16000)]
Kind = Literal["experience", "education", "project", "skill", "accomplishment", "bullet", "answer"]
RESUME_SECTIONS = {
    "experience": "Experience", "accomplishment": "Achievements", "bullet": "Relevant experience",
    "project": "Projects", "education": "Education", "skill": "Skills",
}


def resume_template_lines(source):
    lines = [line.strip() for line in source.splitlines()
             if line.strip() and not line.lstrip().startswith("%")]
    begin, end = r"\begin{document}", r"\end{document}"
    if begin not in lines and end not in lines:
        return lines
    if lines.count(begin) != 1 or lines.count(end) != 1 or lines[-1] != end:
        raise ValueError("Supply one complete LaTeX template")
    position = lines.index(begin)
    body = lines[position + 1:-1]
    if not body or body[0] != "{{contact}}":
        raise ValueError("Put the contact placeholder first in the template")
    sections = []
    for slot in body[1:]:
        match = re.fullmatch(r"\{\{([a-z]+)\}\}", slot)
        if not match or match[1] not in RESUME_SECTIONS:
            raise ValueError("Use supported résumé section placeholders")
        sections.append(r"\section*{" + RESUME_SECTIONS[match[1]] + "}")
    return [*lines[:position], *sections]


def resume_style(source):
    rules = {
        "size": r"\\documentclass\[(10|11|12)pt\]\{article\}",
        "spacing": r"\\setlength\{\\parskip\}\{([0-8])pt\}",
    }
    result = {}
    for line in resume_template_lines(source):
        if line.startswith(r"\section*{"):
            match = re.fullmatch(r"\\section\*\{([^{}]+)\}", line)
            sections = result.setdefault("sections", [])
            if not match or match[1] not in RESUME_SECTIONS.values() or match[1] in sections:
                raise ValueError("Use unique standard résumé section names")
            sections.append(match[1])
            continue
        for key, rule in rules.items():
            if match := re.fullmatch(rule, line):
                if key in result:
                    raise ValueError("Set each résumé style option once")
                result[key] = int(match[1])
                break
        else:
            if line.startswith(r"\documentclass"):
                raise ValueError("Choose article with a 10pt, 11pt, or 12pt font size")
            if line.startswith(r"\setlength"):
                raise ValueError("Only paragraph spacing between 0 and 8pt is supported")
            raise ValueError(
                "Unsupported template command. Use the article class, paragraph spacing, "
                "and standard résumé section placeholders"
            )
    return result


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(default="", max_length=200)
    email: str = Field(default="", max_length=254, pattern=r"^(?:[^\s@]+@[^\s@]+\.[^\s@]+)?$")
    phone: str = Field(default="", max_length=50, pattern=r"^[0-9+(). x-]*$")
    portfolio_url: str = Field(default="", max_length=300)
    location: str = Field(default="", max_length=200)
    timezone: str = Field(default="UTC", max_length=80)
    target_roles: list[Label] = Field(default_factory=list, max_length=30)
    regions: list[Label] = Field(default_factory=list, max_length=30)
    work_mode: Literal["any", "remote", "hybrid", "onsite"] = "any"
    require_region: bool = False
    require_work_mode: bool = False
    automation_max_age_days: int = Field(default=30, ge=1, le=365)
    automation_allow_unknown_dates: bool = False
    automation_allow_initial_backfill: bool = False
    resume_template: Literal["standard", "compact"] | None = None
    resume_style_source: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def validate_resume_style(self):
        resume_style(self.resume_style_source)
        return self

    @model_validator(mode="after")
    def validate_portfolio(self):
        if self.portfolio_url:
            link = urlsplit(self.portfolio_url)
            if (link.scheme != "https" or not link.hostname or link.username or link.password
                    or any(ord(char) <= 32 or char == "\\" for char in self.portfolio_url)):
                raise ValueError("Use an HTTPS portfolio URL without credentials")
        return self

    @model_validator(mode="after")
    def validate_timezone(self):
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Use a valid IANA timezone") from None
        return self


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Kind
    title: Label
    text: Body
    provenance: Label
    organization: Label | None = None
    started_on: date | None = None
    ended_on: date | None = None
    tags: list[Label] = Field(default_factory=list, max_length=30)
    evidence_ids: list[UUID] = Field(default_factory=list, max_length=30)
    reuse_scope: Label | None = None
    valid_until: date | None = None

    @model_validator(mode="after")
    def validate_dates(self):
        if self.started_on and self.ended_on and self.ended_on < self.started_on:
            raise ValueError("The end date precedes the start date")
        if (self.reuse_scope or self.valid_until) and self.kind != "answer":
            raise ValueError("Reuse scope and expiration belong to answers")
        return self


class Import(BaseModel):
    records: list[Fact] = Field(max_length=200)
    source_ids: list[UUID | None] | None = Field(default=None, max_length=200)
    profile: Profile | None = None
    profile_revision: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_source_ids(self):
        if (self.profile is None) != (self.profile_revision is None):
            raise ValueError("Provide the current profile revision when restoring profile settings")
        if not self.records and self.profile is None:
            raise ValueError("Provide career records or an explicitly selected profile")
        if self.source_ids is not None:
            ids = [ident for ident in self.source_ids if ident is not None]
            if len(self.source_ids) != len(self.records) or len(ids) != len(set(ids)):
                raise ValueError("Source IDs must align with records and be unique")
        return self


class ResumeExtraction(BaseModel):
    extraction: Literal["lines", "structured", "ai"] = "lines"


class ResumeText(ResumeExtraction):
    text: Annotated[str, StringConstraints(min_length=1, max_length=80000)]


class ResumePDF(ResumeExtraction):
    encoded: str = Field(min_length=1, max_length=2_800_000)
    reading_order: Literal["document", "visual", "columns"] = "document"


class DraftCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Label
    text: Body
    organization: Label | None = None
    started_on: date | None = None
    ended_on: date | None = None


class ImportDecision(BaseModel):
    record_id: UUID
    revision: int = Field(ge=1)
    action: Literal["verify", "retire", "edit"]
    correction: DraftCorrection | None = None

    @model_validator(mode="after")
    def validate_correction(self):
        if self.action == "edit" and self.correction is None:
            raise ValueError("Provide a correction to save draft edits")
        if self.action == "retire" and self.correction is not None:
            raise ValueError("A rejected draft cannot be edited")
        return self


class BatchReview(BaseModel):
    decisions: list[ImportDecision] = Field(min_length=1, max_length=200)


def profile_row(connection):
    return connection.execute(select(profiles).where(profiles.c.id == 1)).mappings().one()


def bump_profile(connection):
    connection.execute(profiles.update().where(profiles.c.id == 1).values(
        revision=profiles.c.revision + 1,
    ))


def requeue_matches(connection):
    latest = select(jobs.c.id + ":" + cast(jobs.c.version, String))
    connection.execute(outbox.update().where(
        outbox.c.id.in_(latest),
        outbox.c.status.in_(("assessed", "filtered", "failed", "retry")),
    ).values(status="pending"))


def record_row(connection, record_id):
    row = connection.execute(select(records).where(
        records.c.id == str(record_id), records.c.profile_id == 1,
    )).mappings().first()
    if not row:
        raise HTTPException(404, "Career record not found")
    return row


def view(row):
    return {**row["data"], "id": row["id"], "revision": row["revision"], "state": row["state"]}


def save_fact(connection, fact, record_id, revision, state, *, insert=False, notify=True,
              allow_duplicate_draft=False):
    data = fact.model_dump(mode="json")
    fingerprint = sha256(fact.model_dump_json().encode()).hexdigest()
    if state != "retired" and connection.execute(select(records.c.id).where(
        records.c.fingerprint == fingerprint, records.c.id != record_id,
    )).first():
        if not allow_duplicate_draft or state != "draft":
            raise HTTPException(409, "This career record already exists")
        fingerprint = None
    values = {
        "kind": fact.kind, "revision": revision, "state": state, "data": data,
        "fingerprint": fingerprint if state != "retired" else None,
    }
    if insert:
        connection.execute(records.insert().values(id=record_id, profile_id=1, **values))
    else:
        connection.execute(records.update().where(records.c.id == record_id).values(**values))
    connection.execute(versions.insert().values(record_id=record_id, revision=revision, data={
        "fact": data, "state": state, "changed_at": datetime.now(UTC).isoformat(),
    }))
    if notify:
        bump_profile(connection)
        requeue_matches(connection)
    return view({**values, "id": record_id})


def invalidate_dependents(connection, evidence_id):
    matches = connection.execute(select(records).where(
        records.c.profile_id == 1, records.c.state == "verified",
    )).mappings().all()
    for row in matches:
        if evidence_id in row.data.get("evidence_ids", []):
            save_fact(
                connection, Fact.model_validate(row.data), row.id, row.revision + 1, "draft",
            )


def apply_decision(conn, record_id, revision, action, *, notify=True, correction=None):
    row = record_row(conn, record_id)
    if row.revision != revision or row.state == "retired":
        raise HTTPException(409, "Career record has changed or is retired")
    try:
        fact = Fact.model_validate({**row.data, **(correction.model_dump() if correction else {})})
    except ValidationError:
        raise HTTPException(422, "Correct the draft fields and date range before saving") from None
    if action == "edit":
        return save_fact(conn, fact, row.id, revision + 1, "draft", notify=notify,
                         allow_duplicate_draft=True)
    if action == "verify":
        if row.state != "draft":
            raise HTTPException(409, "Only drafts can be verified")
        if fact.kind == "bullet" and not fact.evidence_ids:
            raise HTTPException(422, "An approved bullet requires verified evidence")
        if fact.kind == "answer" and not fact.reuse_scope:
            raise HTTPException(422, "An approved answer requires a reuse scope")
        for evidence_id in fact.evidence_ids:
            evidence = record_row(conn, evidence_id)
            if evidence.state != "verified" or evidence.kind in ("answer", "bullet"):
                raise HTTPException(422, "References must point to verified source facts")
    state = "verified" if action == "verify" else "retired"
    if state == "retired":
        invalidate_dependents(conn, row.id)
    return save_fact(conn, fact, row.id, revision + 1, state, notify=notify)


def ensure_new_import(conn, format, source_hash):
    known = conn.execute(select(import_batches.c.id).where(
        import_batches.c.profile_id == 1, import_batches.c.format == format,
        import_batches.c.source_hash == source_hash,
    )).scalar_one_or_none()
    if known:
        raise HTTPException(409, "This source was already imported")


def save_import(conn, format, source_hash, entries, *, source_ids=None):
    ensure_new_import(conn, format, source_hash)
    batch_id = str(uuid4())
    conn.execute(import_batches.insert().values(
        id=batch_id, profile_id=1, source_hash=source_hash, format=format,
        created_at=datetime.now(UTC).isoformat(),
    ))
    ids = [uuid4() for _ in entries]
    remapped = dict(zip(source_ids or (), ids, strict=False))
    remapped.pop(None, None)
    result = []
    for position, ((fact, source), ident) in enumerate(zip(entries, ids, strict=True), 1):
        if source_ids is not None:
            if any(ref not in remapped for ref in fact.evidence_ids):
                raise HTTPException(422, "An imported record refers to evidence outside this batch")
            fact = fact.model_copy(update={"evidence_ids": [
                remapped[ref] for ref in fact.evidence_ids
            ]})
        result.append(save_fact(conn, fact, str(ident), 1, "draft", insert=True, notify=False,
                                allow_duplicate_draft=True))
        conn.execute(import_segments.insert().values(
            batch_id=batch_id, position=position, record_id=str(ident), source=source,
        ))
    bump_profile(conn)
    requeue_matches(conn)
    return result


IMPORT_SECTIONS = {
    "experience": "experience", "work experience": "experience", "employment": "experience",
    "professional experience": "experience", "employment history": "experience",
    "education": "education", "projects": "project",
    "skills": "skill", "technical skills": "skill", "certifications": "accomplishment",
    "awards": "accomplishment", "selected projects": "project", "achievements": "accomplishment",
}


def latex_segments(source):
    lines = source.splitlines()
    boundaries = {
        marker: [number for number, line in enumerate(lines) if line.strip() == marker]
        for marker in (r"\begin{document}", r"\end{document}")
    }
    starts, ends = boundaries[r"\begin{document}"], boundaries[r"\end{document}"]
    if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
        raise HTTPException(422, "Use a LaTeX document with explicit document boundaries")
    begin, end = starts[0] + 1, ends[0]
    for index in range(begin, end):
        original = lines[index]
        line = re.split(r"(?<!\\)%", original, maxsplit=1)[0].strip()
        if not line or re.fullmatch(r"\\(?:begin|end)\{(?:itemize|enumerate)\}", line):
            continue
        bullet = bool(re.match(r"\\item\b", line))
        line = re.sub(r"\\(?:noindent|par|smallskip|item)(?![A-Za-z])", "", line).strip()
        line = re.sub(r"\\(?:section\*?|textbf|emph)\{([^{}]*)\}", r"\1", line)
        line = re.sub(r"^\{\\LARGE\\bfseries (.*)\}$", r"\1", line)
        leftovers = re.sub(r"\\[%&#_{}$]", "", line)
        if "\\" in leftovers or "{" in leftovers or "}" in leftovers:
            raise HTTPException(422, f"Unsupported LaTeX syntax on line {index + 1}")
        text = re.sub(r"\\([%&#_{}$])", r"\1", line)
        if text:
            yield {"page": None, "line": index + 1, "text": text, "latex_source": original,
                   **({"bullet": True} if bullet else {})}


def import_resume_entries(segments, provenance):
    kind = "experience"
    heading = None
    role = organization = None
    entries = []
    previous_column = None
    for segment in segments:
        column = (segment["page"], segment["column"]) if "column" in segment else None
        if column != previous_column:
            kind, heading, role, organization = "experience", None, None, None
            previous_column = column
        line = segment["text"].strip()
        section = IMPORT_SECTIONS.get(line.rstrip(":").casefold())
        if section:
            kind, heading = section, segment
            role = organization = None
            continue
        parts = [part.strip() for part in line.split("|")]
        if (heading and kind in {"experience", "education", "project"} and len(parts) == 2
                and all(0 < len(part) <= 200 for part in parts)):
            role, organization = parts
        title = role or f"Résumé line {len(entries) + 1}"
        source = {**segment, "heading": heading} if heading else segment
        entries.append((Fact(kind=kind, title=title, organization=organization,
                             text=segment["text"], provenance=provenance), source))
    return entries


def import_suggestions(rows, known):
    texts = {}
    groups = {}
    for old in known:
        fact = old.data
        normalized = " ".join(fact["text"].casefold().split())
        texts.setdefault((old.kind, normalized), []).append(old)
        if fact.get("organization"):
            key = (old.kind, fact["title"].casefold(), fact["organization"].casefold())
            groups.setdefault(key, []).append(old)
    for row in rows:
        record = row.data
        normalized = " ".join(record["text"].casefold().split())
        duplicates = [old for old in texts.get((row.kind, normalized), []) if old.id != row.id]
        conflicts = []
        if organization := record.get("organization"):
            key = (row.kind, record["title"].casefold(), organization.casefold())
            fields = ("started_on", "ended_on")
            conflicts = [old for old in groups.get(key, []) if old.id != row.id and any(
                record.get(field) and old.data.get(field) and record[field] != old.data[field]
                for field in fields
            )]
        yield {"position": row.position, "source": row.source, "record": view(row),
               "suggestions": [{"kind": kind, "id": old.id, "title": old.data["title"]}
                               for kind, matches in (("duplicate", duplicates),
                                                     ("date_conflict", conflicts))
                               for old in matches[:3]]}


def knowledge_router(owner, *, ai_extract=None):
    router = APIRouter(prefix="/api", dependencies=[Depends(owner)])

    @router.get("/profile")
    def get_profile():
        with database(database_url()).connect() as conn:
            row = profile_row(conn)
            return {"profile": Profile.model_validate(row.data), "revision": row.revision}

    @router.put("/profile")
    def put_profile(profile: Profile, revision: int):
        with transaction(database(database_url())) as conn:
            row = profile_row(conn)
            if revision != row.revision:
                raise HTTPException(409, "Profile has changed. Reload before editing.")
            conn.execute(profiles.update().where(profiles.c.id == 1).values(
                revision=revision + 1, data=profile.model_dump(mode="json"),
            ))
            requeue_matches(conn)
            return {"profile": profile, "revision": revision + 1}

    @router.get("/experience")
    def list_records():
        with database(database_url()).connect() as conn:
            rows = conn.execute(select(records).where(records.c.profile_id == 1).order_by(
                records.c.kind, records.c.id,
            )).mappings()
            return [view(row) for row in rows]

    @router.post("/experience", status_code=201)
    def create_record(fact: Fact):
        with transaction(database(database_url())) as conn:
            return save_fact(conn, fact, str(uuid4()), 1, "draft", insert=True)

    @router.put("/experience/{record_id}")
    def update_record(record_id: UUID, fact: Fact, revision: int):
        with transaction(database(database_url())) as conn:
            row = record_row(conn, record_id)
            if row.revision != revision or row.state == "retired":
                raise HTTPException(409, "Career record has changed or is retired")
            invalidate_dependents(conn, row.id)
            return save_fact(conn, fact, row.id, revision + 1, "draft")

    @router.post("/experience/{record_id}/{action}")
    def transition(record_id: UUID, action: Literal["verify", "retire"], revision: int):
        with transaction(database(database_url())) as conn:
            return apply_decision(conn, record_id, revision, action)

    @router.get("/imports/batches")
    def list_batches(response: Response, offset: Annotated[int, Field(ge=0)] = 0):
        response.headers["Cache-Control"] = "no-store"
        with database(database_url()).connect() as conn:
            count = select(func.count()).select_from(import_segments).where(
                import_segments.c.batch_id == import_batches.c.id,
            ).scalar_subquery()
            return [dict(row) for row in conn.execute(select(
                import_batches.c.id, import_batches.c.format, import_batches.c.created_at,
                count.label("records"),
            ).where(import_batches.c.profile_id == 1).order_by(
                import_batches.c.created_at.desc(), import_batches.c.id,
            ).offset(offset).limit(25)).mappings()]

    def get_batch(conn, batch_id):
        batch = conn.execute(select(import_batches).where(
            import_batches.c.id == str(batch_id), import_batches.c.profile_id == 1,
        )).mappings().first()
        if not batch:
            raise HTTPException(404, "Import batch not found")
        return batch

    @router.get("/imports/batches/{batch_id}")
    def read_batch(batch_id: UUID, response: Response):
        response.headers["Cache-Control"] = "no-store"
        with database(database_url()).connect() as conn:
            batch = get_batch(conn, batch_id)
            joined = select(records, import_segments.c.position, import_segments.c.source).join(
                import_segments, import_segments.c.record_id == records.c.id,
            ).where(import_segments.c.batch_id == batch.id, records.c.profile_id == 1).order_by(
                import_segments.c.position,
            )
            return {
                "id": batch.id, "format": batch.format, "source_hash": batch.source_hash,
                "entries": list(import_suggestions(conn.execute(joined).mappings(), conn.execute(
                    select(records.c.id, records.c.data, records.c.kind).where(
                        records.c.profile_id == 1, records.c.state != "retired",
                    ).order_by(records.c.id),
                ).mappings())),
            }

    @router.post("/imports/batches/{batch_id}/review")
    def review_import(batch_id: UUID, payload: BatchReview, response: Response):
        response.headers["Cache-Control"] = "no-store"
        ids = [str(item.record_id) for item in payload.decisions]
        if len(ids) != len(set(ids)):
            raise HTTPException(422, "Decide each draft once")
        with transaction(database(database_url())) as conn:
            batch = get_batch(conn, batch_id)
            belonging = set(conn.execute(select(import_segments.c.record_id).where(
                import_segments.c.batch_id == batch.id, import_segments.c.record_id.in_(ids),
            )).scalars())
            if belonging != set(ids):
                raise HTTPException(422, "All decisions must belong to this import batch")
            rows = {ident: record_row(conn, ident) for ident in ids}
            if any(row.state != "draft" for row in rows.values()):
                raise HTTPException(409, "Only current drafts can be batch-reviewed")
            ordered = sorted(payload.decisions, key=lambda item: (
                item.action == "verify", rows[str(item.record_id)].kind in {"bullet", "answer"},
            ))
            result = {str(item.record_id): apply_decision(
                conn, item.record_id, item.revision, item.action, notify=False,
                correction=item.correction,
            ) for item in ordered}
            bump_profile(conn)
            requeue_matches(conn)
            return [result[ident] for ident in ids]

    @router.post("/imports/records", status_code=201)
    def import_records(payload: Import):
        with transaction(database(database_url())) as conn:
            if payload.profile is not None:
                if profile_row(conn).revision != payload.profile_revision:
                    raise HTTPException(409, "Profile has changed. Reload before restoring.")
                conn.execute(profiles.update().where(profiles.c.id == 1).values(
                    data=payload.profile.model_dump(mode="json"),
                ))
                if not payload.records:
                    bump_profile(conn)
                    requeue_matches(conn)
                    return []
            return save_import(
                conn, "json", sha256(payload.model_dump_json(exclude={
                    "profile", "profile_revision",
                }).encode()).hexdigest(),
                [(fact, fact.model_dump(mode="json")) for fact in payload.records],
                source_ids=payload.source_ids,
            )

    def resume_entries(segments, provenance, extraction):
        if len(segments) > 200 or any(
            len(segment["text"]) > 16000 for segment in segments
        ):
            raise HTTPException(422, "Split the résumé into smaller batches")
        if not segments:
            raise HTTPException(422, "No selectable résumé text was found")
        claims = extracted_claims(segments, IMPORT_SECTIONS) if extraction != "lines" else None
        if claims is None:
            entries = import_resume_entries(segments, provenance)
        else:
            try:
                entries = [
                    (Fact(**claim, provenance=provenance), source) for claim, source in claims
                ]
            except ValidationError:
                raise HTTPException(422, "Split grouped evidence into smaller sections") from None
        if not entries:
            raise HTTPException(422, "No career records were found below the section headings")
        return entries

    def text_entries(payload: ResumeText):
        segments = [
            {"page": None, "line": number, "text": line}
            for number, line in enumerate(payload.text.splitlines(), 1) if line.strip()
        ]
        return resume_entries(segments, "Owner-imported résumé text", payload.extraction)

    def preview(entries):
        return [{"record": fact, "source": source} for fact, source in entries]

    def store_resume(format, source_hash, entries, extraction):
        engine = database(database_url())
        if extraction == "ai":
            if ai_extract is None:
                raise HTTPException(503, "AI import is disabled for this installation")
            task_id = f"ai-import:{format}:{source_hash}"
            lease = str(uuid4())
            with transaction(engine) as conn:
                ensure_new_import(conn, format, source_hash)
                revision = profile_row(conn).revision
                now = datetime.now(UTC)
                current = conn.execute(select(outbox.c.data).where(
                    outbox.c.id == task_id,
                )).scalar_one_or_none()
                if current:
                    if datetime.fromisoformat(current["expires_at"]) > now:
                        raise HTTPException(409, "This source is already being extracted")
                    conn.execute(outbox.delete().where(outbox.c.id == task_id))
                conn.execute(outbox.insert().values(id=task_id, status="extracting", data={
                    "lease": lease, "expires_at": (now + timedelta(minutes=1)).isoformat(),
                }))
            try:
                entries = ai_extract(engine, entries)
                with transaction(engine) as conn:
                    current_lease = conn.execute(select(outbox.c.data["lease"].as_string()).where(
                        outbox.c.id == task_id,
                    )).scalar_one_or_none()
                    if profile_row(conn).revision != revision or current_lease != lease:
                        raise HTTPException(
                            409, "Workspace changed during extraction. Review and retry.",
                        )
                    return save_import(conn, format, source_hash, entries)
            finally:
                with transaction(engine) as conn:
                    conn.execute(outbox.delete().where(
                        outbox.c.id == task_id, outbox.c.data["lease"].as_string() == lease,
                    ))
        with transaction(engine) as conn:
            return save_import(conn, format, source_hash, entries)

    @router.post("/imports/resume-text/preview")
    def preview_resume_text(payload: ResumeText):
        return preview(text_entries(payload))

    @router.post("/imports/resume-text", status_code=201)
    def import_resume(payload: ResumeText):
        entries = text_entries(payload)
        return store_resume("text", sha256(payload.text.encode()).hexdigest(),
                            entries, payload.extraction)

    def latex_entries(payload: ResumeText):
        return resume_entries(
            list(latex_segments(payload.text)), "Owner-imported LaTeX text", payload.extraction,
        )

    @router.post("/imports/resume-latex/preview")
    def preview_resume_latex(payload: ResumeText):
        return preview(latex_entries(payload))

    @router.post("/imports/resume-latex", status_code=201)
    def import_latex(payload: ResumeText):
        entries = latex_entries(payload)
        return store_resume("latex", sha256(payload.text.encode()).hexdigest(),
                            entries, payload.extraction)

    def read_pdf(payload):
        try:
            content = b64decode(payload.encoded, validate=True)
            if len(content) > 2_000_000 or not content.startswith(b"%PDF-"):
                raise ValueError
            reader = PdfReader(BytesIO(content), strict=True)
            if reader.is_encrypted or len(reader.pages) > 20:
                raise ValueError
            mode = "plain" if payload.reading_order == "document" else "layout"
            pages = [page.extract_text(extraction_mode=mode) for page in reader.pages]
        except (Base64Error, PdfReadError, ValueError, RecursionError):
            raise HTTPException(422, "Upload a readable, unencrypted PDF under 2 MB and 20 pages")
        if sum(map(len, pages)) > 80000:
            raise HTTPException(422, "Split the résumé into smaller batches")
        try:
            segments = pdf_segments(pages, columns=payload.reading_order == "columns")
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        return sha256(content).hexdigest(), resume_entries(
            segments, "Owner-imported résumé PDF", payload.extraction,
        )

    @router.post("/imports/resume-pdf/preview")
    def preview_pdf(payload: ResumePDF):
        _, entries = read_pdf(payload)
        return preview(entries)

    @router.post("/imports/resume-pdf", status_code=201)
    def import_pdf(payload: ResumePDF):
        source_hash, entries = read_pdf(payload)
        return store_resume("pdf", source_hash, entries, payload.extraction)

    return router
