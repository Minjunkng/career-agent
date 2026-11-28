from typing import Protocol

from pydantic import BaseModel


class Job(BaseModel):
    title: str
    employer: str
    location: str
    requirements: tuple[str, ...]


class Evidence(BaseModel):
    id: str
    skill: str
    claim: str


class Finding(BaseModel):
    requirement: str
    evidence: Evidence | None


class Assessment(BaseModel):
    job: Job
    findings: list[Finding]


class AssessmentProvider(Protocol):
    def assess(self, job: Job, evidence: tuple[Evidence, ...]) -> Assessment: ...


class FakeProvider:
    def assess(self, job: Job, evidence: tuple[Evidence, ...]) -> Assessment:
        by_skill = {record.skill.casefold(): record for record in evidence}
        return Assessment(
            job=job,
            findings=[
                Finding(requirement=skill, evidence=by_skill.get(skill.casefold()))
                for skill in job.requirements
            ],
        )


DEMO_JOB = Job(
    title="Data Operations Analyst",
    employer="Cedar Example Labs",
    location="Remote",
    requirements=("SQL", "Data quality", "Airflow"),
)
DEMO_EVIDENCE = (
    Evidence(id="demo-01", skill="SQL", claim="Wrote SQL reports for a sample inventory system."),
    Evidence(id="demo-02", skill="Data quality", claim="Validated synthetic import records."),
)
