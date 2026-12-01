import json
import os
import subprocess
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import select, text
from sqlalchemy.engine import make_url

from career_agent.ai_budget import (
    REQUEST_LEASE,
    Budget,
    ProviderBusy,
    active_requests,
    daily_usage,
    monthly_usage,
    reserve_request,
    settle_request,
    task_usage,
)
from career_agent.browser import ControlledATS, PreparedForm
from career_agent.browser_broker import IsolatedATS
from career_agent.controlled_demo import (
    FIXTURE_ID,
    SCREENING_ANSWER,
    SCREENING_QUESTION,
    ControlledMatchProvider,
    seed_controlled_demo,
)
from career_agent.discovery import Source, poll_once, record_postings, save_source, update_jobs
from career_agent.documents import artifacts, generate_once, render_resume
from career_agent.isolated_browser import create_broker
from career_agent.knowledge import Fact, import_batches, import_segments, profile_row, save_fact
from career_agent.main import create_app
from career_agent.matching import (
    Findings,
    activate_match_config,
    analyze_once,
    assessments,
    configured_budget,
)
from career_agent.preparation import mapping_fields, prepare_controlled_once, requeue_controlled
from career_agent.review import (
    ReviewConflict,
    application,
    attempts,
    claim_one,
    decide,
    deliver_one,
    freeze_restored_queue,
    inbox_delivery,
    invalidate_one,
    reconcile_one,
    recover_one,
    run_intent,
    snapshot,
    stage,
    stage_manual_once,
    update_policy,
)
from career_agent.settings import Settings
from career_agent.storage import (
    applications,
    database,
    jobs,
    outbox,
    receipts,
    snapshots,
    transaction,
)
from career_agent.worker import review_once
from career_agent.worker_health import write_heartbeat

NOW = datetime(2026, 11, 28, 16, tzinfo=UTC)
FORM = {"name": "Synthetic Owner", "email": "owner@example.invalid"}
TOKEN = "synthetic-review-owner-token-over-32-chars"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_mapping_choices_exclude_declarations_and_contact_fields():
    schema = [
        {"name": name, "label": label, "kind": kind, "required": True,
         "max_length": 100, "options": [], "accept": ""}
        for name, label, kind in (
            ("tools", "Tools used", "text"),
            ("attestation", "Describe your experience with visa sponsorship", "textarea"),
            ("email", "Tools used", "text"),
            ("consent", "Tools used", "checkbox"),
        )
    ]
    choices = mapping_fields({
        "form": {"unresolved": [field["name"] for field in schema], "schema": schema},
    })
    assert list(choices) == ["tools"]


def test_shared_ai_budget_serializes_task_reservations(store):
    engine, _ = store
    budget = Budget("0.000200", "2", "5", daily_usd="0.000090")
    with transaction(engine) as conn:
        conn.execute(outbox.insert().values(
            id="match-cost:2026-11", status="quota", data={"estimated_micros": 10},
        ))

    def claim(task):
        with transaction(engine) as conn:
            return reserve_request(conn, budget, task, NOW, 80)

    with ThreadPoolExecutor(2) as pool:
        reservations = list(pool.map(claim, ["matching", "synthetic-smoke"]))
    accepted, = filter(None, reservations)
    usage = {"input_tokens": 3, "output_tokens": 2}
    with transaction(engine) as conn:
        assert monthly_usage(conn, "2026-11")["reserved_micros"] == 80
        assert settle_request(conn, accepted, budget, usage) == 16
        assert settle_request(conn, accepted, budget, usage) is None
        assert monthly_usage(conn, "2026-11") == {
            "estimated_micros": 26, "reserved_micros": 0, "calls": 1, **usage,
        }
        assert daily_usage(conn, "2026-11-28")["estimated_micros"] == 16
        assert reserve_request(conn, budget, "matching", NOW, 80) is None
        assert reserve_request(conn, budget, "matching", NOW + timedelta(days=1), 80)


def test_task_caps_preserve_shared_allowance_for_owner_requests(store):
    engine, _ = store
    budget = Budget(
        "0.001", "2", "5", daily_usd="0.000300", daily_calls=3,
        task_limits='{"matching":{"daily_usd":0.000080,"monthly_usd":0.000095,"daily_calls":1}}',
    )

    def reserve(task, when=NOW, estimate=80):
        with transaction(engine) as conn:
            return reserve_request(conn, budget, task, when, estimate)

    assert reserve("matching", estimate=81) is None
    with ThreadPoolExecutor(2) as pool:
        accepted, = filter(None, pool.map(reserve, ["matching", "matching"]))
    day = NOW.date().isoformat()
    usage = {"input_tokens": 3, "output_tokens": 2}
    with transaction(engine) as conn:
        assert task_usage(conn, "matching", day)["reserved_micros"] == 80
        assert settle_request(conn, accepted, budget, usage) == 16
        assert settle_request(conn, accepted, budget, usage) is None
        assert task_usage(conn, "matching", day) == {
            "estimated_micros": 16, "reserved_micros": 0, "calls": 1, **usage,
        }
    assert reserve("matching", estimate=1) is None
    assert reserve("material-drafting")
    assert reserve("resume-evidence-extraction")
    assert reserve("synthetic-smoke", estimate=1) is None

    tomorrow = NOW + timedelta(days=1)
    assert reserve("matching", when=tomorrow) is None
    assert reserve("matching", when=tomorrow, estimate=79)
    assert reserve("matching", when=tomorrow.replace(month=12))
    with engine.connect() as conn:
        assert daily_usage(conn, day)["calls"] == 3
        assert monthly_usage(conn, "2026-11")["reserved_micros"] == 239
        assert task_usage(conn, "matching", "2026-11")["reserved_micros"] == 79


def test_shared_ai_slot_recovers_after_restart_without_releasing_spend(store):
    engine, _ = store
    budget = Budget("1", "2", "5", concurrency=1)
    lease_end = NOW + REQUEST_LEASE
    with transaction(engine) as conn:
        abandoned = reserve_request(conn, budget, "matching", NOW, 80)
    engine.dispose()
    restarted = database(engine.url.render_as_string(hide_password=False))
    with transaction(restarted) as conn:
        with pytest.raises(ProviderBusy):
            reserve_request(conn, budget, "synthetic-smoke", lease_end - timedelta(seconds=1), 80)
        assert daily_usage(conn, NOW.date().isoformat())["calls"] == 1
        current = reserve_request(conn, budget, "synthetic-smoke", lease_end, 90)
        assert monthly_usage(conn, "2026-11")["reserved_micros"] == 170
        reported = {"input_tokens": 3, "output_tokens": 2}
        assert settle_request(conn, abandoned, budget, reported) == 16
        assert set(active_requests(conn, lease_end)) == {current}
        settle_request(conn, current, budget, None)
        assert not active_requests(conn, lease_end)
        assert monthly_usage(conn, "2026-11")["reserved_micros"] == 90
        assert reserve_request(conn, budget, "material-drafting", lease_end, 80)
    restarted.dispose()


