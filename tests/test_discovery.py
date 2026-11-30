import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select

from career_agent import career_pages
from career_agent.demo import FakeProvider
from career_agent.discovery import (
    Source,
    claim_due,
    complete_poll,
    discover,
    poll_once,
    sources,
    update_jobs,
)
from career_agent.main import create_app
from career_agent.settings import Settings
from career_agent.storage import database, job_versions, jobs, outbox, transaction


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


def test_enrollment_aliases_and_freshness_are_visible(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'sources.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    token = "synthetic-owner-token-for-enrollment"
    client = TestClient(create_app(FakeProvider(), Settings("live_dry_run", token)),
                        headers={"Authorization": f"Bearer {token}"})
    urls = ["https://jobs.lever.co/sample", "https://job-boards.greenhouse.io/sample"]
    assert client.post("/api/sources/enroll", json={
        "employer": "Example", "board_urls": [*urls, "https://jobs.lever.co.invalid/sample"],
    }).status_code == 422
    assert client.get("/api/sources").json() == []
    enrolled = client.post("/api/sources/enroll", json={"employer": "Example", "board_urls": urls})
    assert enrolled.status_code == 200
    assert len(enrolled.json()) == 2
    invalid_csv = "employer,board_url\nNew,https://jobs.ashbyhq.com/new\nInvalid,https://bad.test"
    assert client.post("/api/sources/enroll-csv", json={"content": invalid_csv}).status_code == 422
    assert len(client.get("/api/sources").json()) == 2
    csv = "employer,board_url\nExample,https://jobs.lever.co/sample"
    assert client.post("/api/sources/enroll-csv", json={"content": csv}).status_code == 200
    assert len(client.get("/api/sources").json()) == 2
    now = datetime.now(UTC)
    current = {"title": "Analyst", "employer": "Example", "published_at": now.isoformat()}
    with transaction(database(url)) as conn:
        for row in enrolled.json():
            board = Source.model_validate(row["config"])
            update_jobs(conn, board, {"42": {**current, "requisition_id": "42",
                                            "url": f"https://example.invalid/{board.adapter}/42"}},
                        now, initial=True)
        update_jobs(conn, board, {
            "42": {**current, "requisition_id": "42", "url": "https://example.invalid/alias"},
            "43": {**current, "url": "https://example.invalid/43"},
            "44": {**current, "url": "https://example.invalid/44", "published_at": None},
            "45": {**current, "url": "https://example.invalid/45",
                   "published_at": (now - timedelta(days=31)).isoformat()},
        }, now)
    listings = client.get("/api/jobs").json()
    assert len(listings) == 4
    alias = next(item for item in listings if item["source_count"] == 2)
    assert alias["application_readiness"] == "initial_backfill"
    assert {item["application_readiness"] for item in listings} == {
        "initial_backfill", "eligible", "unknown_publication", "stale_publication",
    }


def test_career_snapshot_import_does_not_close_missing_jobs(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'pages.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    token = "synthetic-token-for-career-page-test"
    client = TestClient(create_app(FakeProvider(), Settings("live_dry_run", token)),
                        headers={"Authorization": f"Bearer {token}"})
    source = "https://employer.example/careers"

    def page(*paths):
        data = {"@graph": [{"@type": "JobPosting", "url": path, "title": "Analyst",
                            "description": "<p>SQL</p>"} for path in paths]}
        return {"employer": "Sample", "page_url": source, "html": (
            '<a href="https://jobs.lever.co/sample">Board</a>'
            '<script type="application/ld+json">' + json.dumps(data) + '</script>'
        )}

    path = "/api/sources/page-snapshot"
    assert client.post(path, json=page("/first", "https://other.example/second")).status_code == 422
    assert client.get("/api/jobs").json() == []
    response = client.post(path, json=page("/first", "/second")).json()
    assert response["imported"] == 2 and response["suggested_boards"][0]["adapter"] == "lever"
    assert client.post(path, json=page("/second")).status_code == 200
    assert all(job["open"] and job["origin_page"] == source
               for job in client.get("/api/jobs").json())


def test_approved_career_page_repeats_and_obeys_robots(tmp_path, monkeypatch):
    origin = "https://employer.example"
    url = f"sqlite:///{(tmp_path / 'poll-page.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    token = "synthetic-career-page-owner-token"
    client = TestClient(create_app(FakeProvider(), Settings("live_dry_run", token)),
                        headers={"Authorization": f"Bearer {token}"})
    config = {"board": origin + "/careers", "employer": "Sample", "adapter": "career_page"}
    assert client.put("/api/sources", json=config).status_code == 422
    assert client.put("/api/sources", json={
        **config, "page_polling_permitted": True,
    }).status_code == 200
    visited = []
    robots = "User-agent: *\nAllow: /careers"
    title = "Analyst"

    def response(host, address, target, _, **options):
        assert host == "employer.example" and address == "8.8.8.8"
        visited.append(target)
        if target == "/robots.txt":
            return robots
        assert not options
        data = {"@type": "JobPosting", "title": title, "description": "SQL", "url": "/job"}
        return '<script type="application/ld+json">' + json.dumps(data) + "</script>"

    monkeypatch.setattr(career_pages, "public_address", lambda _: "8.8.8.8")
    monkeypatch.setattr(career_pages, "read_page_response", response)
    engine = database(url)
    assert poll_once(engine, None)
    assert visited == ["/robots.txt", "/careers"]
    with transaction(engine) as conn:
        conn.execute(sources.update().values(next_poll="2000-01-01"))
    title = "Senior Analyst"
    assert poll_once(engine, None)
    with transaction(engine) as conn:
        conn.execute(sources.update().values(next_poll="2000-01-01"))
    robots = "User-agent: *\nAllow: /\nDisallow: /careers"
    assert poll_once(engine, None)
    assert visited[-1] == "/robots.txt"
    [job] = client.get("/api/jobs").json()
    assert job["open"] and job["title"] == "Senior Analyst"


def test_career_page_rejects_private_or_mixed_dns_answers(monkeypatch):
    monkeypatch.setattr(career_pages.socket, "getaddrinfo", lambda *_args, **_kwargs: [
        (None, None, None, None, ("8.8.8.8", 443)),
        (None, None, None, None, ("127.0.0.1", 443)),
    ])
    with pytest.raises(ValueError, match="public addresses"):
        career_pages.public_address("employer.example")


def test_approved_page_can_suggest_or_enroll_board_only_links(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'board-links.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    page = "https://employer.example/careers"
    monkeypatch.setattr("career_agent.discovery.fetch_career_page", lambda _: (
        '<a href="https://jobs.lever.co/fixture">Published board</a>'
        '<a href="https://unrecognized.example/fixture">Unrecognized portal</a>'
    ))
    engine = database(url)
    config = {
        "board": page, "adapter": "career_page", "employer": "Example",
        "page_polling_permitted": True,
    }
    owner = "synthetic-board-discovery-token"
    client = TestClient(create_app(FakeProvider(), Settings("live_dry_run", owner)),
                        headers={"Authorization": f"Bearer {owner}"})
    assert client.put("/api/sources", json=config).status_code == 200
    assert poll_once(engine, None)
    [page_row] = client.get("/api/sources").json()
    assert page_row["health"]["count"] == 0
    [suggestion] = page_row["health"]["suggested_boards"]
    assert (suggestion["adapter"], suggestion["board"]) == ("lever", "fixture")

    assert client.put("/api/sources", json={
        **config, "auto_enroll_public_boards": True,
    }).status_code == 200
    assert poll_once(engine, None)
    rows = {row["id"]: row for row in client.get("/api/sources").json()}
    assert rows["lever:fixture"]["discovered_from"] == page
    assert len(rows) == 2


def test_smartrecruiters_pages_and_fetches_fixed_host_details():
    source = Source.model_validate({
        "board": "https://careers.smartrecruiters.com/Example", "employer": "Example",
    })
    assert source.adapter == "smartrecruiters"

    def feed(request):
        assert request.url.host == "api.smartrecruiters.com"
        base = "/v1/companies/Example/postings"
        if request.url.path == base:
            assert request.url.params["destination"] == "PUBLIC"
            offset = int(request.url.params["offset"])
            return httpx.Response(200, json={
                "offset": offset, "totalFound": 2,
                "content": [{"id": str(offset + 1), "ref": "https://example.invalid/ignored"}],
            })
        ident = request.url.path.removeprefix(base + "/")
        return httpx.Response(200, json={
            "id": ident, "name": "Analyst", "active": True,
            "postingUrl": "https://jobs.smartrecruiters.com/Example/" + ident,
            "location": {"city": "Example City", "remote": True},
            "jobAd": {"sections": {"jobDescription": {"text": "<p>SQL reporting</p>"}}},
        })

    with httpx.Client(transport=httpx.MockTransport(feed)) as client:
        result = discover(source, client)
    assert set(result) == {"1", "2"}
    assert result["1"]["description"] == "SQL reporting"
    assert result["1"]["work_mode"] == "remote"
