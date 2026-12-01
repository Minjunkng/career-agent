"""Application snapshots, decisions, delivery and controlled submission intents."""

from base64 import b64decode
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import JSON, Column, ForeignKey, Index, String, Table, case, cast, func, or_, select

from career_agent.discovery import stamp
from career_agent.documents import artifacts
from career_agent.knowledge import profile_row
from career_agent.matching import active_match_config
from career_agent.public_forms import greenhouse_plan, inspect_greenhouse
from career_agent.storage import (
    applications,
    events,
    job_versions,
    jobs,
    metadata,
    outbox,
    snapshots,
    transaction,
    workspace,
)
from career_agent.vacancies import (
    ats_posting_key,
    digest,
    posting_detail_hold,
    requisition_key,
    vacancy_key,
)

attempts = Table(
    "submission_attempts", metadata,
    Column("id", String(36), primary_key=True),
    Column("application_id", ForeignKey("applications.id"), nullable=False),
    Column("snapshot_id", ForeignKey("snapshots.id"), nullable=False, unique=True),
    Column("state", String(25), nullable=False),
    Column("data", JSON, nullable=False),
)
Index("uq_submission_attempts_active_application", attempts.c.application_id, unique=True,
      sqlite_where=attempts.c.state != "void", postgresql_where=attempts.c.state != "void")
DEFAULT_POLICY = {"revision": 0, "auto_submit": False, "paused": False}
WINDOW = timedelta(hours=24)
REMINDER = timedelta(hours=2)
SEND_GRACE = timedelta(hours=2)
PRE_SEND = {"ready_for_review", "pending_review", "approved", "held", "manual"}
CONTROLLED_DAILY_LIMIT = 5


class ReviewConflict(ValueError):
    pass


class DuplicateVacancy(ReviewConflict):
    pass


def now_utc():
    return datetime.now(UTC)


def policy(conn):
    data = conn.execute(select(workspace.c.data).where(workspace.c.id == 1)).scalar_one()
    return {**DEFAULT_POLICY, **data.get("review_policy", {})}


def record_event(conn, kind, application_id, now, **details):
    conn.execute(events.insert().values(kind=kind, data={
        "application_id": application_id, "at": stamp(now), **details,
    }))


def update_policy(engine, revision, *, auto_submit, paused, mode):
    if mode != "demo" and auto_submit:
        raise ReviewConflict("Automatic submission is restricted to the controlled test portal")
    with transaction(engine) as conn:
        current = policy(conn)
        if current["revision"] != revision:
            raise ReviewConflict("The review policy changed")
        if (current["auto_submit"], current["paused"]) == (auto_submit, paused):
            return current
        new = {"revision": revision + 1, "auto_submit": auto_submit, "paused": paused}
        data = conn.execute(select(workspace.c.data).where(workspace.c.id == 1)).scalar_one()
        conn.execute(workspace.update().where(workspace.c.id == 1).values(
            data={**data, "review_policy": new},
        ))
        record_event(conn, "review.policy_changed", None, now_utc(), revision=new["revision"])
        return new


def application(conn, ident):
    return conn.execute(select(applications).where(applications.c.id == ident)).mappings().first()


def snapshot(conn, ident):
    return conn.execute(select(snapshots.c.data).where(snapshots.c.id == ident)).scalar_one()


def current_attempt(conn, application_id):
    return conn.execute(select(attempts).where(
        attempts.c.application_id == application_id, attempts.c.state != "void",
    )).mappings().first()


def transition(conn, row, status, now, **changes):
    data = {**row.data, **changes, "version": row.data["version"] + 1, "updated_at": stamp(now)}
    conn.execute(applications.update().where(applications.c.id == row.id).values(
        status=status, data=data,
    ))
    record_event(conn, "application." + status, row.id, now, version=data["version"])
    return {"id": row.id, "job_id": row.job_id, "status": status, **data}