@pytest.mark.parametrize("first", ["matching", "resume-evidence-extraction"])
def test_owner_import_and_worker_share_provider_slot(store, monkeypatch, first):
    engine, _ = store
    monkeypatch.setenv("CAREER_AGENT_AI_IMPORTS_ENABLED", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-test-key")
    monkeypatch.setenv("CAREER_AGENT_MATCH_MODEL", "synthetic-concurrency")
    monkeypatch.setenv("CAREER_AGENT_AI_MONTHLY_USD", "1")
    monkeypatch.setenv("CAREER_AGENT_AI_DAILY_USD", "")
    monkeypatch.setenv("CAREER_AGENT_AI_DAILY_CALLS", "")
    monkeypatch.setenv("CAREER_AGENT_AI_TASK_LIMITS", "")
    monkeypatch.setenv("CAREER_AGENT_AI_TASK_MODELS", "")
    monkeypatch.setenv("CAREER_AGENT_MATCH_INPUT_USD_PER_MILLION", "2")
    monkeypatch.setenv("CAREER_AGENT_MATCH_OUTPUT_USD_PER_MILLION", "5")
    monkeypatch.setenv("CAREER_AGENT_AI_CONCURRENCY", "1")
    budget = configured_budget()
    with transaction(engine) as conn:
        save_fact(conn, Fact(
            kind="skill", title="SQL", text="Built synthetic SQL reports.", provenance="Fixture",
        ), "shared-slot-skill", 1, "verified", insert=True)
        update_jobs(conn, Source(adapter="greenhouse", board="fixture", employer="Example"), {
            "slot": {"title": "Analyst", "description": "SQL required."},
        }, datetime.now(UTC))

    started, release = Event(), Event()
    calls = []

    def exchange(task):
        calls.append(task)
        if task == first:
            started.set()
            assert release.wait(10)
        return {"input_tokens": 3, "output_tokens": 2}

    class Provider:
        model = "synthetic-concurrency"

        def assess(self, *_):
            return Findings(requirements=[]), exchange("matching")

        def structured(self, *, text_format, **_):
            return text_format(evidence_indices=[0]), exchange("resume-evidence-extraction")

    monkeypatch.setattr("career_agent.matching.OpenAIProvider", lambda *_: Provider())
    client = TestClient(create_app(Settings("live_dry_run", TOKEN)), headers=AUTH)

    def run_match():
        return analyze_once(engine, Provider(), 3, budget)

    def run_import():
        return client.post("/api/imports/resume-text", json={
            "extraction": "ai", "text": "Experience\n- Wrote synthetic inventory reports.",
        })

    matching_first = first == "matching"
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(run_match if matching_first else run_import)
        try:
            assert started.wait(10)
            if matching_first:
                blocked = run_import()
                assert blocked.status_code == 429 and "slots are busy" in blocked.json()["detail"]
            else:
                assert not run_match()
                with engine.connect() as conn:
                    task = conn.execute(select(outbox.c.data).where(
                        outbox.c.status == "pending",
                    )).scalar_one()
                    assert not task.get("tries")
            status = client.get("/api/operations").json()["ai_budget"]
            assert status["limits"]["concurrency"] == status["in_flight"] == 1
            assert status["today"]["calls"] == 1
            assert calls == [first]
        finally:
            release.set()
        completed = pending.result(timeout=10)

    if matching_first:
        assert completed and run_import().status_code == 201
    else:
        assert completed.status_code == 201 and run_match()
    status = client.get("/api/operations").json()["ai_budget"]
    assert status["in_flight"] == status["today"]["reserved_micros"] == 0
    assert status["today"]["calls"] == 2


def test_rollout_can_settle_a_reservation_without_task_buckets(store):
    engine, _ = store
    budget = Budget("1", "2", "5")
    day = NOW.date().isoformat()
    month = day[:7]
    with transaction(engine) as conn:
        counter = {
            "estimated_micros": 0, "reserved_micros": 80, "calls": 1,
            "input_tokens": 0, "output_tokens": 0,
        }
        conn.execute(outbox.insert().values([
            {"id": "ai-cost:" + month, "status": "quota", "data": counter},
            {"id": "ai-day:" + day, "status": "quota", "data": counter},
            {"id": "ai-reservation:legacy", "status": "quota", "data": {
                "task": "matching", "month": month, "day": day, "estimated_micros": 80,
            }},
        ]))
        usage = {"input_tokens": 3, "output_tokens": 2}
        assert settle_request(conn, "ai-reservation:legacy", budget, usage) == 16
        assert monthly_usage(conn, month)["estimated_micros"] == 16
        assert task_usage(conn, "matching", month)["calls"] == 0


def test_ai_settlement_keeps_admitted_rates_after_configuration_changes(store):
    engine, _ = store
    original = Budget("1", "2.25", "5", model="fixture-original")
    replacement = Budget("1", "9", "15", model="fixture-replacement")
    with transaction(engine) as conn:
        reservation = reserve_request(conn, original, "material-drafting", NOW, 100)
    with transaction(engine) as conn:
        usage = {"input_tokens": 3, "output_tokens": 2}
        assert settle_request(conn, reservation, replacement, usage) == 17
        assert task_usage(conn, "material-drafting", "2026-11")["estimated_micros"] == 17
        assert monthly_usage(conn, "2026-11")["reserved_micros"] == 0


@pytest.mark.parametrize("limits", [
    '{"unrecognized":{"daily_calls":1}}',
    '{"matching":{"daily_calls":true}}',
    '{"matching":{"daily_usd":NaN}}',
    '{"matching":{"monthly_usd":2}}',
    '{"matching":{"daily_usd":0.02,"monthly_usd":0.01}}',
])
def test_invalid_task_limits_fail_closed(limits):
    with pytest.raises(ValueError, match="AI"):
        Budget("1", "2", "5", task_limits=limits)


@pytest.fixture
def store(monkeypatch, database_target):
    url = database_target
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "0006_resume_artifacts")
    engine = database(url)
    data = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    writer.write(data)
    pdf = data.getvalue()
    tex = "Synthetic résumé"
    with transaction(engine) as conn:
        conn.execute(jobs.insert().values(
            id="job", source="fixture", external_id="job", version=1, data={
                "title": "Analyst", "employer": "Example", "open": True,
                "url": "http://127.0.0.1:3210/contact",
            },
        ))
        conn.execute(artifacts.insert().values(
            id="artifact", job_id="job", job_version=1, profile_revision=0, config_key="fixture",
            status="ready", data={
                "tex": tex, "pdf": b64encode(pdf).decode(),
                "pdf_sha256": sha256(pdf).hexdigest(),
                "tex_sha256": sha256(tex.encode()).hexdigest(),
                "verified_claims": [{"id": "fact", "text": "Validated inventory with SQL."}],
            },
        ))
    command.upgrade(Config("alembic.ini"), "head")
    return engine, pdf


def state(engine, ident):
    with engine.connect() as conn:
        return application(conn, ident)


def prepare(engine, pdf, auto_submit=True):
    if auto_submit:
        update_policy(engine, 0, auto_submit=True, paused=False, mode="demo")
    with transaction(engine) as conn:
        return stage(conn, "artifact", NOW, mode="demo", prepared=PreparedForm(
            "schema", FORM, sha256(pdf).hexdigest(), (),
        ))


def notify(engine):
    assert deliver_one(engine, inbox_delivery, lambda: NOW)
    assert deliver_one(engine, inbox_delivery, lambda: NOW + timedelta(hours=22))


