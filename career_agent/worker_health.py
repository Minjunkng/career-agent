from datetime import datetime, timedelta

from sqlalchemy import func, select

from career_agent.discovery import stamp
from career_agent.storage import outbox, transaction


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
        outbox.c.status.in_(("pending", "matching", "retry", "queued", "notifying", "dead")),
    ).group_by(outbox.c.status)).all()
    return {"workers": sorted(workers, key=lambda row: row["role"]), "queue": dict(counts)}