def enqueue_notice(conn, row_id, snapshot_id, kind, due):
    conn.execute(outbox.insert().values(
        id=f"review:{snapshot_id}:{kind}", status="queued", data={
            "type": "review_notice", "kind": kind, "application_id": row_id,
            "snapshot_id": snapshot_id, "due": stamp(due), "queued_at": stamp(due), "tries": 0,
        },
    ))


def current_artifact(conn, artifact_id):
    row = conn.execute(
        select(artifacts, jobs.c.data.label("posting"), jobs.c.source,
               jobs.c.version.label("current_job_version"))
        .join(jobs, artifacts.c.job_id == jobs.c.id)
        .where(artifacts.c.id == artifact_id, artifacts.c.status == "ready"),
    ).mappings().first()
    if (not row or not row.posting["open"] or posting_detail_hold(row.posting)
            or row.current_job_version != row.job_version
            or row.profile_revision != profile_row(conn).revision):
        raise ReviewConflict("A current ready résumé is required")
    active = active_match_config(conn, row.source == "fixture")
    if active and row.data.get("assessment_config") != active:
        raise ReviewConflict("The matching configuration changed")
    return row


def stage(conn, artifact_id, now, *, prepared=None, materials=None, mode="live_dry_run",
          hold_reason=None, manual_form=None):
    """Freeze bytes by reference to the immutable artifact and store exact form values."""
    row = current_artifact(conn, artifact_id)
    controlled = prepared is not None or hold_reason is not None
    if controlled and (mode != "demo" or row.source != "fixture" or (
        not hold_reason and (prepared.unresolved
                             or prepared.upload_fingerprint != row.data["pdf_sha256"]
                             or any(answer.get("status") != "approved_reuse"
                                    for answer in (materials or {}).get("answers", [])))
    )):
        raise ReviewConflict("Controlled preparation is incomplete or unavailable for this job")
    existing = conn.execute(select(applications).where(
        applications.c.job_id == row.job_id,
    )).mappings().first()
    canonical = vacancy_key(row.posting, row.job_id, row.source)
    requisition = requisition_key(row.posting)
    ats_posting = ats_posting_key(row.posting, row.source)
    same_url = snapshots.c.data["vacancy_key"].as_string() == canonical
    other_requisition = snapshots.c.data["requisition_key"].as_string()
    query = select(applications.c.id).join(
        snapshots, snapshots.c.id == applications.c.data["snapshot_id"].as_string(),
    ).where(applications.c.job_id != row.job_id)
    if ats_posting:
        query = query.where(or_(same_url, other_requisition == requisition)
                            if requisition else same_url)
    elif requisition:
        query = query.where(or_(other_requisition == requisition,
                                same_url & other_requisition.is_(None)))
    else:
        query = query.where(same_url)
    duplicate = conn.execute(query.limit(1)).first()
    if not duplicate and ats_posting:
        prior_postings = conn.execute(select(
            snapshots.c.data["job_url"].as_string().label("url"), jobs.c.source,
            job_versions.c.data.label("original"),
        ).select_from(snapshots).join(
            applications, snapshots.c.id == applications.c.data["snapshot_id"].as_string(),
        ).join(jobs, jobs.c.id == applications.c.job_id).outerjoin(
            job_versions, (job_versions.c.job_id == applications.c.job_id)
            & (job_versions.c.version == snapshots.c.data["job_version"].as_integer()),
        ).where(applications.c.job_id != row.job_id,
                snapshots.c.data["ats_posting_key"].as_string().is_(None))).mappings()
        duplicate = any(
            ats_posting_key({**(prior.original or {}), "url": prior.url}, prior.source)
            == ats_posting
            for prior in prior_postings
        )
    if not duplicate and requisition:
        old_postings = conn.execute(select(job_versions.c.data).select_from(applications).join(
            snapshots, snapshots.c.id == applications.c.data["snapshot_id"].as_string(),
        ).join(job_versions, (job_versions.c.job_id == applications.c.job_id) & (
            job_versions.c.version == snapshots.c.data["job_version"].as_integer()
        )).where(applications.c.job_id != row.job_id, other_requisition.is_(None))).scalars()
        duplicate = any(requisition_key(posting) == requisition for posting in old_postings)
    if duplicate:
        raise DuplicateVacancy("This vacancy already has an application")
    if existing and (existing.status not in {"manual", "held"} or existing.data.get("outcome")):
        raise ReviewConflict("This job already has an application or terminal decision")
    if existing and current_attempt(conn, existing.id):
        raise ReviewConflict("This job already has a submission intent")
    ident = existing.id if existing else str(uuid4())
    snap = str(uuid4())
    status = "held" if hold_reason else ("ready_for_review" if controlled else "manual")
    data = {
        "version": 1, "snapshot_id": snap, "title": row.posting["title"],
        "employer": row.posting.get("employer", ""), "created_at": stamp(now),
        "review_started_at": None, "deadline": None, "reminder_sent": False,
        "outcome": None, "receipt": None, "reason": hold_reason, "decision": None,
    }
    if not existing:
        conn.execute(applications.insert().values(
            id=ident, job_id=row.job_id, status=status, data=data,
        ))
    payload = {
        "artifact_id": artifact_id, "pdf_sha256": row.data["pdf_sha256"],
        "tex_sha256": row.data["tex_sha256"], "job_version": row.job_version,
        "profile_revision": row.profile_revision,
        "job_url": row.posting.get("employer_url") or row.posting.get("url"),
        "source_url": row.posting.get("url"),
        "policy_revision": policy(conn)["revision"],
        "vacancy_key": canonical,
        "form": asdict(prepared or manual_form) if prepared or manual_form else None,
        "materials": materials or {}, "created_at": stamp(now),
        "adapter": "controlled" if controlled else "manual",
    }
    if requisition:
        payload["requisition_key"] = requisition
    if ats_posting:
        payload["ats_posting_key"] = ats_posting
    if existing:
        prior_id = existing.data["snapshot_id"]
        prior = snapshot(conn, prior_id)
        previous_form_id = prior_id if prior.get("form") else prior.get("previous_form_snapshot_id")
        if previous_form_id:
            payload["previous_form_snapshot_id"] = previous_form_id
    conn.execute(snapshots.insert().values(id=snap, application_id=ident, data={
        **payload, "hash": digest(payload),
    }))
    if existing:
        transition(conn, existing, status, now, **{k: v for k, v in data.items() if k != "version"})
    else:
        record_event(conn, "application." + status, ident, now, version=1)
    if not hold_reason:
        enqueue_notice(conn, ident, snap, "ready" if controlled else "manual", now)
    return ident