def test_owner_erasure_clears_workspace_and_fences_active_writes(store):
    engine, pdf = store
    client = TestClient(create_app(Settings("demo", TOKEN)))
    assert client.put("/api/profile", headers=AUTH, params={"revision": 0},
                      json={"name": "Synthetic Private Owner"}).status_code == 200
    assert client.post("/api/imports/resume-text", headers=AUTH, json={
        "text": "Synthetic private evidence.",
    }).status_code == 201
    with transaction(engine) as conn:
        revision = profile_row(conn).revision
        conn.execute(artifacts.update().values(profile_revision=revision))
        save_source(conn, Source(adapter="greenhouse", board="fixture", employer="Example"), NOW)
        conn.execute(outbox.insert().values(
            id="match-cost:2026-11", status="quota", data={"estimated_micros": 123},
        ))
        conn.execute(receipts.insert().values(attempt="fixture", data={"reference": "private"}))
    assert client.put("/api/privacy/retention", headers=AUTH, json={
        "revision": 0, "source_days": 30,
    }).status_code == 200
    body = {"profile_revision": revision, "confirmation": "DELETE WORKSPACE DATA"}
    path = "/api/privacy/erase"
    assert client.post(path, json=body).status_code == 401
    wrong_phrase = client.post(path, headers=AUTH, json={**body, "confirmation": "delete"})
    assert wrong_phrase.status_code == 422
    assert client.post(path, headers=AUTH, json={**body, "profile_revision": 0}).status_code == 409
    ident = prepare(engine, pdf, auto_submit=False)
    row = state(engine, ident)
    decide(engine, ident, row.data["version"], row.data["snapshot_id"], "approve", NOW)
    intent = claim_one(engine, "demo", NOW)
    assert intent and client.post(path, headers=AUTH, json=body).status_code == 409
    run_intent(engine, intent, lambda key, package, _: {
        "intent": key, "snapshot_hash": package["hash"], "reference": "synthetic-receipt",
    }, lambda: NOW, verify=lambda *_: True)
    assert state(engine, ident).status == "submitted"
    with transaction(engine) as conn:
        conn.execute(outbox.update().where(outbox.c.status == "queued").values(status="notifying"))
    assert client.post(path, headers=AUTH, json=body).status_code == 409
    with transaction(engine) as conn:
        conn.execute(outbox.update().where(outbox.c.status == "notifying").values(status="queued"))
    assert client.post(path, headers=AUTH, json=body).json() == {"status": "erased"}
    assert client.post(path, headers=AUTH, json=body).status_code == 409
    assert client.get("/api/profile", headers=AUTH).json()["profile"]["name"] == ""
    assert client.get("/api/activity", headers=AUTH).json() == []
    assert client.get("/api/review-policy", headers=AUTH).json()["paused"]
    assert not client.get("/api/review-policy", headers=AUTH).json()["auto_submit"]
    privacy = client.get("/api/privacy", headers=AUTH).json()
    assert not any(privacy["counts"].values()) and privacy["retention"]["source_days"] is None
    with engine.connect() as conn:
        for table in (jobs, snapshots, attempts, receipts, import_batches, import_segments):
            assert conn.execute(select(table)).first() is None
        assert monthly_usage(conn, "2026-11")["estimated_micros"] == 123
    engine.dispose()
    assert client.get("/api/experience", headers=AUTH).json() == []


def test_matching_finishes_charging_without_recreating_erased_data(store):
    engine, _ = store
    client = TestClient(create_app(Settings("live_dry_run", TOKEN)), headers=AUTH)
    with transaction(engine) as conn:
        save_fact(conn, Fact(
            kind="skill", title="Synthetic skill", text="Synthetic reports.", provenance="Fixture",
        ), "synthetic-skill", 1, "verified", insert=True)
        revision = profile_row(conn).revision
        update_jobs(conn, Source(adapter="greenhouse", board="fixture", employer="Example"), {
            "posting": {"title": "Analyst", "description": "Synthetic work"},
        }, datetime.now(UTC))

    class Provider:
        model = "synthetic-erasure"

        def assess(self, *_):
            erased = client.post("/api/privacy/erase", json={
                "profile_revision": revision, "confirmation": "DELETE WORKSPACE DATA",
            })
            assert erased.status_code == 200
            return Findings(requirements=[]), {"input_tokens": 12, "output_tokens": 8}

    assert analyze_once(engine, Provider(), 1, Budget("1", "2", "5"))
    with engine.connect() as conn:
        assert conn.execute(select(assessments)).first() is None
        assert conn.execute(select(jobs)).first() is None
        assert monthly_usage(conn, datetime.now(UTC).strftime("%Y-%m"))["estimated_micros"] == 64


def test_exact_deadline_restart_and_concurrent_claim(store):
    engine, pdf = store
    ident = prepare(engine, pdf)
    assert claim_one(engine, "demo", NOW + timedelta(hours=24)) is None
    notify(engine)
    row = state(engine, ident)
    assert datetime.fromisoformat(row.data["deadline"]) == NOW + timedelta(hours=24)
    assert claim_one(engine, "demo", NOW + timedelta(hours=24, seconds=-1)) is None
    engine.dispose()
    with ThreadPoolExecutor(2) as workers:
        intents = list(workers.map(lambda _: claim_one(
            engine, "demo", NOW + timedelta(hours=24),
        ), range(2)))
    intent, = [item for item in intents if item]
    calls = []

    def submit(key, package, uploaded):
        calls.append(key)
        assert uploaded == pdf and package["form"]["fields"] == FORM
        return {"intent": key, "reference": "controlled-1", "snapshot_hash": package["hash"]}

    for _ in range(2):
        run_intent(engine, intent, submit, lambda: NOW + timedelta(hours=24),
                   verify=lambda frozen, contents: True)
    assert calls == [intent]
    saved = state(engine, ident)
    assert saved.status == "submitted"
    assert saved.data["decision"] == "policy_timeout"
    assert saved.data["receipt"]["reference"] == "controlled-1"


def test_immediate_approval_racing_timeout_reserves_one_intent(store):
    engine, pdf = store
    ident = prepare(engine, pdf)
    notify(engine)
    row = state(engine, ident)
    due = NOW + timedelta(hours=24)

    def approve():
        try:
            decide(engine, ident, row.data["version"], row.data["snapshot_id"], "approve", due)
        except ReviewConflict:
            return

    with ThreadPoolExecutor(3) as workers:
        decisions = [workers.submit(approve), *[workers.submit(claim_one, engine, "demo", due)
                                                for _ in range(2)]]
        intents = [worker.result() for worker in decisions]
    intent, = [item for item in intents if item]
    assert state(engine, ident).status == "submitting"
    assert claim_one(engine, "demo", due) is None
    with engine.connect() as conn:
        assert conn.execute(select(attempts.c.id)).scalar_one() == intent


def test_model_configuration_change_holds_existing_review(store):
    engine, pdf = store
    ident = prepare(engine, pdf)
    notify(engine)
    activate_match_config(engine, ControlledMatchProvider(), True)
    assert invalidate_one(engine, NOW)
    assert state(engine, ident).status == "held"
    assert claim_one(engine, "demo", NOW + timedelta(hours=24)) is None


