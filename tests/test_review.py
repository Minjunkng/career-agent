import json
import os
import subprocess
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from threading import Thread
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import select, text
from sqlalchemy.engine import make_url

from career_agent.browser import ControlledATS, PreparedForm
from career_agent.demo import FakeProvider
from career_agent.documents import artifacts
from career_agent.main import create_app
from career_agent.review import (
    ReviewConflict,
    application,
    attempts,
    claim_one,
    decide,
    deliver_one,
    freeze_restored_queue,
    inbox_delivery,
    reconcile_one,
    recover_one,
    run_intent,
    snapshot,
    stage,
    stage_manual_once,
    update_policy,
)
from career_agent.settings import Settings
from career_agent.storage import database, jobs, transaction
from career_agent.worker_health import write_heartbeat

NOW = datetime(2026, 11, 28, 16, tzinfo=UTC)
FORM = {"name": "Synthetic Owner", "email": "owner@example.invalid"}
TOKEN = "synthetic-review-owner-token-over-32-chars"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def database_target(tmp_path):
    configured = os.getenv("CAREER_AGENT_POSTGRES_TEST_URL")
    if not configured:
        yield f"sqlite:///{(tmp_path / 'review.db').as_posix()}"
        return
    base = make_url(configured)
    if base.get_backend_name() != "postgresql" or base.database != "career_agent_test":
        raise ValueError("Integration tests require a dedicated career_agent_test database")
    schema = "test_" + uuid4().hex
    url = base.update_query_dict({"options": f"-csearch_path={schema}"})
    scoped = url.render_as_string(hide_password=False)
    database_base = database(configured)
    with database_base.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        yield scoped
    finally:
        database(scoped).dispose()
        with database_base.begin() as conn:
            conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))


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


def test_manual_handoff_activity_and_outcome_api(store):
    engine, _ = store
    assert stage_manual_once(engine, NOW)
    assert not stage_manual_once(engine, NOW)
    assert deliver_one(engine, inbox_delivery, lambda: NOW)
    write_heartbeat(engine, "review", {"review": True}, datetime.now(UTC))
    client = TestClient(create_app(FakeProvider(), Settings("live_dry_run", TOKEN)))
    assert client.get("/api/applications").status_code == 401
    health = client.get("/api/operations", headers=AUTH).json()
    assert health["workers"][0]["role"] == "review" and health["workers"][0]["recent"]
    row, = client.get("/api/applications", headers=AUTH).json()
    assert row["status"] == "manual" and row["deadline"] is None
    path = f"/api/applications/{row['id']}"
    assert client.get(path, headers=AUTH).json()["snapshot"]["artifact_id"] == "artifact"
    revised = client.post(path + "/materials", headers=AUTH, json={
        "version": row["version"], "artifact_id": "artifact", "cover_letter": True,
        "questions": [{"question": "Unknown question"}],
    })
    assert revised.status_code == 200
    new = client.get(path, headers=AUTH).json()
    assert new["snapshot_id"] != row["snapshot_id"]
    assert new["snapshot"]["materials"]["answers"][0]["status"] == "held"
    with engine.connect() as conn:
        assert snapshot(conn, row["snapshot_id"])["materials"] == {}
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
        conn.execute(jobs.update().values(data={**first, "url": base + "?opening=1"}))
        artifact_data = conn.execute(select(artifacts.c.data)).scalar_one()
        for label, query in (
            ("alias", "?utm_source=syndication&opening=1"), ("distinct", "?opening=2"),
        ):
            conn.execute(jobs.insert().values(
                id=label, source="other", external_id=label, version=1,
                data={**first, "url": base + query},
            ))
            conn.execute(artifacts.insert().values(
                id=label, job_id=label, job_version=1, profile_revision=0, config_key="fixture",
                status="ready", data=artifact_data,
            ))
    assert stage_manual_once(engine, NOW)
    assert stage_manual_once(engine, NOW)
    assert stage_manual_once(engine, NOW)
    assert not stage_manual_once(engine, NOW)
    client = TestClient(create_app(FakeProvider(), Settings("live_dry_run", TOKEN)))
    assert len(client.get("/api/applications", headers=AUTH).json()) == 2


@pytest.mark.skipif(not os.getenv("CAREER_AGENT_BROWSER_TEST_CHANNEL"), reason="Needs Chromium")
def test_timed_review_replays_form_and_receives_actual_local_http_receipt(store):
    playwright = pytest.importorskip("playwright.sync_api")
    engine, pdf = store
    submitted = []

    class Portal(BaseHTTPRequestHandler):
        def do_GET(self):
            field = (
                '<label>Name <input name="name" required></label>'
                '<label>Email <input name="email" type="email" required></label>'
                if self.path == "/contact"
                else '<label>Résumé <input name="resume" type="file" required></label>'
            )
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
            assert parts["resume"] == pdf and json.loads(parts["fields"]) == FORM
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
            origin = f"http://127.0.0.1:{server.server_port}"
            with transaction(engine) as conn:
                job = conn.execute(select(jobs.c.data)).scalar_one()
                conn.execute(jobs.update().values(data={**job, "url": origin + "/contact"}))
            update_policy(engine, 0, auto_submit=True, paused=False, mode="demo")
            with playwright.sync_playwright() as session:
                browser = session.chromium.launch(
                    channel=os.environ["CAREER_AGENT_BROWSER_TEST_CHANNEL"],
                )
                adapter = ControlledATS(origin)
                prepared = adapter.prepare(browser, FORM, pdf, sha256(pdf).hexdigest())
                with transaction(engine) as conn:
                    ident = stage(conn, "artifact", NOW, mode="demo", prepared=prepared)
                assert submitted == []
                notify(engine)
                deadline = NOW + timedelta(hours=24)
                intent = claim_one(engine, "demo", deadline)
                run_intent(engine, intent, adapter.submit, lambda: deadline,
                           verify=lambda frozen, data: adapter.verify(browser, frozen, data))
                assert submitted == [intent]
                assert state(engine, ident).data["receipt"]["reference"] == "ATS-confirmed-1"
                browser.close()
        finally:
            server.shutdown()
            thread.join()