def stage_manual_once(engine, now, public_client=None):
    with engine.connect() as conn:
        owner = profile_row(conn)
        active = active_match_config(conn, False)
        candidate = conn.execute(
            select(artifacts.c.id, artifacts.c.job_id, jobs.c.version,
                   jobs.c.data.label("posting"), jobs.c.source)
            .join(jobs, artifacts.c.job_id == jobs.c.id)
            .outerjoin(applications, applications.c.job_id == jobs.c.id).where(
                artifacts.c.status == "ready", jobs.c.data["open"].as_boolean().is_(True),
                artifacts.c.job_version == jobs.c.version,
                artifacts.c.profile_revision == owner.revision,
                func.coalesce(jobs.c.data["source_listed"].as_boolean(), True).is_(True),
                func.coalesce(jobs.c.data["listing_only"].as_boolean(), False).is_(False),
                func.coalesce(jobs.c.data["location_conflict"].as_boolean(), False).is_(False),
                jobs.c.data["fixture_profile_revision"].as_integer().is_(None),
                artifacts.c.data["assessment_config"].as_string() == active if active else True,
                applications.c.id.is_(None),
                ~select(outbox.c.id).where(
                    outbox.c.id == ("manual-stage:" + artifacts.c.job_id + ":"
                                    + cast(jobs.c.version, String)),
                ).exists(),
            ).order_by(artifacts.c.data["generated_at"].as_string().asc().nulls_last(),
                       artifacts.c.id).limit(1),
        ).first()
    if not candidate:
        return False
    raw = (inspect_greenhouse(public_client, candidate.posting, candidate.source)
           if public_client is not None else None)
    with transaction(engine) as conn:
        if conn.execute(select(applications.c.id).where(
            applications.c.job_id == candidate.job_id,
        )).first():
            return True
        try:
            form = materials = None
            if raw:
                artifact = current_artifact(conn, candidate.id)
                try:
                    form, materials = greenhouse_plan(conn, artifact.posting, raw, now)
                except (ValueError, KeyError, TypeError, AttributeError):
                    pass
            stage(conn, candidate.id, now, manual_form=form, materials=materials)
        except DuplicateVacancy:
            task_id = f"manual-stage:{candidate.job_id}:{candidate.version}"
            if not conn.execute(select(outbox.c.id).where(outbox.c.id == task_id)).first():
                conn.execute(outbox.insert().values(
                    id=task_id, status="duplicate", data={
                        "type": "manual_handoff_duplicate", "job_id": candidate.job_id,
                    },
                ))
                record_event(conn, "application.duplicate_alias", None, now,
                             job_id=candidate.job_id)
        except ReviewConflict:
            pass
        return True