def test_expired_preparation_lease_fences_old_worker(store):
    engine, _ = store
    with transaction(engine) as conn:
        job = conn.execute(select(jobs.c.data)).scalar_one()
        conn.execute(jobs.update().values(data={**job, "fixture_profile_revision": 0}))
        conn.execute(outbox.insert().values(id="prepare:artifact", status="queued", data={
            "type": "controlled_preparation", "artifact_id": "artifact",
            "tries": 0, "due": NOW.isoformat(timespec="microseconds"),
        }))
    started, release = Event(), Event()
    instant = NOW

    class Portal:
        def accepts(self, _):
            return True

        def prepare(self, marker, _contact, _pdf, digest, **_):
            if marker == "old":
                started.set()
                assert release.wait(timeout=5)
            return PreparedForm(marker, FORM, digest, ())

    portal = Portal()
    with ThreadPoolExecutor(1) as worker:
        old = worker.submit(prepare_controlled_once, engine, portal, "old", lambda: instant)
        try:
            assert started.wait(timeout=5)
            assert not prepare_controlled_once(engine, portal, "new", lambda: instant)
            instant += timedelta(minutes=2)
            assert prepare_controlled_once(engine, portal, "new", lambda: instant)
        finally:
            release.set()
        assert old.result(timeout=5)
    with engine.connect() as conn:
        row = conn.execute(select(applications)).mappings().one()
        assert snapshot(conn, row.data["snapshot_id"])["form"]["fingerprint"] == "new"
        assert conn.execute(select(outbox.c.status).where(
            outbox.c.id == "prepare:artifact",
        )).scalar_one() == "prepared"


def test_due_review_reminder_takes_priority_over_notification_backlog(store):
    engine, pdf = store
    ident = prepare(engine, pdf)
    assert deliver_one(engine, inbox_delivery, lambda: NOW)
    row = state(engine, ident)
    with transaction(engine) as conn:
        conn.execute(outbox.insert(), [
            {"id": f"backlog:{index}", "status": "queued", "data": {
                "type": "review_notice", "kind": "manual", "application_id": ident,
                "snapshot_id": row.data["snapshot_id"], "tries": 0,
                "due": NOW.isoformat(timespec="microseconds"),
            }} for index in range(50)
        ])
    assert deliver_one(engine, inbox_delivery, lambda: NOW + timedelta(hours=22))
    assert state(engine, ident).data["reminder_sent"]
    assert claim_one(engine, "demo", NOW + timedelta(hours=24))


def test_owner_can_request_one_notification_test_per_hour(store):
    engine, _ = store
    client = TestClient(create_app(Settings("demo", TOKEN)))
    path = "/api/operations/notification-test"
    assert client.post(path).status_code == 401
    assert client.post(path, headers=AUTH).status_code == 202
    assert client.post(path, headers=AUTH).status_code == 409
    queued = client.get("/api/operations", headers=AUTH).json()["notification_test"]
    assert queued["status"] == "queued"
    observed = []

    def inbox(notice):
        observed.append(notice)
        return True

    assert deliver_one(engine, inbox)
    assert len(observed) == 1 and observed[0]["application_id"] is None
    delivered = client.get("/api/operations", headers=AUTH).json()["notification_test"]
    assert delivered == {**queued, "status": "delivered", "channel": "smtp"}
    assert any(item["kind"] == "notification.test"
               for item in client.get("/api/activity", headers=AUTH).json())


@pytest.mark.parametrize("action", ["hold", "reject", "pause", "form_drift", "closed"])
def test_blocks_after_claim_before_send(store, action):
    engine, pdf = store
    ident = prepare(engine, pdf, auto_submit=False)
    row = state(engine, ident)
    decide(engine, ident, row.data["version"], row.data["snapshot_id"], "approve", NOW)
    assert claim_one(engine, "live_dry_run", NOW) is None
    intent = claim_one(engine, "demo", NOW)
    row = state(engine, ident)
    if action in {"hold", "reject"}:
        decide(engine, ident, row.data["version"], row.data["snapshot_id"], action, NOW)
    elif action == "pause":
        update_policy(engine, 0, auto_submit=False, paused=True, mode="demo")
    elif action == "closed":
        with transaction(engine) as conn:
            posting = conn.execute(select(jobs.c.data).where(jobs.c.id == "job")).scalar_one()
            conn.execute(jobs.update().where(jobs.c.id == "job").values(
                data={**posting, "open": False},
            ))
    run_intent(engine, intent, lambda *_: pytest.fail("Unexpected send"), lambda: NOW,
               verify=lambda *_: action != "form_drift")
    assert state(engine, ident).status in {"held", "rejected"}


def test_notification_failures_and_uncertain_send_never_retry(store):
    engine, pdf = store
    ident = prepare(engine, pdf)
    start = NOW
    for _ in range(4):
        assert deliver_one(engine, lambda _: False, lambda: start)
        start += timedelta(minutes=20)
    held = state(engine, ident)
    assert held.status == "held" and held.data["deadline"] is None
    with transaction(engine) as conn:
        assert stage(conn, "artifact", start, mode="demo", prepared=PreparedForm(
            "schema", FORM, sha256(pdf).hexdigest(), (),
        )) == ident
    row = state(engine, ident)
    with pytest.raises(ReviewConflict):
        decide(engine, ident, held.data["version"], held.data["snapshot_id"], "approve", start)
    decide(engine, ident, row.data["version"], row.data["snapshot_id"], "approve", start)
    intent = claim_one(engine, "demo", start)
    run_intent(engine, intent, lambda *_: None, lambda: start, verify=lambda *_: True)
    assert state(engine, ident).status == "uncertain"
    assert claim_one(engine, "demo", start + timedelta(minutes=3)) is None
    assert not recover_one(engine, start + timedelta(minutes=3))


def test_review_is_24_elapsed_hours_across_dst(store):
    engine, pdf = store
    local_zone = ZoneInfo("America/Toronto")
    local_start = datetime(2026, 11, 1, 0, 30, tzinfo=local_zone)
    start = local_start.astimezone(UTC)
    with transaction(engine) as conn:
        ident = stage(conn, "artifact", start, mode="demo", prepared=PreparedForm(
            "schema", FORM, sha256(pdf).hexdigest(), (),
        ))
    assert deliver_one(engine, inbox_delivery, lambda: start)
    deadline = datetime.fromisoformat(state(engine, ident).data["deadline"])
    assert deadline - start == timedelta(hours=24)
    assert deadline.astimezone(local_zone).hour == 23


