from datetime import datetime, timedelta

from sqlalchemy import func, select

from career_agent.ai_budget import TASKS, active_requests, daily_usage, monthly_usage, task_usage
from career_agent.discovery import sources, stamp
from career_agent.matching import assessments
from career_agent.storage import applications, events, outbox, transaction


def write_heartbeat(engine, role, capabilities, now, *, ai_limits=None):
    ident = "heartbeat:" + role
    with transaction(engine) as conn:
        data = {"role": role, "capabilities": capabilities, "seen_at": stamp(now)}
        if ai_limits is not None:
            data["ai_limits"] = ai_limits
        updated = conn.execute(outbox.update().where(outbox.c.id == ident).values(data=data))
        if not updated.rowcount:
            conn.execute(outbox.insert().values(id=ident, status="heartbeat", data=data))


def operation_status(conn, now, *, api_limits=None, api_models=None):
    workers = []
    grace = timedelta(minutes=2)
    for row in conn.execute(select(outbox.c.data).where(
        outbox.c.status == "heartbeat",
    )).scalars():
        workers.append({
            **row, "recent": now - datetime.fromisoformat(row["seen_at"]) <= grace,
        })
    counts = conn.execute(select(outbox.c.status, func.count()).where(
        outbox.c.status.in_(("pending", "matching", "retry", "queued", "notifying",
                             "preparing", "held", "dead")),
    ).group_by(outbox.c.status)).all()
    oldest = conn.execute(select(func.min(outbox.c.data["queued_at"].as_string())).where(
        outbox.c.status.in_(("pending", "matching", "retry", "queued", "notifying", "preparing")),
    )).scalar_one()
    day = now.date().isoformat()
    since = stamp(now.replace(hour=0, minute=0, second=0, microsecond=0))
    quota = conn.execute(select(outbox.c.data).where(
        outbox.c.id == "match-quota:" + day,
    )).scalar_one_or_none() or {}
    month = monthly_usage(conn, day[:7])
    limits = [row["ai_limits"] for row in workers if row["recent"] and "ai_limits" in row]
    matching_fields = ("daily_matching_calls", "matching_concurrency", "matching_model")
    matching_limits = [{name: item[name] for name in matching_fields if name in item}
                       for item in limits]
    shared_limits = [
        {"daily_calls": None, "task_limits": {}, "concurrency": None, **{
            name: value for name, value in item.items() if name not in matching_fields
        }}
        for item in limits
    ]
    if api_limits is not None:
        shared_limits.append(api_limits)
    limits_conflict = (
        any(item != shared_limits[0] for item in shared_limits[1:])
        or any(item != matching_limits[0] for item in matching_limits[1:])
    )
    models = dict(api_models or {})
    if not limits_conflict and matching_limits and matching_limits[0].get("matching_model"):
        models["matching"] = matching_limits[0]["matching_model"]
    notification_test = conn.execute(select(outbox.c.status, outbox.c.data).where(
        outbox.c.data["type"].as_string() == "review_notice",
        outbox.c.data["kind"].as_string() == "test",
    ).order_by(outbox.c.id.desc()).limit(1)).first()
    today = dict(conn.execute(select(events.c.kind, func.count()).where(
        events.c.kind.in_(("application.submitted", "application.uncertain",
                           "application.held", "notification.failed")),
        events.c.data["at"].as_string() >= since,
    ).group_by(events.c.kind)).all())
    tokens = conn.execute(select(
        func.coalesce(func.sum(assessments.c.data["usage"]["input_tokens"].as_integer()), 0),
        func.coalesce(func.sum(assessments.c.data["usage"]["output_tokens"].as_integer()), 0),
    ).where(assessments.c.data["recorded_at"].as_string() >= since)).one()
    reason = applications.c.data["reason"].as_string()
    holds = conn.execute(select(reason, func.count()).where(
        applications.c.status == "held", reason.is_not(None),
    ).group_by(reason).order_by(func.count().desc(), reason).limit(8)).all()
    return {
        "workers": sorted(workers, key=lambda row: row["role"]), "queue": dict(counts),
        "oldest_queued_at": oldest,
        "daily": {
            "date": day, "confirmed": today.get("application.submitted", 0),
            "uncertain": today.get("application.uncertain", 0),
            "held": today.get("application.held", 0),
            "notification_failures": today.get("notification.failed", 0),
            "active_sources": conn.execute(select(func.count()).select_from(sources).where(
                sources.c.enabled.is_(True),
            )).scalar_one(),
            "input_tokens": tokens[0], "output_tokens": tokens[1],
        },
        "hold_reasons": [{"reason": item, "count": count} for item, count in holds],
        "matching": {
            "calls_today": quota.get("calls", 0),
            "estimated_month_micros": month["estimated_micros"],
        },
        "ai_budget": {
            **month,
            "today": daily_usage(conn, day),
            "in_flight": len(active_requests(conn, now)),
            "month_utc": day[:7],
            "limits": ({**shared_limits[0], **(matching_limits[0] if matching_limits else {})}
                       if shared_limits and not limits_conflict else None),
            "limits_conflict": limits_conflict,
            "tasks": {task: {
                "today": task_usage(conn, task, day),
                "month": task_usage(conn, task, day[:7]),
                "configuration": models.get(task),
            } for task in TASKS},
        },
        "notification_test": {
            "status": notification_test.status,
            "channel": notification_test.data.get("channel"),
            "requested_at": notification_test.data["queued_at"],
        } if notification_test else None,
    }
