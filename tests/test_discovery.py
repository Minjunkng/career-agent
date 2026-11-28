from datetime import UTC, datetime, timedelta

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select

from career_agent.demo import FakeProvider
from career_agent.discovery import Source, claim_due, complete_poll, discover
from career_agent.main import create_app
from career_agent.settings import Settings
from career_agent.storage import database, job_versions, jobs, outbox


def test_recurring_discovery_persists_changes_and_recovers_expired_lease(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'discovery.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    token = "local-test-owner-token-for-discovery"
    client = TestClient(create_app(FakeProvider(), Settings("live_dry_run", token)))
    headers = {"Authorization": f"Bearer {token}"}
    source = {"adapter": "greenhouse", "board": "sample", "employer": "Sample", "interval": 15}
    assert client.put("/api/sources", json=source, headers=headers).status_code == 200

    record = {
        "id": 101, "title": "Analyst", "absolute_url": "https://job-boards.greenhouse.io/sample/101",
        "content": "&lt;p&gt;SQL reporting&lt;/p&gt;", "location": {"name": "Remote"},
    }
    postings = [record]

    def feed(request):
        assert request.url.host == "boards-api.greenhouse.io" and request.method == "GET"
        assert request.url.params["content"] == "true"
        return httpx.Response(200, json={"jobs": postings, "meta": {"total": len(postings)}})

    engine = database(url)
    now = datetime.now(UTC) + timedelta(seconds=1)
    first = claim_due(engine, now)
    assert claim_due(engine, now) is None
    engine.dispose()
    now += timedelta(minutes=11)
    recovered = claim_due(engine, now)
    assert first.lease != recovered.lease
    assert not complete_poll(engine, first, now, {})
    claim = recovered
    with httpx.Client(transport=httpx.MockTransport(feed)) as http:
        for observed in ([record], [record], [{**record, "title": "Senior Analyst"}], []):
            postings[:] = observed
            normalized = discover(claim.source, http)
            assert complete_poll(engine, claim, now, normalized)
            now += timedelta(minutes=16)
            claim = claim_due(engine, now)

    with engine.connect() as conn:
        row = conn.execute(select(jobs)).mappings().one()
        assert row.version == 3 and not row.data["open"]
        assert row.data["description"] == "SQL reporting"
        assert len(conn.execute(select(job_versions)).all()) == 3
        assert len(conn.execute(select(outbox)).all()) == 3
    assert client.get("/api/jobs", headers=headers).json()[0]["title"] == "Senior Analyst"


def test_lever_adapter_paginates():
    source = Source(adapter="lever_eu", board="sample", employer="Sample")
    offsets = []

    def feed(request):
        assert request.url.host == "api.eu.lever.co"
        offset = int(request.url.params["skip"])
        offsets.append(offset)
        return httpx.Response(200, json=[
            {"id": index, "text": "Engineer", "hostedUrl": f"https://jobs.eu.lever.co/sample/{index}",
             "categories": {"commitment": "Full-time"}, "descriptionPlain": "Build products"}
            for index in range(offset, min(102, offset + 100))
        ])

    with httpx.Client(transport=httpx.MockTransport(feed)) as client:
        assert len(discover(source, client)) == 102
    assert offsets == [0, 100]


def test_ashby_accepts_hosted_board_url_and_ignores_unlisted_jobs():
    source = Source(adapter="lever", board="https://jobs.ashbyhq.com/Example", employer="Example")
    assert source.adapter == "ashby" and source.board == "Example"
    with pytest.raises(ValidationError):
        Source(adapter="ashby", board="https://jobs.ashbyhq.com.invalid/Example", employer="X")
    with pytest.raises(ValidationError):
        Source(adapter="ashby", board="https://jobs.ashbyhq.com/Example/one-posting", employer="X")

    def feed(request):
        assert request.url.host == "api.ashbyhq.com"
        assert request.url.params["includeCompensation"] == "true"
        return httpx.Response(200, json={"jobs": [
            {"isListed": False},
            {
                "isListed": True, "title": "Sample", "workplaceType": "OnSite",
                "jobUrl": "https://jobs.ashbyhq.com/Example/public",
            },
        ]})

    with httpx.Client(transport=httpx.MockTransport(feed)) as client:
        [job] = discover(source, client).values()
    assert job["work_mode"] == "onsite"