@pytest.mark.parametrize("result", ["valid", "invented", "stale", "budget", "disabled", "failure"])
def test_manual_ai_drafts_use_current_evidence_and_budget(store, monkeypatch, result):
    engine, _ = store
    fact = Fact(kind="skill", title="SQL", text="Validated inventory with SQL.",
                provenance="Synthetic work log")
    with transaction(engine) as conn:
        save_fact(conn, fact, "fact", 1, "verified", insert=True)
        row = conn.execute(select(artifacts.c.data)).scalar_one()
        conn.execute(artifacts.update().values(
            profile_revision=profile_row(conn).revision,
            data={**row, "verified_claims": [
                {**row["verified_claims"][0], "evidence_revisions": {"fact": 1}},
            ]},
        ))
    with transaction(engine) as conn:
        ident = stage(conn, "artifact", NOW)
    old = state(engine, ident)
    client = TestClient(create_app(Settings("live_dry_run", TOKEN)), headers=AUTH)
    calls = []

    class Provider:
        model = "synthetic-contract"

        def structured(self, *, payload, text_format, **_):
            calls.append(payload)
            assert payload == {
                "job_title": "Analyst",
                "questions": [{
                    "index": 0, "text": "Describe a project using SQL", "max_length": 80,
                }],
                "claims": [{"index": 0, "text": fact.text}],
            }
            if result == "failure":
                raise ValueError("Synthetic response failure before usage was available")
            if result == "stale":
                with transaction(engine) as conn:
                    save_fact(conn, fact, "fact", 2, "retired")
            return text_format(
                answers=[{
                    "question_index": 0, "claim_indices": [99 if result == "invented" else 0],
                }],
            ), {"input_tokens": 12, "output_tokens": 8}

    monkeypatch.setenv("CAREER_AGENT_AI_DRAFTS_ENABLED", "0" if result == "disabled" else "1")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-test-key")
    monkeypatch.setenv("CAREER_AGENT_AI_MONTHLY_USD", "0.000001" if result == "budget" else "1")
    monkeypatch.setenv("CAREER_AGENT_AI_DAILY_USD", "")
    monkeypatch.setenv("CAREER_AGENT_AI_DAILY_CALLS", "")
    monkeypatch.setenv("CAREER_AGENT_AI_CONCURRENCY", "1")
    monkeypatch.setenv("CAREER_AGENT_AI_TASK_LIMITS", "")
    monkeypatch.setenv("CAREER_AGENT_AI_TASK_MODELS",
                       '{"material-drafting":{"model":"synthetic-contract",'
                       '"input_usd_per_million":"2","output_usd_per_million":"5"}}')

    def connect(_key, model):
        assert model == Provider.model
        return Provider()

    monkeypatch.setattr("career_agent.matching.OpenAIProvider", connect)
    response = client.post(f"/api/applications/{ident}/materials", json={
        "version": old.data["version"], "artifact_id": "artifact",
        "use_ai": True, "questions": [
            {"question": "Describe a project using SQL", "max_length": 80},
            {"question": "Describe your experience with work visa sponsorship"},
        ],
    })
    assert response.status_code == {
        "valid": 200, "invented": 503, "stale": 409, "budget": 429, "disabled": 503, "failure": 503,
    }[result], response.text
    assert len(calls) == (0 if result in {"budget", "disabled"} else 1)
    usage = client.get("/api/operations").json()["ai_budget"]
    assert usage["in_flight"] == 0
    assert usage["estimated_micros"] == (64 if calls and result != "failure" else 0)
    assert (usage["reserved_micros"] > 0) == (result == "failure")
    current = client.get(f"/api/applications/{ident}").json()
    if result != "valid":
        assert current["snapshot_id"] == old.data["snapshot_id"]
        return
    assert current["snapshot_id"] != old.data["snapshot_id"] and current["status"] == "manual"
    package = current["snapshot"]["materials"]
    assert package["ai_draft"]["model"] == "synthetic-contract"
    draft, held = package["answers"]
    assert draft["value"] == fact.text and draft["evidence_revisions"] == {"fact": 1}
    assert draft["status"] == "draft_for_review"
    assert held["status"] == "held"


def test_manual_handoff_activity_and_outcome_api(store):
    engine, _ = store
    assert stage_manual_once(engine, NOW)
    assert not stage_manual_once(engine, NOW)
    assert deliver_one(engine, inbox_delivery, lambda: NOW)
    write_heartbeat(engine, "review", {"review": True}, datetime.now(UTC))
    client = TestClient(create_app(Settings("live_dry_run", TOKEN)))
    assert client.get("/api/applications").status_code == 401
    health = client.get("/api/operations", headers=AUTH).json()
    assert health["workers"][0]["role"] == "review" and health["workers"][0]["recent"]
    assert health["daily"]["confirmed"] == 0 and health["daily"]["input_tokens"] == 0
    row, = client.get("/api/applications", headers=AUTH).json()
    assert row["status"] == "manual" and row["deadline"] is None
    path = f"/api/applications/{row['id']}"
    stored = client.get(path, headers=AUTH)
    assert stored.headers["Cache-Control"] == "no-store"
    assert stored.json()["snapshot"]["artifact_id"] == "artifact"
    assert stored.json()["resume_evidence"] == [
        {"id": "fact", "text": "Validated inventory with SQL."},
    ]
    revised = client.post(path + "/materials", headers=AUTH, json={
        "version": row["version"], "artifact_id": "artifact",
        "questions": [{"question": "Unknown question"}],
    })
    assert revised.status_code == 200
    new = client.get(path, headers=AUTH).json()
    assert new["snapshot_id"] != row["snapshot_id"]
    assert new["snapshot"]["materials"]["answers"][0]["status"] == "held"
    with engine.connect() as conn:
        assert snapshot(conn, row["snapshot_id"])["materials"] == {}
    assert client.post(path + "/materials", headers=AUTH, json={
        "version": new["version"], "artifact_id": "artifact",
        "cover_letter_text": "Owner-authored synthetic letter.",
        "questions": [{"question": "Unknown question"}],
        "edited_answers": [{"question": "Unknown question?", "value": "Owner response."}],
    }).status_code == 200
    new = client.get(path, headers=AUTH).json()
    assert new["snapshot"]["materials"]["cover_letter"]["status"] == "owner_edit"
    assert new["snapshot"]["materials"]["answers"][0]["value"] == "Owner response."
    result = client.put(path + "/outcome", headers=AUTH, json={
        "version": new["version"], "outcome": "interview",
    })
    assert result.json()["outcome"] == "interview"
    assert any(item["kind"] == "notification.manual"
               for item in client.get("/api/activity", headers=AUTH).json())
    assert client.put("/api/review-policy", headers=AUTH, json={
        "revision": 0, "auto_submit": True, "paused": False,
    }).status_code == 409


def test_expired_send_is_reconciled_by_matching_receipt_without_retry(store):
    engine, pdf = store
    ident = prepare(engine, pdf, auto_submit=False)
    row = state(engine, ident)
    decide(engine, ident, row.data["version"], row.data["snapshot_id"], "approve", NOW)
    intent = claim_one(engine, "demo", NOW)
    with transaction(engine) as conn:
        conn.execute(attempts.update().where(attempts.c.id == intent).values(state="sending"))
        frozen = snapshot(conn, row.data["snapshot_id"])
    later = NOW + timedelta(minutes=2)
    assert recover_one(engine, later)
    assert state(engine, ident).status == "uncertain"
    assert not claim_one(engine, "demo", later)
    assert reconcile_one(engine, lambda *_: {
        "intent": intent, "reference": "wrong", "snapshot_hash": "other",
    }, later)
    assert state(engine, ident).status == "uncertain"
    assert reconcile_one(engine, lambda *_: {
        "intent": intent, "reference": "actual", "snapshot_hash": frozen["hash"],
    }, later + timedelta(minutes=5))
    assert state(engine, ident).data["receipt"]["reference"] == "actual"


