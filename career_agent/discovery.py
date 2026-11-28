import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
from random import randint
from typing import Annotated, Literal
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import JSON, Boolean, Column, String, Table, or_, select

from career_agent.storage import (
    database,
    database_url,
    job_versions,
    jobs,
    metadata,
    outbox,
    transaction,
)

sources = Table(
    "job_sources", metadata,
    Column("id", String(120), primary_key=True),
    Column("next_poll", String(40), nullable=False),
    Column("lease", String(36)),
    Column("lease_until", String(40)),
    Column("enabled", Boolean, nullable=False),
    Column("data", JSON, nullable=False),
)


class Source(BaseModel):
    adapter: Literal["greenhouse", "lever", "lever_eu", "ashby"]
    board: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")]
    employer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    interval: int = Field(default=60, ge=15, le=1440)
    enabled: bool = True

    @model_validator(mode="before")
    @classmethod
    def read_board_url(cls, values):
        if not isinstance(values, dict) or not isinstance(values.get("board"), str):
            return values
        value = values["board"].strip()
        if "://" not in value:
            return {**values, "board": value}
        url = urlsplit(value)
        hosts = {
            "boards.greenhouse.io": "greenhouse", "job-boards.greenhouse.io": "greenhouse",
            "jobs.lever.co": "lever", "jobs.eu.lever.co": "lever_eu", "jobs.ashbyhq.com": "ashby",
        }
        if url.scheme != "https" or url.netloc.lower() not in hosts:
            raise ValueError("Enter a supported public job board URL")
        board = url.path.strip("/")
        return {**values, "board": board, "adapter": hosts[url.netloc.lower()]}

    @property
    def identity(self):
        return self.adapter + ":" + self.board.lower()


class Description(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def plain_text(value):
    parser = Description()
    parser.feed(unescape(value))
    return " ".join(" ".join(parser.parts).split())


def safe_link(value):
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("The feed contains an invalid posting URL")
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))


def read_json(client, url, params):
    with client.stream("GET", url, params=params) as response:
        response.raise_for_status()
        content = bytearray()
        for chunk in response.iter_bytes():
            content.extend(chunk)
            if len(content) > 16 * 1024 * 1024:
                raise ValueError("Feed exceeded size limit")
    return json.loads(content)


def normalize(raw, source):
    greenhouse = source.adapter == "greenhouse"
    if source.adapter == "ashby":
        url = safe_link(raw["jobUrl"])
        title = raw["title"]
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Feed contains an invalid job")
        stable_url = url.split("?", 1)[0].rstrip("/")
        return sha256(stable_url.encode()).hexdigest(), {
            "title": title, "employer": source.employer, "location": raw.get("location"),
            "description": raw.get("descriptionPlain") or plain_text(
                raw.get("descriptionHtml") or "",
            ),
            "url": url, "work_mode": (raw.get("workplaceType") or "").lower() or None,
            "employment_type": raw.get("employmentType"), "salary": raw.get("compensation"),
            "published_at": raw.get("publishedAt"), "raw": raw,
        }
    categories = raw.get("categories") or {}
    if greenhouse:
        description = plain_text(raw.get("content") or "")
        location = (raw.get("location") or {}).get("name")
    else:
        listing_parts = [
            (item.get("text") or "") + " " + plain_text(item.get("content") or "")
            for item in raw.get("lists", [])
        ]
        description = " ".join([
            raw.get("descriptionPlain") or plain_text(raw.get("description") or ""),
            *listing_parts, raw.get("additionalPlain") or "",
        ]).strip()
        location = categories.get("location")
    title = raw["title" if greenhouse else "text"]
    identity = str(raw["id"])
    if not isinstance(title, str) or not title.strip() or len(identity) > 180:
        raise ValueError("Feed contains an invalid job")
    return identity, {
        "title": title, "employer": source.employer, "location": location,
        "description": description,
        "url": safe_link(raw["absolute_url" if greenhouse else "hostedUrl"]),
        "work_mode": (raw.get("workplaceType") or "").lower() or None,
        "employment_type": categories.get("commitment"),
        "salary": raw.get("salaryRange"), "published_at": raw.get("first_published"),
        "updated_at_source": raw.get("updated_at"),
        "raw": raw,
    }


def discover(source: Source, client: httpx.Client):
    if source.adapter == "greenhouse":
        url = f"https://boards-api.greenhouse.io/v1/boards/{source.board}/jobs"
        payload = read_json(client, url, {"content": "true"})
        rows = payload["jobs"]
        total = payload.get("meta", {}).get("total", len(rows))
        if total != len(rows):
            raise ValueError("Greenhouse returned an incomplete feed")
    elif source.adapter == "ashby":
        url = f"https://api.ashbyhq.com/posting-api/job-board/{source.board}"
        rows = read_json(client, url, {"includeCompensation": "true"})["jobs"]
        if not isinstance(rows, list):
            raise ValueError("Ashby did not return a job list")
        rows = [item for item in rows if item.get("isListed") is not False]
    else:
        host = "api.eu.lever.co" if source.adapter == "lever_eu" else "api.lever.co"
        url = f"https://{host}/v0/postings/{source.board}"
        rows = []
        for page in range(50):
            batch = read_json(client, url, {"mode": "json", "skip": page * 100, "limit": 100})
            if not isinstance(batch, list):
                raise ValueError("Lever returned an invalid feed")
            rows.extend(batch)
            if len(batch) < 100:
                break
        else:
            raise ValueError("Lever exceeded page limit")
    if not isinstance(rows, list):
        raise ValueError("Feed did not contain a job list")
    result = dict(normalize(item, source) for item in rows)
    if len(result) != len(rows):
        raise ValueError("Feed returned duplicate IDs; completeness is unknown")
    return result