def freshness(conn, frozen, now):
    try:
        row = current_artifact(conn, frozen["artifact_id"])
    except ReviewConflict:
        return "The posting or evidence changed"
    if (row.job_version != frozen["job_version"]
            or row.profile_revision != frozen["profile_revision"]
            or (row.posting.get("employer_url") or row.posting.get("url")) != frozen["job_url"]):
        return "The posting or evidence changed"
    payload = {key: value for key, value in frozen.items() if key != "hash"}
    if digest(payload) != frozen["hash"]:
        return "Snapshot integrity check failed"
    for answer in frozen["materials"].get("answers", []):
        expiry = answer.get("valid_until")
        if (answer.get("status") != "approved_reuse"
                or (expiry and date.fromisoformat(expiry) < now.date())):
            return "A screening answer needs review"
    pdf = b64decode(row.data["pdf"])
    if (sha256(pdf).hexdigest() != frozen["pdf_sha256"]
            or sha256(row.data["tex"].encode()).hexdigest() != frozen["tex_sha256"]):
        return "Artifact integrity check failed"
    return None


def invalidate_one(engine, now):
    with transaction(engine) as conn:
        profile = profile_row(conn)
        live = active_match_config(conn, False)
        demo = active_match_config(conn, True)
        config = case((jobs.c.source == "fixture", demo), else_=live)
        row = conn.execute(select(applications).join(jobs, applications.c.job_id == jobs.c.id)
                           .join(snapshots, snapshots.c.id ==
                                 applications.c.data["snapshot_id"].as_string())
                           .outerjoin(artifacts, artifacts.c.id ==
                                      snapshots.c.data["artifact_id"].as_string()).where(
            applications.c.status.in_(("manual", "ready_for_review", "pending_review", "approved")),
            or_(
                jobs.c.data["open"].as_boolean().is_not(True),
                jobs.c.version != snapshots.c.data["job_version"].as_integer(),
                snapshots.c.data["profile_revision"].as_integer() != profile.revision,
                config.is_not(None) & artifacts.c.data["assessment_config"].as_string()
                .is_distinct_from(config),
            ),
        ).limit(1)).mappings().first()
        if not row:
            return False
        transition(conn, row, "held", now, reason="The posting or evidence changed")
        return True


