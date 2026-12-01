import json
import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select

from career_agent import career_pages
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
from career_agent.rendered_careers import PublicResources, RenderJob, render_board
from career_agent.settings import Settings
from career_agent.storage import database, job_versions, jobs, outbox, transaction


def test_recurring_discovery_persists_changes_and_recovers_expired_lease(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'discovery.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    token = "local-test-owner-token-for-discovery"
    client = TestClient(create_app(Settings("live_dry_run", token)))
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


def test_canadian_notifier_polls_verifies_and_groups_official_postings(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'notifier.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    token = "synthetic-owner-token-for-job-notifier"
    client = TestClient(create_app(Settings("live_dry_run", token)),
                        headers={"Authorization": f"Bearer {token}"})
    official_url = "https://job-boards.greenhouse.io/sample/jobs/42"
    canadian = {"company": "Sample", "title": "Engineer", "location": "Toronto, ON",
                "country": "canada", "url": official_url}
    rows = [
        canadian, {**canadian, "url": "https://boards.greenhouse.io/sample/42?utm_source=feed"},
        {**canadian, "url": "https://employer.example/careers/other", "country": "both"},
        {**canadian, "url": "https://employer.example/careers/us", "country": "usa"},
        {**canadian, "url": "https://employer.example/careers/remote", "country": "other"},
    ]
    detail = {"id": 42, "title": "Software Engineer", "absolute_url": official_url,
              "location": {"name": "Toronto, Canada"}, "content": "SQL is required",
              "first_published": "2026-11-30T00:00:00Z", "requisition_id": "REQ-42"}

    def feed(request):
        assert request.method == "GET" and "authorization" not in request.headers
        if request.url.host == "my-job-notifier.vercel.app":
            assert request.url.path == "/api/jobs"
            return httpx.Response(200, json={"jobs": rows})
        assert request.url.host == "boards-api.greenhouse.io"
        assert request.url.path == "/v1/boards/sample/jobs/42"
        return httpx.Response(200, json=detail)

    source = {"adapter": "job_notifier", "board": "canada", "employer": "JobNotifier"}
    assert client.put("/api/sources", json=source).status_code == 422
    source["page_polling_permitted"] = True
    assert client.put("/api/sources", json=source).status_code == 200
    engine = database(url)
    with transaction(engine) as conn:
        update_jobs(conn, Source(adapter="greenhouse", board="sample", employer="Sample"), {
            "42": {"title": detail["title"], "employer": "Sample", "url": official_url,
                   "description": detail["content"], "requisition_id": "REQ-42"},
        }, datetime.now(UTC))
    with httpx.Client(transport=httpx.MockTransport(feed)) as http:
        assert poll_once(engine, http)
        listed = client.get("/api/jobs").json()
        assert len(listed) == 2
        assert any(row["source_count"] == 2 for row in listed)
        [unverified] = (row for row in listed if row.get("listing_only"))
        assert unverified["application_readiness"] == "unverified_posting_details"
        health = client.get("/api/sources").json()[0]["health"]
        assert health["count"] == 2 and health["details_verified"] == 1
        with engine.connect() as conn:
            checked = [row.data for row in conn.execute(select(jobs)).mappings()
                       if row.source == "job_notifier:canada"]
        assert {row["country"] for row in checked} == {"canada", "both"}
        assert any(row["description"] == "SQL is required" for row in checked)

        assert client.put("/api/sources", json=source).status_code == 200
        rows[:] = [{"country": False}]
        assert poll_once(engine, http)
        status = client.get("/api/sources").json()[0]["health"]
        assert status["error"] == "JobNotifier returned an invalid country field"
        assert status["count"] == 2 and all(row["open"] for row in client.get("/api/jobs").json())


def test_notifier_restarts_pagination_and_rotates_details_without_closing_delisted_jobs(
    database_target, monkeypatch,
):
    monkeypatch.setenv("DATABASE_URL", database_target)
    monkeypatch.setattr("career_agent.discovery.NOTIFIER_DETAIL_LIMIT", 1)
    command.upgrade(Config("alembic.ini"), "head")
    token = "synthetic-owner-token-for-job-notifier"
    api = TestClient(create_app(Settings("live_dry_run", token)),
                     headers={"Authorization": f"Bearer {token}"})
    assert api.put("/api/sources", json={
        "adapter": "job_notifier", "board": "canada", "employer": "JobNotifier",
        "page_polling_permitted": True,
    }).status_code == 200

    def posting(ident, *, country="canada", location="Toronto, ON"):
        return {
            "id": f"source-{ident}", "source": "Fixture board", "title": "Engineer",
            "company": "Sample", "country": country, "location": location,
            "url": f"https://job-boards.greenhouse.io/sample/jobs/{ident}",
            "firstSeenAt": "2026-11-28T05:00:00Z",
        }

    pages = [[posting(41), posting(99, country="usa")], [
        posting(42, country="both", location="Remote (Canada or US)"),
        posting(43, location="Remote US only"),
    ]]
    fetched = []
    broken = False

    def serve(request):
        if request.url.host == "my-job-notifier.vercel.app":
            second = request.url.params.get("cursor") == "second"
            if second and broken:
                return httpx.Response(503)
            return httpx.Response(200, json={
                "jobs": pages[int(second)], "total": sum(map(len, pages)),
                "next": None if second else "/api/jobs?cursor=second",
            })
        assert request.url.host == "boards-api.greenhouse.io"
        ident = int(request.url.path.rsplit("/", 1)[1])
        assert ident != 43
        fetched.append(ident)
        return httpx.Response(200, json={
            "id": ident, "title": "Software Engineer", "absolute_url": posting(ident)["url"],
            "location": {"name": "Toronto, Canada"}, "content": "SQL or PostgreSQL is required.",
            "first_published": "2026-11-22T00:00:00Z",
        })

    engine = database(database_target)

    def due():
        with transaction(engine) as conn:
            conn.execute(sources.update().values(next_poll="2000-01-01T00:00:00+00:00"))

    with httpx.Client(transport=httpx.MockTransport(serve)) as http:
        assert poll_once(engine, http) and len(fetched) == 1
        assert not poll_once(engine, http)
        engine.dispose()
        due()
        assert poll_once(engine, http) and set(fetched) == {41, 42}
        health = api.get("/api/sources").json()[0]["health"]
        assert health["count"] == 3 and health["details_verified"] == 2
        assert health["notifier_excluded"] == 1 and health["notifier_held"] == 1
        listed = api.get("/api/jobs").json()
        origin = next(item["notifier_observations"][0] for item in listed
                      if item["url"] == posting(41)["url"])
        assert origin["id"] == "source-41"
        assert origin["first_seen_at"] == "2026-11-28T05:00:00+00:00"
        assert any(item["application_readiness"] == "location_conflict" for item in listed)
        with engine.connect() as conn:
            assert sorted(conn.execute(select(jobs.c.version)).scalars()) == [1, 1, 2]

        pages[0] = [posting(99, country="usa")]
        broken = True
        due()
        assert poll_once(engine, http)
        assert not any(item.get("source_listed") is False for item in api.get("/api/jobs").json())
        broken = False
        due()
        assert poll_once(engine, http)
        delisted = next(item for item in api.get("/api/jobs").json()
                        if item["url"] == posting(41)["url"])
        assert delisted["open"] and not delisted["source_listed"]
        assert delisted["application_readiness"] == "source_delisted_unconfirmed"


@pytest.mark.skipif(not os.getenv("CAREER_AGENT_BROWSER_TEST_CHANNEL"), reason="Needs Chromium")
def test_rendered_browser_discovers_javascript_listings_without_posting():
    playwright = pytest.importorskip("playwright.sync_api")
    origin = "https://example.bamboohr.com"
    responses = {
        "/careers": '<main></main><script src="/listing.js"></script>',
        "/careers/42": '<main><div><div><h1>Engineer</h1><p>Toronto, Canada</p></div></div>'
        '<p>Experience with SQL and database migration is required.</p></main>',
        "/listing.js": 'document.querySelector("main").innerHTML = '
        '\'<h1>Current Openings</h1><a href="/careers/42">Engineer</a>\';'
        ' fetch("/track", {method: "POST"}).catch(() => {});',
    }
    relayed = []

    def feed(request):
        assert request.method == "GET"
        target = httpx.URL(request.url.params["url"])
        assert target.host == "example.bamboohr.com"
        assert target.path in responses
        relayed.append(target.path)
        content_type = "application/javascript" if target.path.endswith(".js") else "text/html"
        return httpx.Response(200, text=responses[target.path],
                              headers={"Content-Type": content_type})

    with playwright.sync_playwright() as pw, httpx.Client(
        base_url="http://fetch", transport=httpx.MockTransport(feed),
    ) as relay:
        browser = pw.chromium.launch(channel=os.environ["CAREER_AGENT_BROWSER_TEST_CHANNEL"])
        try:
            request = RenderJob(url=origin + "/careers", token="0" * 32)
            result = render_board(browser, request, relay)
        finally:
            browser.close()
    assert relayed == ["/careers", "/listing.js", "/careers/42"]
    assert result["backfill_complete"]
    [row] = result["rows"]
    assert row["title"] == "Engineer" and row["location"] == "Toronto, Canada"
    assert "SQL and database migration" in row["description"]


def test_public_browser_relay_only_allows_scoped_candidate_reads(monkeypatch):
    origin = "https://example.bamboohr.com"

    class Reader:
        host = "example.bamboohr.com"
        address = "93.184.216.34"

        def allows(self, url):
            return not url.endswith("/careers/99")

    monkeypatch.setattr("career_agent.rendered_careers.CareerPageReader", lambda _: Reader())
    monkeypatch.setattr("career_agent.rendered_careers.public_address", lambda _: Reader.address)
    resources = PublicResources(origin + "/careers")
    monkeypatch.setattr(resources, "fetch", lambda *_: ("text/html", b"fixture"))
    assert resources.get(origin + "/careers/42", "document")
    assert resources.get(origin + "/careers/42/detail", "xhr")
    assert resources.get("https://staticfe.bamboohr.com/assets/example.js", "script")
    assert resources.get(origin + "/careers/99", "document") is None
    assert resources.get(origin + "/api/v1/applicant_tracking/jobs", "xhr") is None
    assert resources.get(origin + "/careers/42/apply", "document") is None
    assert resources.get("https://other.bamboohr.com/careers", "document") is None
    assert resources.get("https://staticfe.bamboohr.com/assets/example.js", "document") is None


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
    client = TestClient(create_app(Settings("live_dry_run", token)),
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
    client = TestClient(create_app(Settings("live_dry_run", token)),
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
    client = TestClient(create_app(Settings("live_dry_run", token)),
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
    [source] = client.get("/api/sources").json()
    assert "Robots rules" in source["health"]["error"]
    [job] = client.get("/api/jobs").json()
    assert job["open"] and job["title"] == "Senior Analyst"


def test_career_page_rejects_private_or_mixed_dns_answers(monkeypatch):
    monkeypatch.setattr(career_pages.socket, "getaddrinfo", lambda *_args, **_kwargs: [
        (None, None, None, None, ("8.8.8.8", 443)),
        (None, None, None, None, ("127.0.0.1", 443)),
    ])
    with pytest.raises(ValueError, match="public addresses"):
        career_pages.public_address("employer.example")


def test_browser_rendered_career_page_has_actionable_failure(database_target, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_target)
    command.upgrade(Config("alembic.ini"), "head")
    token = "synthetic-career-diagnostics-owner-token"
    client = TestClient(create_app(Settings("live_dry_run", token)),
                        headers={"Authorization": f"Bearer {token}"})
    config = {
        "board": "https://employer.example/careers", "employer": "Synthetic",
        "adapter": "career_page", "scan_linked_pages": True, "page_polling_permitted": True,
    }
    assert client.put("/api/sources", json=config).status_code == 200
    engine = database(database_target)
    body = '<script type="application/ld+json">' + json.dumps({
        "@type": "JobPosting", "title": "Analyst", "description": "SQL required.",
        "url": "/careers/analyst",
    }) + "</script>"

    def response(_host, _address, target, *_args, **_options):
        if target == "/robots.txt":
            return "User-agent: *\nDisallow:"
        return body

    monkeypatch.setattr(career_pages, "public_address", lambda _: "8.8.8.8")
    monkeypatch.setattr(career_pages, "read_page_response", response)
    assert poll_once(engine, None)
    body = '<div id="app"></div><script src="/careers.js"></script>'
    with transaction(engine) as conn:
        conn.execute(sources.update().values(next_poll="2000-01-01"))
    assert poll_once(engine, None)
    [source] = client.get("/api/sources").json()
    assert source["health"]["error"] == (
        "No structured job postings or supported public board links were found on this page."
    )
    [job] = client.get("/api/jobs").json()
    assert job["open"] and job["title"] == "Analyst"


def test_linked_career_scan_rotates_within_approved_scope(database_target, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_target)
    command.upgrade(Config("alembic.ini"), "head")
    engine = database(database_target)
    token = "synthetic-linked-career-page-owner-token"
    client = TestClient(create_app(Settings("live_dry_run", token)),
                        headers={"Authorization": f"Bearer {token}"})
    config = {
        "board": "https://employer.example/careers", "employer": "Example",
        "adapter": "career_page", "scan_linked_pages": True,
    }
    assert client.put("/api/sources", json=config).status_code == 422
    assert client.put("/api/sources", json={
        **config, "page_polling_permitted": "false",
    }).status_code == 422
    config["page_polling_permitted"] = True
    assert client.put("/api/sources", json={
        **config, "board": "https://employer.example/",
    }).status_code == 422
    assert client.put("/api/sources", json=config).status_code == 200

    linked = ["/careers/" + slug for slug in "abcdefg"]
    unsafe = [
        "https://other.example/careers/z", "https://127.0.0.1/careers/z",
        "/careers/../other", "/careers/%2e%2e/other", "/careers/apply",
        "/careers/z?action=send", "/careers-other/z",
    ]
    seen = []
    limited = False

    def response(host, address, target, *_args, **_options):
        assert (host, address) == ("employer.example", "8.8.8.8")
        seen.append(target)
        if target == "/robots.txt":
            return "User-agent: *\nDisallow: /careers/b"
        if target == "/careers":
            return "".join(f'<a href="{url}">Job</a>' for url in linked + unsafe)
        if target == "/careers/c":
            raise ValueError("Synthetic invalid response")
        if limited:
            raise career_pages.CareerPageRateLimited("7200")
        return '<script type="application/ld+json">' + json.dumps({
            "@type": "JobPosting", "title": "Analyst " + target.rsplit("/", 1)[-1],
            "description": "SQL required.", "url": target,
        }) + "</script>"

    monkeypatch.setattr(career_pages, "public_address", lambda _: "8.8.8.8")
    monkeypatch.setattr(career_pages, "read_page_response", response)

    def poll():
        with transaction(engine) as conn:
            conn.execute(sources.update().values(next_poll="2000-01-01"))
        assert poll_once(engine, None)
        return client.get("/api/sources").json()[0]["health"]["linked_scan"]

    first = poll()
    assert seen == ["/robots.txt", "/careers", "/careers/a", "/careers/c",
                    "/careers/d", "/careers/e"]
    assert (first["checked"], first["available"], first["blocked"], first["failed"]) == (5, 7, 1, 1)
    assert not first["backfill_complete"]
    seen.clear()
    assert poll()["backfill_complete"]
    assert seen == ["/robots.txt", "/careers", "/careers/f", "/careers/g"]
    linked.append("/careers/aa")
    assert poll()["backfill_complete"]
    with engine.connect() as conn:
        saved = {item["url"]: item for item in conn.execute(select(jobs.c.data)).scalars()}
        assert len(saved) == 6 and all(item["open"] for item in saved.values())
        assert saved["https://employer.example/careers/g"]["initial_backfill"]
        assert not saved["https://employer.example/careers/aa"]["initial_backfill"]
    limited = True
    seen.clear()
    poll()
    [source] = client.get("/api/sources").json()
    assert seen == ["/robots.txt", "/careers", "/careers/e"]
    assert source["health"]["error"] == "Career site rate limit reached"
    assert datetime.fromisoformat(source["next_poll"]) - datetime.now(UTC) > timedelta(minutes=119)
    assert len(client.get("/api/jobs").json()) == 6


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
    client = TestClient(create_app(Settings("live_dry_run", owner)),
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