def stamp(now):
    return now.isoformat(timespec="microseconds")


@dataclass(frozen=True)
class Claim:
    source: Source
    lease: str


def claim_due(engine, now):
    with transaction(engine) as conn:
        row = conn.execute(select(sources).where(
            sources.c.enabled.is_(True), sources.c.next_poll <= stamp(now),
            or_(sources.c.lease_until.is_(None), sources.c.lease_until <= stamp(now)),
        ).order_by(sources.c.next_poll, sources.c.id).limit(1)).mappings().first()
        if not row:
            return None
        token = str(uuid4())
        conn.execute(sources.update().where(sources.c.id == row.id).values(
            lease=token, lease_until=stamp(now + timedelta(minutes=10)),
        ))
        return Claim(Source.model_validate(row.data["config"]), token)


def update_jobs(conn, source, postings, now):
    rows = conn.execute(select(jobs).where(jobs.c.source == source.identity)).mappings()
    existing = {row.external_id: row for row in rows}
    for external_id in postings.keys() | existing.keys():
        row = existing.get(external_id)
        posting = postings.get(external_id)
        if posting is None and not row.data["open"]:
            continue
        previous = row.data if row else {}
        material = {key: value for key, value in (posting or {}).items() if key not in (
            "raw", "updated_at_source",
        )}
        digest = sha256(json.dumps(material, sort_keys=True).encode()).hexdigest()
        changed = not row or previous["open"] != (posting is not None) or (
            posting is not None and previous["hash"] != digest
        )
        data = {
            **previous, **(posting or {}), "hash": digest if posting else previous["hash"],
            "first_seen": previous.get("first_seen", stamp(now)),
            "last_seen": stamp(now) if posting else previous["last_seen"],
            "open": posting is not None,
        }
        job_id = row.id if row else str(uuid4())
        version = row.version + int(changed) if row else 1
        if row:
            conn.execute(jobs.update().where(jobs.c.id == job_id).values(
                version=version, data=data,
            ))
        else:
            conn.execute(jobs.insert().values(
                id=job_id, source=source.identity, external_id=external_id,
                version=version, data=data,
            ))
        if changed:
            conn.execute(job_versions.insert().values(job_id=job_id, version=version, data=data))
            event = "job.discovered" if row is None else "job.updated"
            conn.execute(outbox.insert().values(
                id=f"{job_id}:{version}", status="pending",
                data={"type": event, "job_id": job_id, "version": version},
            ))


def complete_poll(engine, claim, now, postings=None, error=None, retry_after=0):
    with transaction(engine) as conn:
        row = conn.execute(select(sources).where(
            sources.c.id == claim.source.identity, sources.c.lease == claim.lease,
        )).mappings().first()
        if not row:
            return False
        health = row.data.get("health", {}).copy()
        failures = health.get("consecutive_failures", 0) + 1 if error else 0
        health.update(last_attempt=stamp(now), error=error, consecutive_failures=failures)
        minutes = claim.source.interval
        if error:
            minutes = min(minutes * (2 ** min(failures, 5)), 1440)
        else:
            update_jobs(conn, claim.source, postings, now)
            health.update(last_success=stamp(now), count=len(postings))
        delay = max(minutes * 60 + randint(0, 30), retry_after)
        conn.execute(sources.update().where(sources.c.id == row.id).values(
            data={**row.data, "health": health}, lease=None, lease_until=None,
            next_poll=stamp(now + timedelta(seconds=delay)),
        ))
        return True


def poll_once(engine, client):
    claim = claim_due(engine, datetime.now(UTC))
    if not claim:
        return False
    try:
        postings = discover(claim.source, client)
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        retry = error.response.headers.get("retry-after", "")
        seconds = min(int(retry), 86400) if re.fullmatch(r"[0-9]{1,8}", retry) else 0
        complete_poll(engine, claim, datetime.now(UTC), error=f"HTTP {status}", retry_after=seconds)
    except (httpx.RequestError, ValueError, KeyError, TypeError, AttributeError):
        complete_poll(engine, claim, datetime.now(UTC), error="Feed request or validation failed")
    else:
        complete_poll(engine, claim, datetime.now(UTC), postings)
    return True


def discovery_router(owner, mode):
    router = APIRouter(prefix="/api", dependencies=[Depends(owner)])

    @router.get("/sources")
    def list_sources():
        with database(database_url()).connect() as conn:
            return [
                {"id": row.id, "next_poll": row.next_poll, **row.data}
                for row in conn.execute(select(sources).order_by(sources.c.id)).mappings()
            ]

    @router.put("/sources")
    def put_source(source: Source):
        if mode == "demo":
            raise HTTPException(409, "Enable live dry run to register a public board")
        with transaction(database(database_url())) as conn:
            row = conn.execute(select(sources).where(
                sources.c.id == source.identity,
            )).mappings().first()
            health = row.data.get("health", {}) if row else {}
            data = {"config": source.model_dump(), "health": health}
            values = {
                "data": data, "next_poll": stamp(datetime.now(UTC)), "enabled": source.enabled,
                "lease": None, "lease_until": None,
            }
            if row:
                conn.execute(sources.update().where(
                    sources.c.id == source.identity,
                ).values(**values))
            else:
                conn.execute(sources.insert().values(id=source.identity, **values))
            return {"id": source.identity, **data}

    @router.get("/jobs")
    def list_jobs(offset: Annotated[int, Field(ge=0)] = 0):
        with database(database_url()).connect() as conn:
            return [
                {"id": row.id, "source": row.source, "version": row.version,
                 **{key: val for key, val in row.data.items() if key not in {"raw", "description"}}}
                for row in conn.execute(select(jobs).order_by(jobs.c.id).offset(offset).limit(100))
                .mappings()
            ]

    return router
