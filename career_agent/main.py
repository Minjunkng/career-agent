from base64 import b64decode
from datetime import UTC, datetime
from hmac import compare_digest
from typing import Annotated

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import Depends, FastAPI, Header, HTTPException, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from career_agent.demo import DEMO_EVIDENCE, DEMO_JOB, Assessment, AssessmentProvider, FakeProvider
from career_agent.discovery import discovery_router
from career_agent.documents import artifacts
from career_agent.knowledge import Profile, knowledge_router, profile_row, records
from career_agent.matching import assessments
from career_agent.materials import PreviewRequest, preview_package
from career_agent.review_api import review_router
from career_agent.settings import Settings
from career_agent.storage import database, database_url, jobs, outbox


def create_app(provider: AssessmentProvider, settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_environment()
    api = FastAPI(title="Career Agent")

    def require_owner(authorization: Annotated[str | None, Header()] = None):
        scheme, _, token = (authorization or "").partition(" ")
        if not settings.owner_token or scheme.lower() != "bearer" or not compare_digest(
            token.encode(), settings.owner_token.encode(),
        ):
            raise HTTPException(
                401, "Owner sign-in required", headers={"WWW-Authenticate": "Bearer"},
            )

    @api.get("/mode")
    def mode() -> dict[str, str | bool]:
        return {"mode": settings.mode, "owner_configured": settings.owner_token is not None}

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @api.get("/ready")
    def ready():
        expected = set(ScriptDirectory.from_config(Config("alembic.ini")).get_heads())
        try:
            with database(database_url()).connect() as connection:
                actual = set(MigrationContext.configure(connection).get_current_heads())
        except SQLAlchemyError:
            return JSONResponse({"status": "database_unavailable"}, status_code=503)
        if actual != expected:
            return JSONResponse({"status": "migration_required"}, status_code=503)
        return {"status": "ready"}

    @api.get("/demo/assessment")
    def assessment() -> Assessment:
        if settings.mode != "demo":
            raise HTTPException(404, "Demo is unavailable in this mode")
        return provider.assess(DEMO_JOB, DEMO_EVIDENCE)

    api.include_router(knowledge_router(require_owner))
    api.include_router(discovery_router(require_owner, settings.mode))
    api.include_router(review_router(Depends(require_owner), settings.mode))

    @api.get("/api/jobs/{job_id}/assessment", dependencies=[Depends(require_owner)])
    def job_assessment(job_id: str):
        with database(database_url()).connect() as conn:
            job = conn.execute(select(jobs).where(jobs.c.id == job_id)).mappings().first()
            if not job:
                raise HTTPException(404, "Job not found")
            if not job.data["open"]:
                return {"status": "closed", "assessment": None, "resume": None, "error": None}
            profile = profile_row(conn)
            rows = conn.execute(select(assessments.c.data).where(
                assessments.c.job_id == job_id, assessments.c.job_version == job.version,
                assessments.c.profile_revision == profile.revision,
            )).scalars().all()
            task = conn.execute(select(outbox).where(
                outbox.c.id == f"{job_id}:{job.version}",
            )).mappings().first()
            assessment = max(rows, key=lambda row: row["recorded_at"], default=None)
            status = task.status if task else "pending"
            if status == "assessed" and not assessment:
                status = "stale"
            current_artifacts = conn.execute(select(
                artifacts.c.id, artifacts.c.status,
                artifacts.c.data["error"].as_string().label("error"),
                artifacts.c.data["generated_at"].as_string().label("generated_at"),
            ).where(
                artifacts.c.job_id == job_id, artifacts.c.job_version == job.version,
                artifacts.c.profile_revision == profile.revision,
            )).mappings().all()
            artifact = max(current_artifacts, key=lambda row: row.generated_at or "", default=None)
            return {
                "status": status, "assessment": assessment,
                "error": task.data.get("error") if task else None,
                "resume": dict(artifact) if artifact else None,
            }

    @api.get("/api/jobs/{job_id}/artifacts/{artifact_id}", dependencies=[Depends(require_owner)])
    def download_resume(job_id: str, artifact_id: str, pdf: bool = True):
        with database(database_url()).connect() as conn:
            row = conn.execute(select(artifacts.c.data).where(
                artifacts.c.id == artifact_id, artifacts.c.job_id == job_id,
                artifacts.c.status == "ready",
            )).scalar_one_or_none()
        if row is None:
            raise HTTPException(404, "Résumé artifact not found")
        return Response(
            content=b64decode(row["pdf"]) if pdf else row["tex"],
            media_type="application/pdf" if pdf else "text/plain",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    @api.post(
        "/api/jobs/{job_id}/artifacts/{artifact_id}/materials",
        dependencies=[Depends(require_owner)],
    )
    def preview_materials(
        job_id: str, artifact_id: str, request: PreviewRequest, response: Response,
    ):
        with database(database_url()).connect() as conn:
            profile = profile_row(conn)
            row = conn.execute(select(artifacts.c.data, jobs.c.data.label("posting"))
                               .join(jobs, artifacts.c.job_id == jobs.c.id).where(
                artifacts.c.id == artifact_id, artifacts.c.job_id == job_id,
                artifacts.c.status == "ready", artifacts.c.profile_revision == profile.revision,
                artifacts.c.job_version == jobs.c.version,
                jobs.c.data["open"].as_boolean().is_(True),
            )).mappings().first()
            if not row:
                raise HTTPException(409, "A current ready résumé is required")
            verified = conn.execute(select(records).where(
                records.c.profile_id == 1, records.c.state == "verified",
            )).mappings().all()
        response.headers["Cache-Control"] = "no-store"
        return preview_package(
            request, row.data, Profile.model_validate(profile.data), row.posting,
            [fact for fact in verified if fact.kind == "answer"],
            {fact.id: fact.revision for fact in verified if fact.kind not in {"bullet", "answer"}},
            datetime.now(UTC).date(),
        )

    return api


app = create_app(FakeProvider())
