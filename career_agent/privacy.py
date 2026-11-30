"""Owner-controlled retention and removal of private workspace records."""

from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from career_agent.discovery import sources, stamp
from career_agent.documents import artifacts
from career_agent.knowledge import (
    Profile,
    import_batches,
    import_segments,
    profile_row,
    profiles,
    records,
    versions,
)
from career_agent.matching import assessments
from career_agent.review import attempts, policy
from career_agent.storage import (
    applications,
    database,
    database_url,
    events,
    job_versions,
    jobs,
    outbox,
    receipts,
    snapshots,
    transaction,
    workspace,
)

DEFAULT_RETENTION = {"revision": 0, "source_days": None, "last_prune_at": None}


class RetentionChange(BaseModel):
    revision: int = Field(ge=0)
    source_days: int | None = Field(ge=1, le=3650)


class Erasure(BaseModel):
    profile_revision: int = Field(ge=0)
    confirmation: Literal["DELETE WORKSPACE DATA"]


def workspace_data(conn):
    return conn.execute(select(workspace.c.data).where(workspace.c.id == 1)).scalar_one()


def retention(data):
    return {**DEFAULT_RETENTION, **data.get("import_retention", {})}


def prune_import_sources(engine, now):
    with transaction(engine) as conn:
        data = workspace_data(conn)
        current = retention(data)
        days, last = current["source_days"], current["last_prune_at"]
        if days is None or (last and now - datetime.fromisoformat(last) < timedelta(hours=1)):
            return 0
        still_reviewing = select(import_segments.c.batch_id).join(records).where(
            records.c.state == "draft",
        )
        expired = conn.execute(select(import_batches.c.id).where(
            import_batches.c.created_at <= stamp(now - timedelta(days=days)),
            import_batches.c.id.not_in(still_reviewing),
        ).order_by(import_batches.c.created_at, import_batches.c.id).limit(100)).scalars().all()
        if expired:
            conn.execute(import_segments.delete().where(import_segments.c.batch_id.in_(expired)))
            conn.execute(import_batches.delete().where(import_batches.c.id.in_(expired)))
        conn.execute(workspace.update().where(workspace.c.id == 1).values(data={
            **data, "import_retention": {**current, "last_prune_at": stamp(now)},
        }))
        return len(expired)


def privacy_router(owner):
    router = APIRouter(prefix="/api/privacy", dependencies=[Depends(owner)])

    @router.get("")
    def settings():
        with database(database_url()).connect() as conn:
            return {
                "profile_revision": profile_row(conn).revision,
                "retention": retention(workspace_data(conn)),
                "counts": {
                    name: conn.execute(select(func.count()).select_from(table)).scalar_one()
                    for name, table in (
                        ("records", records), ("imports", import_batches),
                        ("resumes", artifacts), ("applications", applications),
                        ("sources", sources),
                    )
                },
            }

    @router.put("/retention")
    def set_retention(change: RetentionChange):
        with transaction(database(database_url())) as conn:
            data = workspace_data(conn)
            current = retention(data)
            if current["revision"] != change.revision:
                raise HTTPException(409, "Reload the retention settings before saving")
            updated = {"revision": change.revision + 1, "source_days": change.source_days,
                       "last_prune_at": None}
            conn.execute(workspace.update().where(workspace.c.id == 1).values(data={
                **data, "import_retention": updated,
            }))
            return updated

    @router.post("/erase")
    def erase(body: Erasure):
        with transaction(database(database_url())) as conn:
            if profile_row(conn).revision != body.profile_revision:
                raise HTTPException(409, "Reload privacy settings before deleting workspace data")
            active = conn.execute(select(attempts.c.id).where(
                attempts.c.state.in_(("claimed", "sending")),
            ).limit(1)).first()
            notifying = conn.execute(select(outbox.c.id).where(outbox.c.status == "notifying")
                                     .limit(1)).first()
            if active or notifying:
                raise HTTPException(409, "Wait for the active submission or notification to finish")
            review_revision = policy(conn)["revision"]
            for table in (
                attempts, receipts, snapshots, applications, artifacts, assessments,
                job_versions, jobs, sources, import_segments, import_batches, versions,
                records, events,
            ):
                conn.execute(table.delete())
            conn.execute(outbox.delete().where(
                outbox.c.status.not_in(("quota", "heartbeat", "configuration")),
            ))
            conn.execute(profiles.update().where(profiles.c.id == 1).values(
                revision=body.profile_revision + 1, data=Profile().model_dump(mode="json"),
            ))
            conn.execute(workspace.update().where(workspace.c.id == 1).values(data={
                "review_policy": {
                    "revision": review_revision + 1, "auto_submit": False, "paused": True,
                },
            }))
        return {"status": "erased"}

    return router