def decide(engine, ident, version, snapshot_id, action, now):
    with transaction(engine) as conn:
        row = application(conn, ident)
        if not row or row.data["version"] != version or row.data["snapshot_id"] != snapshot_id:
            raise ReviewConflict("The application or reviewed version changed")
        if row.status == "submitting" and action in {"hold", "reject"}:
            result = conn.execute(attempts.update().where(
                attempts.c.application_id == row.id, attempts.c.state == "claimed",
            ).values(state="void"))
            if result.rowcount != 1:
                raise ReviewConflict("Submission has entered its send boundary")
        elif row.status not in PRE_SEND:
            raise ReviewConflict("This application cannot be changed")
        frozen = snapshot(conn, snapshot_id)
        if action == "approve":
            if (row.status not in {"ready_for_review", "pending_review"}
                    or frozen["adapter"] != "controlled"):
                raise ReviewConflict("This application is available for manual handoff")
            blocked = freshness(conn, frozen, now)
            if blocked or frozen["policy_revision"] != policy(conn)["revision"]:
                raise ReviewConflict(blocked or "The review policy changed")
            if policy(conn)["paused"]:
                raise ReviewConflict("Submission is paused")
            return transition(conn, row, "approved", now, decision="owner")
        if action not in {"hold", "reject"}:
            raise ReviewConflict("Unsupported review action")
        return transition(conn, row, {"hold": "held", "reject": "rejected"}[action], now)


def inbox_delivery(_notice):
    """Deliver to the authenticated activity inbox through the outbox transaction."""
    return True


def enqueue_channel_test(engine, now):
    ident = "notice-test:" + stamp(now)[:13]
    with transaction(engine) as conn:
        if conn.execute(select(outbox.c.id).where(outbox.c.id == ident)).first():
            return False
        conn.execute(outbox.insert().values(id=ident, status="queued", data={
            "type": "review_notice", "kind": "test", "application_id": None,
            "snapshot_id": None, "tries": 0, "due": stamp(now), "queued_at": stamp(now),
        }))
    return True


def deliver_one(engine, sender, now=now_utc):
    start = now()
    with transaction(engine) as conn:
        kind = outbox.c.data["kind"].as_string()
        queued = conn.execute(select(outbox).where(
            outbox.c.status.in_(("queued", "notifying")),
            outbox.c.data["type"].as_string() == "review_notice",
            outbox.c.data["due"].as_string() <= stamp(start),
        ).order_by(case((kind == "reminder", 0), (kind == "ready", 1), else_=2),
                   outbox.c.data["due"].as_string(), outbox.c.id).limit(1)).mappings().first()
        if not queued:
            return False
        notice = queued.data
        row = application(conn, notice["application_id"]) if notice["application_id"] else None
        expected = {
            "ready": "ready_for_review", "reminder": "pending_review", "manual": "manual",
            "submitted": "submitted", "uncertain": "uncertain",
        }.get(notice["kind"])
        if notice["kind"] != "test" and (not row or row.status != expected
                                        or row.data["snapshot_id"] != notice["snapshot_id"]):
            conn.execute(outbox.update().where(outbox.c.id == queued.id).values(status="obsolete"))
            return True
        if notice["kind"] in {"ready", "reminder"}:
            frozen = snapshot(conn, notice["snapshot_id"])
            if reason := freshness(conn, frozen, start):
                transition(conn, row, "held", start, reason=reason)
                conn.execute(outbox.update().where(outbox.c.id == queued.id)
                             .values(status="obsolete"))
                return True
        lease = str(uuid4())
        if notice["kind"] == "test":
            notice = {**notice, "channel": "inbox" if sender is inbox_delivery else "smtp"}
        conn.execute(outbox.update().where(outbox.c.id == queued.id).values(
            status="notifying",
            data={**notice, "lease": lease, "due": stamp(start + timedelta(minutes=1))},
        ))
        envelope = {
            "id": queued.id, "kind": notice["kind"], "application_id": row.id if row else None,
            "title": row.data["title"] if row else "Notification channel",
            "employer": row.data["employer"] if row else "Career Agent",
            "deadline": row.data["deadline"] if row else None,
        }
    try:
        delivered = sender(envelope)
    except (OSError, ValueError):
        delivered = False
    end = now()
    with transaction(engine) as conn:
        task = conn.execute(select(outbox).where(outbox.c.id == queued.id)).mappings().one()
        if task.status != "notifying" or task.data.get("lease") != lease:
            return True
        row = application(conn, notice["application_id"]) if notice["application_id"] else None
        current = (row and row.status == expected
                   and row.data["snapshot_id"] == notice["snapshot_id"])
        if delivered:
            conn.execute(outbox.update().where(outbox.c.id == queued.id).values(
                status="delivered", data={**notice, "delivered_at": stamp(end)},
            ))
            record_event(conn, "notification." + notice["kind"], notice["application_id"], end)
            if current and notice["kind"] == "ready":
                deadline = end + WINDOW
                transition(conn, row, "pending_review", end, review_started_at=stamp(end),
                           deadline=stamp(deadline))
                enqueue_notice(conn, row.id, notice["snapshot_id"], "reminder", deadline - REMINDER)
            elif current and notice["kind"] == "reminder":
                transition(conn, row, "pending_review", end, reminder_sent=True)
        else:
            tries = notice["tries"] + 1
            conn.execute(outbox.update().where(outbox.c.id == queued.id).values(
                status="dead" if tries >= 4 else "queued",
                data={**notice, "tries": tries, "due": stamp(end + timedelta(minutes=2 ** tries))},
            ))
            record_event(conn, "notification.failed", notice["application_id"], end, tries=tries)
            if current and tries >= 4 and notice["kind"] in {"ready", "reminder"}:
                transition(conn, row, "held", end, reason="Review notification failed")
    return True


