from base64 import b64decode
from binascii import Error as Base64Error
from datetime import UTC, date, datetime
from hashlib import sha256
from io import BytesIO
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy import JSON, Column, ForeignKey, Integer, String, Table, cast, select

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


class ResumeText(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80000)]


class ResumePDF(BaseModel):
    encoded: str = Field(min_length=1, max_length=2_800_000)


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


def save_fact(connection, fact, record_id, revision, state, *, insert=False):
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
            return save_fact(conn, fact, row.id, revision + 1, state)

    @router.post("/imports/records", status_code=201)
    def import_records(payload: Import):
        with transaction(database(database_url())) as conn:
            return [
                save_fact(conn, fact, str(uuid4()), 1, "draft", insert=True)
                for fact in payload.records
            ]

    def import_resume_drafts(text, provenance):
        paragraphs = [line.strip() for line in text.splitlines() if line.strip()]
        if len(text) > 80000 or len(paragraphs) > 200 or any(
            len(line) > 16000 for line in paragraphs
        ):
            raise HTTPException(422, "Split the résumé into smaller batches")
        if not paragraphs:
            raise HTTPException(422, "No selectable résumé text was found")
        return import_records(Import(records=[
            Fact(kind="experience", title=f"Résumé line {index}", text=line,
                 provenance=provenance)
            for index, line in enumerate(paragraphs, 1)
        ]))

    @router.post("/imports/resume-text", status_code=201)
    def import_resume(payload: ResumeText):
        return import_resume_drafts(payload.text, "Owner-imported résumé text")

    @router.post("/imports/resume-pdf", status_code=201)
    def import_pdf(payload: ResumePDF):
        try:
            content = b64decode(payload.encoded, validate=True)
            if len(content) > 2_000_000 or not content.startswith(b"%PDF-"):
                raise ValueError
            reader = PdfReader(BytesIO(content), strict=True)
            if reader.is_encrypted or len(reader.pages) > 20:
                raise ValueError
            text = "\n".join(page.extract_text() for page in reader.pages)
        except (Base64Error, PdfReadError, ValueError, RecursionError):
            raise HTTPException(422, "Upload a readable, unencrypted PDF under 2 MB and 20 pages")
        return import_resume_drafts(text, "Owner-imported résumé PDF")

    return router
