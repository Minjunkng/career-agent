from base64 import b64decode
from datetime import UTC, datetime
from hmac import compare_digest
from typing import Annotated, Literal

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from career_agent.demo import DEMO_EVIDENCE, DEMO_JOB, Assessment, AssessmentProvider, FakeProvider
from career_agent.discovery import discovery_router, stamp
from career_agent.documents import artifacts, retry_artifact, save_job_style
from career_agent.drafting import DraftBudgetExhausted, DraftUnavailable
from career_agent.import_ai import imports_enabled, select_import_evidence
from career_agent.knowledge import Profile, knowledge_router, profile_row, records
from career_agent.matching import active_match_config, assessments
from career_agent.materials import PreviewRequest, preview_package
from career_agent.privacy import privacy_router
from career_agent.review import ReviewConflict, current_artifact
from career_agent.review_api import review_router
from career_agent.settings import Settings
from career_agent.storage import database, database_url, events, jobs, outbox, transaction


class JobStyle(BaseModel):
    version: int = Field(ge=1)
    source: str = Field(max_length=1000)


class MatchFeedback(BaseModel):
    job_version: int = Field(ge=1)
    rating: Literal["useful", "missed_evidence", "incorrect_requirement", "filtered_out"]


def create_app(provider: AssessmentProvider, settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_environment()
    api = FastAPI(title="Career Agent")

    @api.middleware("http")
    async def private_responses(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response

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
        return {"mode": settings.mode, "owner_configured": settings.owner_token is not None,
                "ai_import_enabled": imports_enabled(settings.mode)}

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

    def extract_import(engine, entries):
        try:
            return select_import_evidence(engine, entries)
        except DraftBudgetExhausted as error:
            raise HTTPException(429, str(error)) from None
        except DraftUnavailable as error:
            raise HTTPException(503, str(error)) from None

    api.include_router(knowledge_router(
        require_owner, ai_extract=extract_import if imports_enabled(settings.mode) else None,
    ))
    api.include_router(privacy_router(require_owner))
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
            active = active_match_config(conn, job.source == "fixture")
            rows = conn.execute(select(assessments.c.data).where(
                assessments.c.job_id == job_id, assessments.c.job_version == job.version,
                assessments.c.profile_revision == profile.revision,
                assessments.c.config_key == active if active else True,
            )).scalars().all()
            task = conn.execute(select(outbox).where(
                outbox.c.id == f"{job_id}:{job.version}",
            )).mappings().first()
            assessment = max(rows, key=lambda row: row.get("recorded_at", ""), default=None)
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
                artifacts.c.data["assessment_config"].as_string() == active if active else True,
            )).mappings().all()
            artifact = max(current_artifacts, key=lambda row: row.generated_at or "", default=None)
            return {
                "status": status, "assessment": assessment,
                "job_version": job.version, "resume_style": job.data.get("resume_style", ""),
                "description": job.data.get("description", ""),
                "error": task.data.get("error") if task else None,
                "resume": dict(artifact) if artifact else None,
            }

    @api.post("/api/jobs/{job_id}/assessment/feedback", dependencies=[Depends(require_owner)])
    def record_feedback(job_id: str, body: MatchFeedback):
        with transaction(database(database_url())) as conn:
            job = conn.execute(select(jobs).where(jobs.c.id == job_id)).mappings().first()
            if not job or job.version != body.job_version:
                raise HTTPException(409, "Reload the current job before rating its assessment")
            profile = profile_row(conn)
            config = active_match_config(conn, job.source == "fixture")
            conn.execute(events.insert().values(kind="matching.feedback", data={
                "job_id": job_id, "job_version": job.version, "profile_revision": profile.revision,
                "matching_config": config, "rating": body.rating, "at": stamp(datetime.now(UTC)),
            }))
        return {"recorded": True}

    @api.put("/api/jobs/{job_id}/resume-style", dependencies=[Depends(require_owner)])
    def change_job_style(job_id: str, request: JobStyle):
        try:
            version = save_job_style(database(database_url()), job_id, request.version,
                                     request.source)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        if version is None:
            raise HTTPException(409, "Reload the current open job before editing its résumé")
        return {"version": version}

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

    @api.post("/api/jobs/{job_id}/artifacts/{artifact_id}/retry",
              dependencies=[Depends(require_owner)])
    def retry_resume(job_id: str, artifact_id: str):
        if not retry_artifact(database(database_url()), job_id, artifact_id):
            raise HTTPException(409, "Only a current held résumé can be retried")
        return {"status": "queued"}

    @api.post(
        "/api/jobs/{job_id}/artifacts/{artifact_id}/materials",
        dependencies=[Depends(require_owner)],
    )
    def preview_materials(
        job_id: str, artifact_id: str, request: PreviewRequest, response: Response,
    ):
        with database(database_url()).connect() as conn:
            profile = profile_row(conn)
            try:
                row = current_artifact(conn, artifact_id)
                if row.job_id != job_id:
                    raise ReviewConflict("A current ready résumé is required")
            except ReviewConflict as error:
                raise HTTPException(409, str(error)) from None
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