def competing_submission(conn, application_id, frozen):
    recorded = select(snapshots.c.data).select_from(applications).join(
        snapshots, snapshots.c.id == applications.c.data["snapshot_id"].as_string(),
    ).where(
        applications.c.id != application_id,
        or_(applications.c.status.in_(("submitting", "submitted", "uncertain")),
            applications.c.data["submitted_manually_at"].as_string().is_not(None),
            applications.c.data["outcome"].as_string().in_(
                ("submitted_manually", "interview", "rejected", "offer", "withdrawn"),
            )),
    )
    current_ats = frozen.get("ats_posting_key")
    current_requisition = frozen.get("requisition_key")
    for prior in conn.execute(recorded).scalars():
        prior_url = prior.get("source_url") or prior.get("job_url")
        prior_ats = prior.get("ats_posting_key") or ats_posting_key({"url": prior_url})
        prior_requisition = prior.get("requisition_key")
        if ((current_ats and current_ats == prior_ats)
                or (current_requisition and current_requisition == prior_requisition)):
            return True
        if (frozen.get("vacancy_key") and frozen["vacancy_key"] == prior.get("vacancy_key")
                and (not current_requisition or not prior_requisition)):
            return True
    return False


def claim_one(engine, mode, now):
    if mode != "demo":
        return None
    with transaction(engine) as conn:
        current = policy(conn)
        if current["paused"]:
            return None
        reserved = conn.execute(select(func.count()).select_from(attempts).where(
            attempts.c.data["claimed_at"].as_string() >= stamp(
                now.replace(hour=0, minute=0, second=0, microsecond=0),
            ),
        )).scalar_one()
        if reserved >= CONTROLLED_DAILY_LIMIT:
            return None
        rows = conn.execute(select(applications).where(
            (applications.c.status == "approved") | (
                (applications.c.status == "pending_review")
                & (applications.c.data["deadline"].as_string() <= stamp(now))
            ),
        ).order_by(applications.c.data["deadline"].as_string())).mappings().all()
        for row in rows:
            frozen = snapshot(conn, row.data["snapshot_id"])
            if frozen["adapter"] != "controlled":
                continue
            if row.status == "pending_review" and not current["auto_submit"]:
                continue
            reason = freshness(conn, frozen, now)
            if not reason and competing_submission(conn, row.id, frozen):
                reason = "This vacancy already has an application submission"
            if current["revision"] != frozen["policy_revision"]:
                reason = "The review policy changed"
            if row.status == "pending_review" and (
                not row.data.get("reminder_sent")
                or now > datetime.fromisoformat(row.data["deadline"]) + SEND_GRACE
            ):
                reason = "Reminder delivery or timely revalidation is required"
            if reason:
                transition(conn, row, "held", now, reason=reason)
                continue
            if current_attempt(conn, row.id):
                continue
            decision = "policy_timeout" if row.status == "pending_review" else "owner"
            intent = str(uuid4())
            conn.execute(attempts.insert().values(
                id=intent, application_id=row.id, snapshot_id=row.data["snapshot_id"],
                state="claimed", data={
                    "claimed_at": stamp(now), "lease_until": stamp(now + timedelta(seconds=60)),
                },
            ))
            transition(conn, row, "submitting", now, decision=decision)
            return intent
    return None


