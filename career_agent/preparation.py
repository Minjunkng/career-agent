"""Claim durable form preparation tasks for the controlled demo worker."""

from base64 import b64decode
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from career_agent.discovery import stamp
from career_agent.knowledge import Profile, profile_row, records
from career_agent.materials import ScreeningQuestion, plan_answer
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


def requeue_controlled(engine, ident, version, snapshot_id, now):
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
        held = transition(conn, row, "held", now, review_started_at=None, deadline=None,
                          reminder_sent=False, reason="Waiting for form preparation")
        changed = conn.execute(outbox.update().where(
            outbox.c.id == f"prepare:{artifact.id}",
            outbox.c.status.in_(("prepared", "held", "dead", "obsolete")),
        ).values(status="queued", data={
            "type": "controlled_preparation", "artifact_id": artifact.id, "due": stamp(now),
            "queued_at": stamp(now),
            "tries": 0, "application_id": row.id, "application_version": held["version"],
        }))
        if changed.rowcount != 1:
            raise ReviewConflict("Preparation is already queued or unavailable")
        conn.execute(outbox.update().where(
            outbox.c.data["snapshot_id"].as_string() == snapshot_id,
            outbox.c.data["type"].as_string() == "review_notice",
            outbox.c.status.in_(("queued", "notifying")),
        ).values(status="obsolete"))
        return held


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
        verified = conn.execute(select(records).where(
            records.c.profile_id == 1, records.c.state == "verified",
        )).mappings().all()

    bank = [entry for entry in verified if entry.kind == "answer"]
    evidence = {entry.id: entry.revision for entry in verified
                if entry.kind not in {"bullet", "answer"}}
    answers = []

    def resolve(field):
        label = field.label.strip()
        if not 1 <= len(label) <= 500 or field.max_length == 0:
            return None
        question = ScreeningQuestion(question=label,
                                     max_length=min(field.max_length or 1500, 16000))
        result = plan_answer(question, artifact.posting, bank, evidence, start.date())
        answers.append({**result, "field": field.name})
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
    except ValueError:
        status, reason = "held", "The form or planned upload did not pass validation"
    except Exception:
        status = "dead" if data["tries"] >= 3 else "queued"
        reason = "The controlled browser could not prepare this form"

    end = now()
    with transaction(engine) as conn:
        current = conn.execute(select(outbox).where(outbox.c.id == task.id)).mappings().one()
        if (current.status != "preparing" or current.data.get("lease") != lease
                or current.data["due"] <= stamp(end)):
            return True
        if status in {"prepared", "held", "dead"}:
            try:
                validate_retry(conn, data)
                stage(conn, artifact.id, end, prepared=form, mode="demo", hold_reason=reason,
                      materials={"answers": answers})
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
