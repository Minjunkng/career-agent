from fastapi import FastAPI

from career_agent.demo import DEMO_EVIDENCE, DEMO_JOB, Assessment, AssessmentProvider, FakeProvider


def create_app(provider: AssessmentProvider) -> FastAPI:
    api = FastAPI(title="Career Agent")

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @api.get("/demo/assessment")
    def assessment() -> Assessment:
        return provider.assess(DEMO_JOB, DEMO_EVIDENCE)

    return api


app = create_app(FakeProvider())
