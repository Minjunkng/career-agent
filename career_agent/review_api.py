import os
from hashlib import sha256
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from career_agent.documents import artifacts
from career_agent.drafting import (
    DraftBudgetExhausted,
    DraftUnavailable,
    configured_drafting,
    drafts_enabled,
    select_drafts,
)
from career_agent.import_ai import imports_enabled
from career_agent.knowledge import records
from career_agent.matching import configured_budget
from career_agent.materials import PreviewRequest, Question, normalized_question, preview_package
from career_agent.preparation import mapping_fields, requeue_controlled
from career_agent.review import (
    ReviewConflict,
    application,
    current_artifact,
    decide,
    enqueue_channel_test,
    now_utc,
    policy,
    snapshot,
    stage,
    transition,
    update_policy,
)
from career_agent.storage import applications, database, database_url, events, transaction
from career_agent.worker_health import operation_status


class Decision(BaseModel):
    version: int = Field(ge=1)
    snapshot_id: str
    action: Literal["approve", "hold", "reject"]


class PolicyChange(BaseModel):
    revision: int = Field(ge=0)
    auto_submit: bool
    paused: bool


class Outcome(BaseModel):
    version: int = Field(ge=1)
    outcome: Literal["submitted_manually", "interview", "rejected", "offer", "withdrawn"]


class FieldMapping(BaseModel):
    field: str = Field(min_length=1, max_length=200)
    answer_id: UUID
    answer_revision: int = Field(ge=1)


class PrepareAgain(BaseModel):
    version: int = Field(ge=1)
    snapshot_id: str
    mapping: FieldMapping | None = None


class ManualAnswer(BaseModel):
    question: Question
    value: str = Field(min_length=1, max_length=16000)


class ManualMaterials(PreviewRequest):
    version: int = Field(ge=1)
    artifact_id: str
    cover_letter_text: str | None = Field(default=None, max_length=12000)
    edited_answers: list[ManualAnswer] = Field(default_factory=list, max_length=30)
    use_ai: bool = False


def describe_form_changes(previous, current):
    if not previous or not current:
        return None
    before = {field["name"]: field for field in previous.get("schema", [])}
    after = {field["name"]: field for field in current.get("schema", [])}
    earlier = previous["fields"]
    later = current["fields"]
    return {
        "schema_changed": previous["fingerprint"] != current["fingerprint"],
        "added": sorted(after.keys() - before.keys()) if before else [],
        "removed": sorted(before.keys() - after.keys()) if after else [],
        "changed": sorted(name for name in before.keys() & after.keys()
                          if before[name] != after[name]),
        "values_changed": sorted(name for name in earlier.keys() | later.keys()
                                 if earlier.get(name) != later.get(name)),
    }


def manual_artifact(conn, ident, body):
    row = application(conn, ident)
    if not row or row.data["version"] != body.version:
        raise ReviewConflict("The application changed")
    if row.status not in {"manual", "held"} or (
        snapshot(conn, row.data["snapshot_id"])["adapter"] != "manual"
    ):
        raise ReviewConflict("Only manual handoffs can be revised here")
    artifact = current_artifact(conn, body.artifact_id)
    if artifact.job_id != row.job_id:
        raise ReviewConflict("The résumé belongs to a different job")
    return artifact


def owner_edits(body, package):
    questions = {normalized_question(field.question): field for field in body.questions}
    edits = {normalized_question(field.question): field.value.strip()
             for field in body.edited_answers}
    if (len(edits) != len(body.edited_answers) or len(questions) != len(body.questions)
            or any(key not in questions or not value or len(value) > questions[key].max_length
                   for key, value in edits.items())):
        raise ReviewConflict("Each edited answer must fit a unique listed question")
    if body.cover_letter_text and (letter := body.cover_letter_text.strip()):
        package["cover_letter"] = {"text": letter, "status": "owner_edit",
                                   "sha256": sha256(letter.encode()).hexdigest()}
    for index, answer in enumerate(package["answers"]):
        key = normalized_question(answer["question"])
        if key in edits:
            package["answers"][index] = {"question": answer["question"],
                                         "status": "owner_edit", "value": edits[key]}