def test_definite_pre_send_cancellation_can_reprepare_and_send_one_new_snapshot(store):
    engine, pdf = store
    ident = prepare(engine, pdf, auto_submit=False)
    first = state(engine, ident)
    decide(engine, ident, first.data["version"], first.data["snapshot_id"], "approve", NOW)
    void = claim_one(engine, "demo", NOW)
    later = NOW + timedelta(minutes=2)
    assert recover_one(engine, later)
    assert state(engine, ident).status == "held"
    with transaction(engine) as conn:
        assert stage(conn, "artifact", later, mode="demo", prepared=PreparedForm(
            "new-schema", FORM, sha256(pdf).hexdigest(), (),
        )) == ident
    second = state(engine, ident)
    assert first.data["snapshot_id"] != second.data["snapshot_id"]
    decide(engine, ident, second.data["version"], second.data["snapshot_id"], "approve", later)
    current = claim_one(engine, "demo", later)
    calls = []

    def submit(ident, frozen, _):
        calls.append(ident)
        return {"intent": ident, "snapshot_hash": frozen["hash"], "reference": "reviewed-again"}

    for intent in (void, current, current):
        run_intent(engine, intent, submit, lambda: later, verify=lambda *_: True)
    assert calls == [current]
    with engine.connect() as conn:
        assert dict(conn.execute(select(attempts.c.id, attempts.c.state)).all()) == {
            void: "void", current: "submitted",
        }


def test_attempt_migration_preserves_populated_review_history(database_target, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_target)
    config = Config("alembic.ini")
    command.upgrade(config, "0008_import_provenance")
    engine = database(database_target)
    history = {"reference": "synthetic-confirmation"}
    with transaction(engine) as conn:
        conn.execute(jobs.insert().values(id="old-job", source="fixture", external_id="001",
                                         version=1, data={}))
        conn.execute(applications.insert().values(id="old-application", job_id="old-job",
                                                 status="submitted", data={"receipt": history}))
        conn.execute(snapshots.insert().values(id="old-snapshot", application_id="old-application",
                                              data={"immutable": True}))
        conn.execute(attempts.insert().values(
            id="old-intent", application_id="old-application", snapshot_id="old-snapshot",
            state="submitted", data=history,
        ))
    command.upgrade(config, "head")
    with engine.connect() as conn:
        assert application(conn, "old-application").data["receipt"] == history
        assert snapshot(conn, "old-snapshot") == {"immutable": True}
        assert conn.execute(select(attempts.c.data)).scalar_one() == history


def test_restored_queue_is_disarmed_without_losing_the_snapshot(store):
    engine, pdf = store
    ident = prepare(engine, pdf)
    notify(engine)
    row = state(engine, ident)
    assert freeze_restored_queue(engine, NOW + timedelta(hours=23)) == 1
    restored = state(engine, ident)
    assert restored.status == "held"
    assert restored.data["snapshot_id"] == row.data["snapshot_id"]
    assert claim_one(engine, "demo", NOW + timedelta(hours=24)) is None


@pytest.mark.skipif(
    not (os.getenv("CAREER_AGENT_POSTGRES_TEST_URL") and os.getenv("CAREER_AGENT_POSTGRES_BIN")),
    reason="Requires a disposable PostgreSQL database and matching backup binaries",
)
def test_postgres_backup_restore_preserves_confirmed_receipt(store, tmp_path):
    engine, pdf = store
    ident = prepare(engine, pdf, auto_submit=False)
    row = state(engine, ident)
    decide(engine, ident, row.data["version"], row.data["snapshot_id"], "approve", NOW)
    intent = claim_one(engine, "demo", NOW)
    run_intent(engine, intent, lambda key, package, _: {
        "intent": key, "snapshot_hash": package["hash"], "reference": "preserved-receipt",
    }, lambda: NOW, verify=lambda *_: True)
    with engine.connect() as conn:
        schema = conn.execute(text("SELECT current_schema()")).scalar_one()
    assert schema.startswith("test_")
    base = make_url(os.environ["CAREER_AGENT_POSTGRES_TEST_URL"])
    bin_path = Path(os.environ["CAREER_AGENT_POSTGRES_BIN"])
    target_name = "restore_" + uuid4().hex
    admin = database(base.render_as_string(hide_password=False))
    target = database(base.set(database=target_name).update_query_dict({
        "options": f"-csearch_path={schema}",
    }).render_as_string(hide_password=False))
    dump = tmp_path / "private.backup"
    env = {**os.environ, "PGHOST": base.host, "PGPORT": str(base.port or 5432),
           "PGUSER": base.username, "PGPASSWORD": base.password}
    suffix = ".exe" if os.name == "nt" else ""
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f"CREATE DATABASE {target_name}"))
    try:
        subprocess.run(
            [str(bin_path / f"pg_dump{suffix}"), "-Fc", "-n", schema, "-f", str(dump),
             base.database], env=env, check=True, timeout=30,
        )
        subprocess.run(
            [str(bin_path / f"pg_restore{suffix}"), "--exit-on-error", "--no-owner",
             "-d", target_name, str(dump)], env=env, check=True, timeout=30,
        )
        assert freeze_restored_queue(target, NOW) == 0
        assert state(target, ident).data["receipt"]["reference"] == "preserved-receipt"
        assert claim_one(target, "demo", NOW + timedelta(hours=24)) is None
    finally:
        target.dispose()
        with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f"DROP DATABASE {target_name}"))


def test_manual_handoff_deduplicates_tracking_aliases_but_keeps_distinct_jobs(store):
    engine, _ = store
    with transaction(engine) as conn:
        first = conn.execute(select(jobs.c.data)).scalar_one()
        base = "https://example.invalid/careers"
        conn.execute(jobs.update().values(data={**first, "url": base + "?opening=1",
                                               "requisition_id": "opening-1"}))
        artifact_data = conn.execute(select(artifacts.c.data)).scalar_one()
        for label, url, requisition in (
            ("alias", base + "?utm_source=syndication&opening=1", "opening-1"),
            ("provider-alias", "https://other.example.invalid/job/analysis", "opening-1"),
            ("distinct", base + "?opening=1", "opening-2"),
        ):
            conn.execute(jobs.insert().values(
                id=label, source="other", external_id=label, version=1,
                data={**first, "url": url, "requisition_id": requisition},
            ))
            conn.execute(artifacts.insert().values(
                id=label, job_id=label, job_version=1, profile_revision=0, config_key="fixture",
                status="ready", data=artifact_data,
            ))
    assert stage_manual_once(engine, NOW)
    assert stage_manual_once(engine, NOW)
    assert stage_manual_once(engine, NOW)
    assert stage_manual_once(engine, NOW)
    assert not stage_manual_once(engine, NOW)
    client = TestClient(create_app(Settings("live_dry_run", TOKEN)))
    assert len(client.get("/api/applications", headers=AUTH).json()) == 2


@pytest.mark.parametrize("record_before_claim", [True, False], ids=["claim", "preflight"])
def test_recorded_alias_submission_blocks_another_send(store, record_before_claim):
    engine, pdf = store
    ident = prepare(engine, pdf, auto_submit=False)
    row = state(engine, ident)
    decide(engine, ident, row.data["version"], row.data["snapshot_id"], "approve", NOW)

    def mark_other_application():
        with transaction(engine) as conn:
            frozen = snapshot(conn, row.data["snapshot_id"])
            conn.execute(jobs.insert().values(
                id="alias", source="job_notifier:canada", external_id="alias", version=1,
                data={"title": "Aliased role", "open": True},
            ))
            conn.execute(applications.insert().values(
                id="manual", job_id="alias", status="manual",
                data={"snapshot_id": "manual-snapshot", "outcome": "submitted_manually"},
            ))
            conn.execute(snapshots.insert().values(
                id="manual-snapshot", application_id="manual", data={
                    "job_url": frozen["job_url"], "vacancy_key": frozen["vacancy_key"],
                },
            ))

    if record_before_claim:
        mark_other_application()
        assert claim_one(engine, "demo", NOW) is None
    else:
        intent = claim_one(engine, "demo", NOW)
        assert intent
        mark_other_application()
        sent = []
        run_intent(engine, intent, lambda *_: sent.append(True), lambda: NOW,
                   verify=lambda *_: True)
        assert not sent
    held = state(engine, ident)
    assert held.status == "held" and "already has an application submission" in held.data["reason"]


