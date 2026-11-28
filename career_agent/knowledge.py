from base64 import b64decode
from binascii import Error as Base64Error
from datetime import UTC, date, datetime
from hashlib import sha256
from io import BytesIO
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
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


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(default="", max_length=200)
    email: str = Field(default="", max_length=254, pattern=r"^(?:[^\s@]+@[^\s@]+\.[^\s@]+)?$")
    location: str = Field(default="", max_length=200)
    timezone: str = Field(default="UTC", max_length=80)
    target_roles: list[Label] = Field(default_factory=list, max_length=30)
    regions: list[Label] = Field(default_factory=list, max_length=30)
    work_mode: Literal["any", "remote", "hybrid", "onsite"] = "any"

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
    records: list[Fact] = Field(min_length=1, max_length=200)
    source_ids: list[UUID | None] | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def validate_source_ids(self):
        if self.source_ids is not None:
            ids = [ident for ident in self.source_ids if ident is not None]
            if len(self.source_ids) != len(self.records) or len(ids) != len(set(ids)):
                raise ValueError("Source IDs must align with records and be unique")
        return self


class ResumeText(BaseModel):
    text: Annotated[str, StringConstraints(min_length=1, max_length=80000)]


class ResumePDF(BaseModel):
    encoded: str = Field(min_length=1, max_length=2_800_000)


class ImportDecision(BaseModel):
    record_id: UUID
    revision: int = Field(ge=1)
    action: Literal["verify", "retire"]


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


def save_fact(connection, fact, record_id, revision, state, *, insert=False, notify=True):
    data = fact.model_dump(mode="json")
    fingerprint = sha256(fact.model_dump_json().encode()).hexdigest()
    if state != "retired" and connection.execute(select(records.c.id).where(
        records.c.fingerprint == fingerprint, records.c.id != record_id,
    )).first():
        raise HTTPException(409, "This career record already exists")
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


def apply_decision(conn, record_id, revision, action, *, notify=True):
    row = record_row(conn, record_id)
    if row.revision != revision or row.state == "retired":
        raise HTTPException(409, "Career record has changed or is retired")
    fact = Fact.model_validate(row.data)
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


def save_import(conn, format, source_hash, entries, *, source_ids=None):
    known = conn.execute(select(import_batches.c.id).where(
        import_batches.c.profile_id == 1, import_batches.c.format == format,
        import_batches.c.source_hash == source_hash,
    )).scalar_one_or_none()
    if known:
        raise HTTPException(409, "This source was already imported")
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
        result.append(save_fact(conn, fact, str(ident), 1, "draft", insert=True, notify=False))
        conn.execute(import_segments.insert().values(
            batch_id=batch_id, position=position, record_id=str(ident), source=source,
        ))
    bump_profile(conn)
    requeue_matches(conn)
    return result


def knowledge_router(owner):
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
                "entries": [{"position": row.position, "source": row.source, "record": view(row)}
                            for row in conn.execute(joined).mappings()],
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
            ) for item in ordered}
            bump_profile(conn)
            requeue_matches(conn)
            return [result[ident] for ident in ids]

    @router.post("/imports/records", status_code=201)
    def import_records(payload: Import):
        with transaction(database(database_url())) as conn:
            return save_import(
                conn, "json", sha256(payload.model_dump_json().encode()).hexdigest(),
                [(fact, fact.model_dump(mode="json")) for fact in payload.records],
                source_ids=payload.source_ids,
            )

    def import_resume_drafts(pages, format, source_hash, provenance):
        segments = [
            {"page": page if format == "pdf" else None, "line": line_number, "text": line}
            for page, text in enumerate(pages, 1)
            for line_number, line in enumerate(text.splitlines(), 1) if line.strip()
        ]
        if sum(map(len, pages)) > 80000 or len(segments) > 200 or any(
            len(segment["text"]) > 16000 for segment in segments
        ):
            raise HTTPException(422, "Split the résumé into smaller batches")
        if not segments:
            raise HTTPException(422, "No selectable résumé text was found")
        with transaction(database(database_url())) as conn:
            return save_import(conn, format, source_hash, [
                (Fact(kind="experience", title=f"Résumé line {index}", text=segment["text"],
                      provenance=provenance), segment)
                for index, segment in enumerate(segments, 1)
            ])

    @router.post("/imports/resume-text", status_code=201)
    def import_resume(payload: ResumeText):
        return import_resume_drafts(
            [payload.text], "text", sha256(payload.text.encode()).hexdigest(),
            "Owner-imported résumé text",
        )

    @router.post("/imports/resume-pdf", status_code=201)
    def import_pdf(payload: ResumePDF):
        try:
            content = b64decode(payload.encoded, validate=True)
            if len(content) > 2_000_000 or not content.startswith(b"%PDF-"):
                raise ValueError
            reader = PdfReader(BytesIO(content), strict=True)
            if reader.is_encrypted or len(reader.pages) > 20:
                raise ValueError
            pages = [page.extract_text() for page in reader.pages]
        except (Base64Error, PdfReadError, ValueError, RecursionError):
            raise HTTPException(422, "Upload a readable, unencrypted PDF under 2 MB and 20 pages")
        return import_resume_drafts(
            pages, "pdf", sha256(content).hexdigest(), "Owner-imported résumé PDF",
        )

    return router