def review_router(owner, mode):
    router = APIRouter(prefix="/api", dependencies=[owner])

    @router.get("/applications")
    def list_applications(response: Response, offset: int = 0):
        if offset < 0:
            raise HTTPException(422, "Invalid offset")
        response.headers["Cache-Control"] = "no-store"
        with database(database_url()).connect() as conn:
            rows = conn.execute(select(applications).order_by(
                applications.c.data["created_at"].as_string().desc(), applications.c.id,
            ).offset(offset).limit(50)).mappings()
            return [{"id": row.id, "job_id": row.job_id, "status": row.status, **row.data}
                    for row in rows]

    @router.get("/applications/{ident}")
    def read_application(ident: str, response: Response):
        response.headers["Cache-Control"] = "no-store"
        with database(database_url()).connect() as conn:
            row = application(conn, ident)
            if not row:
                raise HTTPException(404, "Application not found")
            frozen = snapshot(conn, row.data["snapshot_id"])
            evidence = conn.execute(select(artifacts.c.data["verified_claims"]).where(
                artifacts.c.id == frozen["artifact_id"], artifacts.c.job_id == row.job_id,
                artifacts.c.data["pdf_sha256"].as_string() == frozen["pdf_sha256"],
            )).scalar_one_or_none() or []
            previous_form = None
            previous_id = frozen.get("previous_form_snapshot_id")
            if previous_id:
                previous_form = snapshot(conn, previous_id).get("form")
            return {
                "id": row.id, "job_id": row.job_id, "status": row.status, **row.data,
                "snapshot": frozen, "resume_evidence": evidence,
                "form_changes": describe_form_changes(previous_form, frozen.get("form")),
                "mappable_fields": [
                    {"name": field.name, "label": field.label.strip()}
                    for field in mapping_fields(frozen).values()
                ] if row.status == "held" and frozen["adapter"] == "controlled" else [],
            }

    @router.post("/applications/{ident}/decision")
    def take_decision(ident: str, body: Decision):
        if body.action == "approve" and mode != "demo":
            raise HTTPException(409, "Approval is restricted to the controlled test portal")
        try:
            return decide(
                database(database_url()), ident, body.version, body.snapshot_id, body.action,
                now_utc(),
            )
        except ReviewConflict as error:
            raise HTTPException(409, str(error)) from None

    @router.post("/applications/{ident}/materials")
    def revise_manual_materials(ident: str, body: ManualMaterials):
        engine = database(database_url())
        try:
            with transaction(engine) as conn:
                artifact = manual_artifact(conn, ident, body)
                verified = conn.execute(select(records).where(
                    records.c.profile_id == 1, records.c.state == "verified",
                )).mappings().all()
                day = now_utc().date()
                evidence = {fact.id: fact.revision for fact in verified
                            if fact.kind not in {"bullet", "answer"}}
                package = preview_package(
                    body, artifact.data, artifact.posting,
                    [fact for fact in verified if fact.kind == "answer"],
                    evidence, day,
                )
                owner_edits(body, package)
                if not body.use_ai:
                    stage(conn, body.artifact_id, now_utc(), materials=package)
                    return {"id": ident, "status": "manual"}
            provider, budget = configured_drafting(mode)
            select_drafts(
                engine, provider, budget, package, body.questions, artifact.posting,
                evidence,
            )
            with transaction(engine) as conn:
                manual_artifact(conn, ident, body)
                now = now_utc()
                if now.date() != day:
                    raise ReviewConflict("Retry to recheck screening answer expiry")
                stage(conn, body.artifact_id, now, materials=package)
            return {"id": ident, "status": "manual"}
        except ReviewConflict as error:
            raise HTTPException(409, str(error)) from None
        except DraftBudgetExhausted as error:
            raise HTTPException(429, str(error)) from None
        except DraftUnavailable as error:
            raise HTTPException(503, str(error)) from None

    @router.post("/applications/{ident}/prepare")
    def prepare_again(ident: str, body: PrepareAgain):
        if mode != "demo":
            raise HTTPException(409, "Form preparation is restricted to the controlled test portal")
        try:
            return requeue_controlled(database(database_url()), ident, body.version,
                                      body.snapshot_id, now_utc(),
                                      mapping=body.mapping.model_dump(mode="json")
                                      if body.mapping else None)
        except ReviewConflict as error:
            raise HTTPException(409, str(error)) from None

    @router.put("/applications/{ident}/outcome")
    def update_outcome(ident: str, body: Outcome):
        with transaction(database(database_url())) as conn:
            row = application(conn, ident)
            if not row or row.data["version"] != body.version:
                raise HTTPException(409, "The application changed")
            if row.status not in {"manual", "submitted"}:
                raise HTTPException(409, "Outcome updates require manual handoff or confirmation")
            now = now_utc()
            marked_at = row.data.get("submitted_manually_at")
            if row.status == "manual" and not marked_at:
                marked_at = now.isoformat()
            return transition(conn, row, row.status, now, outcome=body.outcome,
                              submitted_manually_at=marked_at)

    @router.get("/review-policy")
    def read_policy():
        with database(database_url()).connect() as conn:
            current = policy(conn)
            return {
                **current, "controlled": mode == "demo",
                "auto_submit": mode == "demo" and current["auto_submit"],
            }

    @router.put("/review-policy")
    def write_policy(body: PolicyChange):
        try:
            return update_policy(
                database(database_url()), body.revision, auto_submit=body.auto_submit,
                paused=body.paused, mode=mode,
            )
        except ReviewConflict as error:
            raise HTTPException(409, str(error)) from None

    @router.get("/activity")
    def recent_activity(response: Response):
        response.headers["Cache-Control"] = "no-store"
        with database(database_url()).connect() as conn:
            return [
                {"id": row.id, "kind": row.kind, **row.data}
                for row in conn.execute(select(events).order_by(events.c.id.desc()).limit(50))
                .mappings()
            ]

    @router.post("/operations/notification-test", status_code=202)
    def test_notification():
        if not enqueue_channel_test(database(database_url()), now_utc()):
            raise HTTPException(409, "A notification test was already requested this UTC hour")
        return {"status": "queued"}

    @router.get("/operations")
    def read_operations(response: Response):
        response.headers["Cache-Control"] = "no-store"
        api_limits = None
        api_models = {}
        owner_tasks = [
            task for task, enabled in (
                ("material-drafting", drafts_enabled(mode)),
                ("resume-evidence-extraction", imports_enabled(mode)),
            ) if enabled
        ]
        if os.getenv("OPENAI_API_KEY"):
            for task in owner_tasks:
                try:
                    budget = configured_budget(task)
                except ValueError:
                    continue
                if budget.model:
                    api_limits = budget.public_limits()
                    api_models[task] = budget.public_model()
        with database(database_url()).connect() as conn:
            status = operation_status(conn, now_utc(), api_limits=api_limits, api_models=api_models)
            return {**status, "ai_drafting_enabled": drafts_enabled(mode),
                    "owner_ai_configured": (len(api_models) == len(owner_tasks)
                                            if owner_tasks else None)}

    return router