@pytest.mark.parametrize("employer_url", [
    "https://job-boards.greenhouse.io/sample/jobs/123",
    "https://employer.example/careers?gh_jid=123",
])
def test_notifier_and_employer_application_share_the_hosted_posting_identity(store, employer_url):
    engine, _ = store
    with transaction(engine) as conn:
        first = conn.execute(select(jobs.c.data)).scalar_one()
        notifier_url = "https://boards.greenhouse.io/sample/123?utm_source=notifier"
        conn.execute(jobs.update().values(source="greenhouse:sample", data={
            **first, "url": employer_url, "requisition_id": "REQ-123", "raw": {"id": 123},
        }))
        artifact_data = conn.execute(select(artifacts.c.data)).scalar_one()
        conn.execute(jobs.insert().values(
            id="notifier-alias", source="job_notifier:canada", external_id="row", version=1,
            data={**first, "url": notifier_url, "employer": "Sample Inc."},
        ))
        conn.execute(artifacts.insert().values(
            id="notifier-alias", job_id="notifier-alias", job_version=1, profile_revision=0,
            config_key="fixture", status="ready", data=artifact_data,
        ))
    assert stage_manual_once(engine, NOW)
    assert stage_manual_once(engine, NOW)
    assert not stage_manual_once(engine, NOW)
    with engine.connect() as conn:
        assert len(conn.execute(select(applications.c.id)).all()) == 1


def test_public_form_preview_stages_required_fields_without_sending_profile_data(store):
    engine, pdf = store
    client = TestClient(create_app(Settings("live_dry_run", TOKEN)))
    profile = client.put("/api/profile", headers=AUTH, params={"revision": 0}, json=FORM)
    assert profile.status_code == 200
    with transaction(engine) as conn:
        posting = conn.execute(select(jobs.c.data)).scalar_one()
        conn.execute(jobs.update().values(source="job_notifier:canada", data={
            **posting, "url": "https://job-boards.greenhouse.io/sample/jobs/42",
        }))
        evidence_id = str(uuid4())
        save_fact(conn, Fact(kind="skill", title="SQL", text="Verified SQL experience",
                            provenance="Synthetic fixture"),
                  evidence_id, 1, "verified", insert=True)
        save_fact(conn, Fact(kind="answer", title="Describe your experience with SQL",
                            text="Validated inventory with SQL.", provenance="Synthetic fixture",
                            evidence_ids=[evidence_id], reuse_scope="global"),
                  str(uuid4()), 1, "verified", insert=True)
        conn.execute(artifacts.update().values(profile_revision=profile_row(conn).revision))

    def question(label, name, kind="input_text"):
        return {"label": label, "required": True, "fields": [{"name": name, "type": kind}]}

    def employer(request):
        assert request.method == "GET" and not request.content
        assert "authorization" not in request.headers
        assert request.url == (
            "https://boards-api.greenhouse.io/v1/boards/sample/jobs/42?questions=true"
        )
        return httpx.Response(200, json={
            "id": 42, "questions": [
                question("First name", "first_name"), question("Email", "email"),
                question("Resume", "resume", "input_file"),
                question("Describe your experience with SQL", "question_1", "textarea"),
                question("Do you require visa sponsorship?", "question_2"),
                question("Cover letter", "cover_letter", "input_file"),
            ],
            "data_compliance": [{"requires_processing_consent": True}],
        })

    with httpx.Client(transport=httpx.MockTransport(employer)) as http:
        assert review_once(
            engine, "live_dry_run", inbox_delivery, now=lambda: NOW, public_client=http,
        )
    [application_row] = client.get("/api/applications", headers=AUTH).json()
    assert application_row["status"] == "manual" and application_row["deadline"] is None
    detail = client.get(f"/api/applications/{application_row['id']}", headers=AUTH).json()
    frozen = detail["snapshot"]
    assert frozen["pdf_sha256"] == sha256(pdf).hexdigest()
    assert frozen["form"]["fields"] == {
        "first_name": "Synthetic", "email": FORM["email"],
        "resume": "Attach the prepared résumé PDF",
        "question_1": "Validated inventory with SQL.",
    }
    assert frozen["form"]["unresolved"] == ["question_2", "cover_letter", "employer_consent"]
    assert frozen["form"]["upload_fingerprint"] == ""
    assert claim_one(engine, "live_dry_run", NOW + timedelta(hours=24)) is None