def run_intent(engine, intent, submit, now=now_utc, *, verify):
    """Enter the irreversible boundary once, then require confirmation or reconciliation."""
    with engine.connect() as conn:
        initial = conn.execute(select(attempts).where(attempts.c.id == intent)).mappings().first()
        if not initial or initial.state != "claimed":
            return
        frozen = snapshot(conn, initial.snapshot_id)
        artifact = conn.execute(select(artifacts.c.data).where(
            artifacts.c.id == frozen["artifact_id"],
        )).scalar_one()
        pdf = b64decode(artifact["pdf"])
    try:
        form_valid = verify(frozen, pdf)
    except Exception:
        form_valid = False
    with transaction(engine) as conn:
        attempt = conn.execute(select(attempts).where(
            attempts.c.id == intent,
        )).mappings().first()
        if not attempt or attempt.state != "claimed":
            return
        row = application(conn, attempt.application_id)
        frozen = snapshot(conn, attempt.snapshot_id)
        current = policy(conn)
        valid = (form_valid and not current["paused"]
                 and current["revision"] == frozen["policy_revision"]
                 and row.status == "submitting" and attempt.snapshot_id == row.data["snapshot_id"]
                 and attempt.data["lease_until"] > stamp(now())
                 and not freshness(conn, frozen, now()))
        duplicate = valid and competing_submission(conn, row.id, frozen)
        valid = valid and not duplicate
        state = "sending" if valid else "void"
        conn.execute(attempts.update().where(attempts.c.id == intent).values(state=state))
        if not valid:
            reason = ("This vacancy already has an application submission"
                      if duplicate else "Preflight or policy changed")
            transition(conn, row, "held", now(), reason=reason)
            return
    try:
        receipt = submit(intent, frozen, pdf)
    except Exception:
        receipt = None
    finish_intent(engine, intent, receipt, now())


def finish_intent(engine, intent, receipt, now):
    with transaction(engine) as conn:
        attempt = conn.execute(select(attempts).where(attempts.c.id == intent)).mappings().first()
        if not attempt or attempt.state not in {"sending", "uncertain"}:
            return
        row = application(conn, attempt.application_id)
        expected_hash = snapshot(conn, attempt.snapshot_id)["hash"]
        confirmed = bool(isinstance(receipt, dict) and receipt.get("intent") == intent
                         and receipt.get("snapshot_hash") == expected_hash
                         and isinstance(receipt.get("reference"), str)
                         and 0 < len(receipt["reference"]) <= 200)
        state = "submitted" if confirmed else "uncertain"
        if attempt.state == state:
            return
        conn.execute(attempts.update().where(attempts.c.id == intent).values(
            state=state, data={**attempt.data, "finished_at": stamp(now)},
        ))
        evidence = None
        if confirmed:
            evidence = {key: receipt[key] for key in ("intent", "snapshot_hash", "reference")}
        transition(conn, row, state, now, receipt=evidence)
        enqueue_notice(conn, row.id, attempt.snapshot_id, state, now)


