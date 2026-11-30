"""Claim durable form preparation tasks for the controlled demo worker."""

from base64 import b64decode
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from career_agent.browser import Field, FormChallenge
from career_agent.browser_broker import field_key
from career_agent.discovery import stamp
from career_agent.knowledge import Profile, profile_row, records
from career_agent.materials import (
    ScreeningQuestion,
    normalized_question,
    plan_answer,
    screening_subject,
    sensitive_screening,
)
from career_agent.review import (
    ReviewConflict,
    application,
    current_artifact,
    current_attempt,
    now_utc,
    record_event,
    snapshot,
    stage,
    transition,
)
from career_agent.storage import outbox, transaction


def mapping_fields(frozen):
    form = frozen.get("form") or {}
    return {
        field["name"]: Field(**field)
        for field in form.get("schema", [])
        if field["name"] in form.get("unresolved", ())
        and 1 <= len(field["name"]) <= 200
        and field["name"] not in {"name", "email", "resume"}
        and 1 <= len(field["label"].strip()) <= 500
        and field["kind"] in {"text", "textarea", "select-one"}
        and not sensitive_screening(field["label"])
        and (screening_subject(field["label"]) or normalized_question(field["label"]) in {
            "tools", "tools used", "skills", "technical skills", "experience details",
        })
    }


def mapped_answer(field, binding, job, bank, evidence, today):
    if binding["schema"] != field_key(field) or field.max_length == 0:
        return None
    answer = next((row for row in bank if row.id == binding["answer_id"]
                   and row.revision == binding["answer_revision"]), None)
    if not answer or not answer.data.get("evidence_ids"):
        return None
    title = answer.data["title"]
    if sensitive_screening(title) or not (
        screening_subject(title) or normalized_question(title).startswith("what did you use to ")
    ):
        return None
    question = ScreeningQuestion(question=title, max_length=min(field.max_length or 1500, 16000))
    result = plan_answer(question, job, [answer], evidence, today)
    value = result.get("value")
    if not value or (field.kind == "select-one" and value not in field.options):
        return None
    return {**result, "question": field.label, "source": "owner_field_mapping"}


def requeue_controlled(engine, ident, version, snapshot_id, now, *, mapping=None):
    with transaction(engine) as conn:
        row = application(conn, ident)
        if (not row or row.data["version"] != version or row.data["snapshot_id"] != snapshot_id
                or row.status not in {"held", "ready_for_review", "pending_review"}):
            raise ReviewConflict("This application version cannot be prepared again")
        frozen = snapshot(conn, snapshot_id)
        attempt = current_attempt(conn, row.id)
        if frozen["adapter"] != "controlled" or attempt:
            raise ReviewConflict("This application cannot be prepared again")
        artifact = current_artifact(conn, frozen["artifact_id"])
        task = conn.execute(select(outbox.c.data).where(
            outbox.c.id == f"prepare:{artifact.id}",
        )).scalar_one_or_none()
        mappings = dict((task or {}).get("field_mappings", {}))
        if mapping:
            field = mapping_fields(frozen).get(mapping["field"])
            if row.status != "held" or field is None:
                raise ReviewConflict("This field is unavailable for an owner mapping")
            bank, evidence = verified_answers(conn)
            binding = {
                "schema": field_key(field), "answer_id": mapping["answer_id"],
                "answer_revision": mapping["answer_revision"],
            }
            if not mapped_answer(field, binding, artifact.posting, bank, evidence, now.date()):
                raise ReviewConflict("The verified answer cannot be reused for this field")
            mappings[field.name] = binding
        held = transition(conn, row, "held", now, review_started_at=None, deadline=None,
                          reminder_sent=False, reason="Waiting for form preparation")
        changed = conn.execute(outbox.update().where(
            outbox.c.id == f"prepare:{artifact.id}",
            outbox.c.status.in_(("prepared", "held", "dead", "obsolete")),
        ).values(status="queued", data={
            "type": "controlled_preparation", "artifact_id": artifact.id, "due": stamp(now),
            "queued_at": stamp(now),
            "tries": 0, "application_id": row.id, "application_version": held["version"],
            "field_mappings": mappings,
        }))
        if changed.rowcount != 1:
            raise ReviewConflict("Preparation is already queued or unavailable")
        conn.execute(outbox.update().where(
            outbox.c.data["snapshot_id"].as_string() == snapshot_id,
            outbox.c.data["type"].as_string() == "review_notice",
            outbox.c.status.in_(("queued", "notifying")),
        ).values(status="obsolete"))
        return held


def verified_answers(conn):
    verified = conn.execute(select(records).where(
        records.c.profile_id == 1, records.c.state == "verified",
    )).mappings().all()
    return (
        [entry for entry in verified if entry.kind == "answer"],
        {entry.id: entry.revision for entry in verified if entry.kind not in {"bullet", "answer"}},
    )