@pytest.mark.skipif(not os.getenv("CAREER_AGENT_BROWSER_TEST_CHANNEL"), reason="Needs Chromium")
@pytest.mark.parametrize("isolated", [False, True], ids=["direct", "broker"])
def test_worker_prepares_discovered_fixture_and_receives_one_timed_receipt(
    database_target, monkeypatch, isolated,
):
    playwright = pytest.importorskip("playwright.sync_api")
    monkeypatch.setenv("DATABASE_URL", database_target)
    command.upgrade(Config("alembic.ini"), "head")
    engine = database(database_target)
    output = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    writer.write(output)
    pdf = output.getvalue()
    submitted = []
    expected_fields = {**FORM, "tools": SCREENING_ANSWER}
    tool_limit = 100
    tool_label = SCREENING_QUESTION
    requires_login = False

    class FixtureCompiler:
        variant = "test"

        def compile_resume(self, profile, claims):
            assert profile.name == FORM["name"]
            assert [item["text"] for item in claims] == ["Built SQL reports for sample inventory."]
            return render_resume(profile, claims)[0], pdf

    class Portal(BaseHTTPRequestHandler):
        def do_GET(self):
            field = (
                '<label>Name <input name="name" required></label>'
                '<label>Email <input name="email" type="email" required></label>'
                if self.path == "/contact"
                else ('<label>Résumé <input name="resume" type="file" required></label>'
                      f'<label>{tool_label} '
                      f'<textarea name="tools" maxlength="{tool_limit}" required></textarea>'
                      '</label>')
            )
            if requires_login and self.path == "/documents":
                field = '<label>Passcode <input name="code" autocomplete="one-time-code"></label>'
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(f"<form data-controlled-ats>{field}</form>".encode())

        def do_POST(self):
            assert self.path == "/submit"
            body = self.rfile.read(int(self.headers["Content-Length"]))
            header = f"Content-Type: {self.headers['Content-Type']}\r\n\r\n".encode()
            message = BytesParser(policy=policy.default).parsebytes(header + body)
            parts = {part.get_param("name", header="Content-Disposition"): part.get_payload(
                decode=True,
            ) for part in message.iter_parts()}
            assert parts["resume"] == pdf and json.loads(parts["fields"]) == expected_fields
            submitted.append(parts["intent"].decode())
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({
                "intent": submitted[-1], "snapshot_hash": parts["snapshot_hash"].decode(),
                "reference": "ATS-confirmed-1",
            }).encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Portal) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            adapter = ControlledATS(f"http://127.0.0.1:{server.server_port}")
            assert seed_controlled_demo(engine, adapter, NOW)
            assert not seed_controlled_demo(engine, adapter, NOW)
            public_url = "https://job-boards.greenhouse.io/sample/jobs/42"
            if isolated:
                source = Source(adapter="job_notifier", board="canada", employer="JobNotifier",
                                page_polling_permitted=True)
            else:
                source = Source(adapter="greenhouse", board="sample", employer="Example Labs")
            with transaction(engine) as conn:
                save_source(conn, source, NOW)

            detail = {
                "id": 42, "title": "Inventory Analyst", "absolute_url": public_url,
                "content": "SQL required", "location": {"name": "Ottawa, Canada"},
            }

            def public_board(request):
                assert request.method == "GET"
                if request.url.host == "my-job-notifier.vercel.app":
                    return httpx.Response(200, json={"jobs": [{
                        "id": "synthetic-42", "company": "Example Labs", "country": "canada",
                        "title": "Inventory Analyst", "location": "Ottawa, Canada",
                        "url": public_url,
                    }]})
                assert request.url.host == "boards-api.greenhouse.io"
                return httpx.Response(200, json=detail if isolated else {"jobs": [detail]})

            with httpx.Client(transport=httpx.MockTransport(public_board)) as http:
                assert poll_once(engine, http)
            with transaction(engine) as conn:
                from_source = conn.execute(select(jobs.c.data).where(
                    jobs.c.source == source.identity,
                )).scalar_one()
                assert from_source["description"] == "SQL required"
                # Only the fixture points to a writable portal. Preserve the source observation.
                record_postings(conn, "fixture", {FIXTURE_ID: {
                    **from_source, "origin_page": public_url, "url": adapter.origin + "/contact",
                    "employer_url": None, "fixture_profile_revision": profile_row(conn).revision,
                }}, NOW)
            update_policy(engine, 0, auto_submit=True, paused=False, mode="demo")
            assert analyze_once(engine, ControlledMatchProvider(), 100, fixture_only=True)
            assert analyze_once(engine, ControlledMatchProvider(), 100, fixture_only=True)
            assert generate_once(engine, FixtureCompiler(), 80, fixture_only=True)
            engine.dispose()
            start = datetime.now(UTC)
            with ExitStack() as stack:
                channel = os.environ["CAREER_AGENT_BROWSER_TEST_CHANNEL"]
                browser = None
                if isolated:
                    client = stack.enter_context(TestClient(create_broker(adapter, channel)))
                    adapter = IsolatedATS(adapter.origin, client)
                else:
                    session = stack.enter_context(playwright.sync_playwright())
                    browser = session.chromium.launch(channel=channel)
                    stack.callback(browser.close)
                def review_at(instant):
                    return review_once(engine, "demo", inbox_delivery, adapter, browser,
                                       now=lambda: instant)

                assert review_at(start)
                with engine.connect() as conn:
                    ident = conn.execute(select(applications.c.id)).scalar_one()
                    row = application(conn, ident)
                    assert row.status == "ready_for_review"
                    assert row.data["deadline"] is None
                    frozen = snapshot(conn, row.data["snapshot_id"])
                    assert frozen["form"]["fields"] == expected_fields
                    [answer] = frozen["materials"]["answers"]
                    assert answer["status"] == "approved_reuse"
                    assert answer["field"] == "tools" and answer["evidence_revisions"]
                assert review_at(start)
                initial = state(engine, ident)
                assert review_at(start + timedelta(hours=22))
                tool_limit = 80
                expired_at = start + timedelta(hours=24)
                assert review_at(expired_at)
                held = state(engine, ident)
                assert held.status == "held" and submitted == []
                assert held.data["snapshot_id"] == initial.data["snapshot_id"]
                requires_login = True
                requeue_controlled(engine, ident, held.data["version"],
                                   held.data["snapshot_id"], expired_at)
                assert review_at(expired_at)
                challenged = state(engine, ident)
                assert challenged.status == "held"
                assert "requires authentication" in challenged.data["reason"]
                assert challenged.data["deadline"] is None
                requires_login = False
                tool_label = "Tools used"
                mapped_at = expired_at + timedelta(minutes=5)
                requeue_controlled(engine, ident, challenged.data["version"],
                                   challenged.data["snapshot_id"], mapped_at)
                assert review_at(mapped_at)
                api_clock = mapped_at
                monkeypatch.setattr("career_agent.review_api.now_utc", lambda: api_clock)
                owner = TestClient(
                    create_app(Settings("demo", TOKEN)), headers=AUTH,
                )
                path = f"/api/applications/{ident}"
                package = owner.get(path).json()
                assert package["status"] == "held"
                assert package["mappable_fields"] == [{"name": "tools", "label": "Tools used"}]
                assert package["form_changes"]["changed"] == ["tools"]
                answer, = [row for row in owner.get("/api/experience").json()
                           if row["kind"] == "answer"]

                def map_current(current, revision, field="tools"):
                    return owner.post(path + "/prepare", json={
                        "version": current["version"], "snapshot_id": current["snapshot_id"],
                        "mapping": {"field": field, "answer_id": answer["id"],
                                    "answer_revision": revision},
                    })

                assert map_current(package, answer["revision"] + 1).status_code == 409
                assert map_current(package, answer["revision"], "email").status_code == 409
                assert map_current(package, answer["revision"]).status_code == 200
                tool_limit = 70
                assert review_at(mapped_at)
                changed = owner.get(path).json()
                assert changed["status"] == "held" and changed["deadline"] is None
                assert changed["snapshot"]["materials"]["answers"][0]["status"] == "held"
                revised_at = mapped_at + timedelta(minutes=1)
                api_clock = revised_at
                assert map_current(changed, answer["revision"]).status_code == 200
                assert state(engine, ident).data["deadline"] is None
                assert review_at(revised_at)
                assert review_at(revised_at)
                assert state(engine, ident).data["snapshot_id"] != initial.data["snapshot_id"]
                assert datetime.fromisoformat(state(engine, ident).data["deadline"]) == (
                    revised_at + timedelta(hours=24)
                )
                package = owner.get(path).json()
                mapped, = package["snapshot"]["materials"]["answers"]
                assert mapped["source"] == "owner_field_mapping"
                assert mapped["value"] == SCREENING_ANSWER
                assert review_at(revised_at + timedelta(hours=22))
                engine.dispose()
                assert not review_at(revised_at + timedelta(hours=24, seconds=-1))
                assert submitted == []
                assert review_at(revised_at + timedelta(hours=24))
                assert review_at(revised_at + timedelta(hours=24))
                assert not review_at(revised_at + timedelta(hours=24))
                receipt = state(engine, ident).data["receipt"]
                assert submitted == [receipt["intent"]]
                assert receipt["reference"] == "ATS-confirmed-1"
                with engine.connect() as conn:
                    preparation = conn.execute(select(outbox.c.status).where(
                        outbox.c.data["type"].as_string() == "controlled_preparation",
                    )).scalar_one()
                    assert preparation == "prepared"
        finally:
            server.shutdown()
            thread.join()