def recover_one(engine, now):
    with transaction(engine) as conn:
        attempt = conn.execute(select(attempts).where(
            attempts.c.state.in_(("claimed", "sending")),
            attempts.c.data["lease_until"].as_string() <= stamp(now),
        ).limit(1)).mappings().first()
        if not attempt:
            return False
        state = "uncertain" if attempt.state == "sending" else "void"
        conn.execute(attempts.update().where(attempts.c.id == attempt.id).values(state=state))
        row = application(conn, attempt.application_id)
        transition(conn, row, "uncertain" if state == "uncertain" else "held", now,
                   reason="The submission worker stopped before recording an outcome")
        if state == "uncertain":
            enqueue_notice(conn, row.id, attempt.snapshot_id, "uncertain", now)
        return True


def reconcile_one(engine, lookup, now):
    with transaction(engine) as conn:
        row = conn.execute(select(attempts).where(
            attempts.c.state == "uncertain",
        ).order_by(attempts.c.data["reconcile_after"].as_string().asc().nulls_first())
            .limit(1)).mappings().first()
        if not row or row.data.get("reconcile_after", "") > stamp(now):
            return False
        frozen = snapshot(conn, row.snapshot_id)
        if frozen["adapter"] != "controlled":
            return False
        conn.execute(attempts.update().where(attempts.c.id == row.id).values(
            data={**row.data, "reconcile_after": stamp(now + timedelta(minutes=5))},
        ))
    try:
        receipt = lookup(row.id, frozen)
    except Exception:
        receipt = None
    if receipt:
        finish_intent(engine, row.id, receipt, now)
    return True


def freeze_restored_queue(engine, now):
    """Keep restored history but disarm external work until the owner reviews it."""
    with transaction(engine) as conn:
        current = policy(conn)
        data = conn.execute(select(workspace.c.data).where(workspace.c.id == 1)).scalar_one()
        conn.execute(workspace.update().where(workspace.c.id == 1).values(
            data={**data, "review_policy": {
                "revision": current["revision"] + 1, "auto_submit": False, "paused": True,
            }},
        ))
        rows = conn.execute(select(applications).where(
            applications.c.status.in_(("ready_for_review", "pending_review", "approved",
                                       "submitting")),
        )).mappings().all()
        for row in rows:
            attempt = current_attempt(conn, row.id)
            uncertain = attempt and attempt.state == "sending"
            if attempt and attempt.state in {"sending", "claimed"}:
                conn.execute(attempts.update().where(attempts.c.id == attempt.id).values(
                    state="uncertain" if uncertain else "void",
                ))
            transition(conn, row, "uncertain" if uncertain else "held", now,
                       reason="Restored queue requires owner review")
        conn.execute(outbox.update().where(
            outbox.c.data["type"].as_string() == "review_notice",
            outbox.c.status.in_(("queued", "notifying")),
        ).values(status="obsolete"))
        preparations = conn.execute(select(outbox).where(
            outbox.c.data["type"].as_string() == "controlled_preparation",
            outbox.c.status.in_(("queued", "preparing")),
        )).mappings().all()
        for task in preparations:
            try:
                artifact = current_artifact(conn, task.data["artifact_id"])
                if not conn.execute(select(applications.c.id).where(
                    applications.c.job_id == artifact.job_id,
                )).first():
                    stage(conn, artifact.id, now, mode="demo",
                          hold_reason="Restored queue requires owner review")
            except ReviewConflict:
                pass
            conn.execute(outbox.update().where(outbox.c.id == task.id).values(status="held"))
        record_event(conn, "review.restore_frozen", None, now, affected=len(rows))
        return len(rows)