def prepare_controlled_once(engine, adapter, browser, now=now_utc):
    start = now()
    with transaction(engine) as conn:
        task = conn.execute(select(outbox).where(
            outbox.c.status.in_(("queued", "preparing")),
            outbox.c.data["type"].as_string() == "controlled_preparation",
            outbox.c.data["due"].as_string() <= stamp(start),
        ).order_by(outbox.c.data["due"].as_string(), outbox.c.id).limit(1)).mappings().first()
        if not task:
            return False
        try:
            validate_retry(conn, task.data)
            artifact = current_artifact(conn, task.data["artifact_id"])
        except ReviewConflict:
            conn.execute(outbox.update().where(outbox.c.id == task.id).values(status="obsolete"))
            return True
        if (artifact.source != "fixture"
                or artifact.posting.get("fixture_profile_revision") != artifact.profile_revision
                or not adapter.accepts(artifact.posting.get("url"))):
            conn.execute(outbox.update().where(outbox.c.id == task.id).values(status="obsolete"))
            return True
        tries = task.data["tries"]
        if tries >= 3:
            reason = "Preparation worker lease expired"
            try:
                stage(conn, artifact.id, start, mode="demo", hold_reason=reason)
            except ReviewConflict:
                pass
            conn.execute(outbox.update().where(outbox.c.id == task.id).values(
                status="dead", data={**task.data, "reason": reason},
            ))
            record_event(conn, "preparation.failed", None, start, job_id=artifact.job_id)
            return True
        lease = str(uuid4())
        data = {**task.data, "tries": tries + 1}
        conn.execute(outbox.update().where(outbox.c.id == task.id).values(
            status="preparing", data={
                **data, "lease": lease, "due": stamp(start + timedelta(minutes=1)),
            },
        ))
        profile = Profile.model_validate(profile_row(conn).data)
        bank, evidence = verified_answers(conn)
    answers = {}

    def resolve(field):
        label = field.label.strip()
        if not 1 <= len(label) <= 500 or field.max_length == 0:
            return None
        binding = data.get("field_mappings", {}).get(field.name)
        if binding:
            result = mapped_answer(field, binding, artifact.posting, bank, evidence, start.date())
            if not result:
                result = {"question": label, "status": "held",
                          "reason": "The field mapping needs owner review"}
        else:
            question = ScreeningQuestion(question=label,
                                         max_length=min(field.max_length or 1500, 16000))
            result = plan_answer(question, artifact.posting, bank, evidence, start.date())
        answers[field.name] = {**result, "field": field.name}
        return result.get("value")

    status = "prepared"
    reason = None
    form = None
    try:
        form = adapter.prepare(browser, {"name": profile.name, "email": profile.email},
                               b64decode(artifact.data["pdf"]), artifact.data["pdf_sha256"],
                               answer=resolve)
        if form.unresolved:
            status, reason = "held", "Required form fields need review"
    except FormChallenge:
        status, reason = "held", "The portal requires authentication or owner interaction"
    except ValueError:
        status, reason = "held", "The form or planned upload did not pass validation"
    except Exception:
        status = "dead" if data["tries"] >= 3 else "queued"
        reason = "The controlled browser could not prepare this form"

    end = now()
    with transaction(engine) as conn:
        current = conn.execute(select(outbox).where(outbox.c.id == task.id)).mappings().first()
        if (not current or current.status != "preparing" or current.data.get("lease") != lease
                or current.data["due"] <= stamp(end)):
            return True
        if status in {"prepared", "held", "dead"}:
            try:
                validate_retry(conn, data)
                visible = {field["name"] for field in form.schema} if form else set()
                if form and not form.schema:
                    visible = {*form.fields, *form.unresolved}
                current_answers = [
                    answer for name, answer in answers.items() if name in visible
                    and (name in form.unresolved or answer.get("value") == form.fields.get(name))
                ]
                stage(conn, artifact.id, end, prepared=form, mode="demo", hold_reason=reason,
                      materials={"answers": current_answers})
            except ReviewConflict:
                status = "obsolete"
                reason = "The application changed during preparation"
        if reason:
            data["reason"] = reason
        if status == "queued":
            data["due"] = stamp(end + timedelta(minutes=2 ** data["tries"]))
        if status in {"held", "dead"}:
            record_event(conn, "preparation." + status, None, end, job_id=artifact.job_id)
        conn.execute(outbox.update().where(outbox.c.id == task.id).values(status=status, data=data))
    return True


def validate_retry(conn, data):
    if ident := data.get("application_id"):
        row = application(conn, ident)
        if not row or row.status != "held" or row.data["version"] != data["application_version"]:
            raise ReviewConflict("The owner changed the application during preparation")
