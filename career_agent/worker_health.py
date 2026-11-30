from datetime import datetime, timedelta

from sqlalchemy import func, select

from career_agent.discovery import sources, stamp
from career_agent.matching import assessments
from career_agent.storage import applications, events, outbox, transaction


def write_heartbeat(engine, role, capabilities, now):
    ident = "heartbeat:" + role
    with transaction(engine) as conn:
        data = {"role": role, "capabilities": capabilities, "seen_at": stamp(now)}
        updated = conn.execute(outbox.update().where(outbox.c.id == ident).values(data=data))
        if not updated.rowcount:
            conn.execute(outbox.insert().values(id=ident, status="heartbeat", data=data))


def operation_status(conn, now):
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
    usage = dict(conn.execute(select(outbox.c.id, outbox.c.data).where(
        outbox.c.id.in_(("match-quota:" + day, "match-cost:" + day[:7])),
    )).all())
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
            "calls_today": usage.get("match-quota:" + day, {}).get("calls", 0),
            "estimated_month_micros": usage.get("match-cost:" + day[:7], {}).get(
                "estimated_micros", 0,
            ),
        },
    }
