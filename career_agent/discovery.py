import json
import re
from csv import DictReader
from csv import Error as CSVError
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
from io import StringIO
from random import randint
from time import monotonic
from typing import Annotated, Literal
from urllib.parse import urljoin, urlsplit, urlunsplit
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints, ValidationError, model_validator
from sqlalchemy import JSON, Boolean, Column, String, Table, func, or_, select

from career_agent.career_pages import extract_page, fetch_career_page, posting_url, public_url
from career_agent.knowledge import Profile, profile_row
from career_agent.storage import (
    database,
    database_url,
    job_versions,
    jobs,
    metadata,
    outbox,
    transaction,
)
from career_agent.vacancies import application_readiness, requisition_key, vacancy_key

PAGE_BOARD_LIMIT = 30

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
    adapter: Literal["greenhouse", "lever", "lever_eu", "ashby", "career_page", "smartrecruiters"]
    board: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")]
    employer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    interval: int = Field(default=60, ge=15, le=1440)
    enabled: bool = True
    page_url: str | None = None
    page_polling_permitted: bool = False
    auto_enroll_public_boards: bool = False

    @model_validator(mode="before")
    @classmethod
    def read_board_url(cls, values):
        if not isinstance(values, dict) or not isinstance(values.get("board"), str):
            return values
        if values.get("adapter") == "career_page":
            if not values.get("page_polling_permitted"):
                raise ValueError("Confirm that the employer permits recurring reads")
            page = public_url(values.get("page_url") or values["board"])
            return {**values, "board": sha256(page.encode()).hexdigest(), "page_url": page}
        value = values["board"].strip()
        if "://" not in value:
            return {**values, "board": value}
        url = urlsplit(value)
        hosts = {
            "boards.greenhouse.io": "greenhouse", "job-boards.greenhouse.io": "greenhouse",
            "jobs.lever.co": "lever", "jobs.eu.lever.co": "lever_eu", "jobs.ashbyhq.com": "ashby",
            "careers.smartrecruiters.com": "smartrecruiters",
            "jobs.smartrecruiters.com": "smartrecruiters",
        }
        if url.scheme != "https" or url.netloc.lower() not in hosts:
            raise ValueError("Enter a supported public job board URL")
        board = url.path.strip("/")
        return {**values, "board": board, "adapter": hosts[url.netloc.lower()]}

    @property
    def identity(self):
        return self.adapter + ":" + self.board.lower()


class Enrollment(BaseModel):
    employer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    board_urls: list[Annotated[str, StringConstraints(pattern=r"^https://", max_length=300)]] = (
        Field(min_length=1, max_length=30)
    )

    @model_validator(mode="after")
    def validate_boards(self):
        self.boards()
        return self

    def boards(self):
        return [Source.model_validate({"board": url, "employer": self.employer})
                for url in self.board_urls]


class PageSnapshot(BaseModel):
    employer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    page_url: str = Field(max_length=2000)
    html: str = Field(min_length=1, max_length=512_000)


class EmployerCSV(BaseModel):
    content: str = Field(min_length=1, max_length=60_000)


def save_source(conn, source, now, *, enroll=False, discovered_from=None):
    row = conn.execute(select(sources).where(sources.c.id == source.identity)).mappings().first()
    if row and enroll:
        return {"id": row.id, **row.data}
    data = {**(row.data if row else {}), "config": source.model_dump()}
    data.setdefault("health", {})
    if discovered_from:
        data["discovered_from"] = discovered_from
    values = {
        "data": data, "next_poll": stamp(now), "enabled": source.enabled,
        "lease": None, "lease_until": None,
    }
    if row:
        conn.execute(sources.update().where(sources.c.id == row.id).values(**values))
    else:
        conn.execute(sources.insert().values(id=source.identity, **values))
    return {"id": source.identity, **data}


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


def normalize_page(page, employer, html):
    nodes, links = extract_page(html)
    postings = {}
    for node in nodes:
        title, description = node.get("title"), node.get("description")
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 300:
            raise ValueError("Each posting must have a title")
        if not isinstance(description, str) or not description.strip():
            raise ValueError("Each posting must have a description")
        url = posting_url(page, node.get("url"))
        key = vacancy_key({"url": url}, "")
        if key in postings:
            raise ValueError("Each posting must have its own URL")
        identifier = node.get("identifier")
        published = node.get("datePosted")
        postings[key] = {
            "title": title.strip(), "description": plain_text(description)[:20000],
            "employer": employer, "url": url, "origin_page": page,
            "work_mode": "remote" if node.get("jobLocationType") == "TELECOMMUTE" else None,
            "published_at": published if isinstance(published, str) else None,
            "requisition_id": identifier.get("value") if isinstance(identifier, dict)
            else identifier,
        }
    suggested = {}
    for link in links:
        try:
            source = Source.model_validate({
                "board": urljoin(page, link), "employer": employer,
            })
        except (ValueError, ValidationError):
            continue
        suggested[source.identity] = source.model_dump()
    return postings, dict(list(suggested.items())[:PAGE_BOARD_LIMIT])


def discover_page(source):
    postings, boards = normalize_page(
        source.page_url, source.employer, fetch_career_page(source.page_url),
    )
    if not postings and not boards:
        raise ValueError("The career page has no structured postings or supported boards")
    return postings, boards


def discover_smartrecruiters(source, client):
    url = f"https://api.smartrecruiters.com/v1/companies/{source.board}/postings"
    deadline = monotonic() + 60
    result = {}
    offset = 0
    expected = None
    while expected is None or offset < expected:
        if monotonic() >= deadline:
            raise ValueError("SmartRecruiters scan exceeded time limit")
        payload = read_json(client, url, {"limit": 25, "offset": offset, "destination": "PUBLIC"})
        total, batch = payload["totalFound"], payload["content"]
        if (type(total) is not int or not 0 <= total <= 100 or not isinstance(batch, list)
                or payload.get("offset", offset) != offset
                or expected is not None and total != expected or offset + len(batch) > total
                or not batch and offset < total):
            raise ValueError("SmartRecruiters feed is incomplete or exceeds the scan limit")
        expected = total
        offset += len(batch)
        for listing in batch:
            ident = str(listing["id"])
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", ident) or ident in result:
                raise ValueError("SmartRecruiters returned an invalid or duplicate posting ID")
            if monotonic() >= deadline:
                raise ValueError("SmartRecruiters scan exceeded time limit")
            detail = read_json(client, f"{url}/{ident}", {})
            title = detail["name"]
            if (str(detail["id"]) != ident or detail.get("active") is False
                    or not isinstance(title, str) or not title.strip()):
                raise ValueError("SmartRecruiters posting changed during the scan")
            sections = (detail.get("jobAd") or {}).get("sections", {})
            description = " ".join(
                plain_text((sections.get(key) or {}).get("text") or "")
                for key in ("jobDescription", "qualifications", "additionalInformation")
            ).strip()
            location = detail.get("location") or listing.get("location") or {}
            result[ident] = {
                "title": title, "employer": source.employer,
                "location": ", ".join(filter(None, (location.get("city"), location.get("region"),
                                                   location.get("country")))) or None,
                "description": description, "url": safe_link(detail["postingUrl"]),
                "work_mode": "remote" if location.get("remote") is True else None,
                "published_at": detail.get("releasedDate") or listing.get("releasedDate"),
                "employment_type": (detail.get("typeOfEmployment") or {}).get("label"),
                "requisition_id": detail.get("jobId"),
            }
    return result


def discover(source: Source, client: httpx.Client):
    if source.adapter == "smartrecruiters":
        return discover_smartrecruiters(source, client)
    if source.adapter == "career_page":
        return discover_page(source)[0]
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


def update_jobs(conn, source, postings, now, *, initial=False):
    record_postings(conn, source.identity, postings, now, initial=initial,
                    complete=source.adapter != "career_page")


def record_postings(conn, source_id, postings, now, *, initial=False, complete=True):
    rows = conn.execute(select(jobs).where(jobs.c.source == source_id)).mappings()
    existing = {row.external_id: row for row in rows}
    observed = postings.keys() | existing.keys() if complete else postings.keys()
    for external_id in observed:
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
            "initial_backfill": previous.get("initial_backfill", True) if row else initial,
        }
        job_id = row.id if row else str(uuid4())
        data["vacancy_key"] = requisition_key(data) or vacancy_key(data, job_id)
        version = row.version + int(changed) if row else 1
        if row:
            conn.execute(jobs.update().where(jobs.c.id == job_id).values(
                version=version, data=data,
            ))
        else:
            conn.execute(jobs.insert().values(
                id=job_id, source=source_id, external_id=external_id,
                version=version, data=data,
            ))
        if changed:
            conn.execute(job_versions.insert().values(job_id=job_id, version=version, data=data))
            event = "job.discovered" if row is None else "job.updated"
            conn.execute(outbox.insert().values(
                id=f"{job_id}:{version}", status="pending",
                data={"type": event, "job_id": job_id, "version": version,
                      "queued_at": stamp(now)},
            ))


def complete_poll(engine, claim, now, postings=None, error=None, retry_after=0, *, boards=None):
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
            update_jobs(conn, claim.source, postings, now, initial=not health.get("last_success"))
            health.update(last_success=stamp(now), count=len(postings))
            if boards is not None:
                health["suggested_boards"] = list(boards.values())
                if boards and claim.source.auto_enroll_public_boards:
                    page = claim.source.page_url
                    enrolled = conn.execute(select(func.count()).select_from(sources).where(
                        sources.c.data["discovered_from"].as_string() == page,
                    )).scalar_one()
                    registered = set(conn.execute(select(sources.c.id).where(
                        sources.c.id.in_(boards),
                    )).scalars())
                    available = [item for ident, item in boards.items() if ident not in registered]
                    for item in available[:max(0, PAGE_BOARD_LIMIT - enrolled)]:
                        save_source(
                            conn, Source.model_validate(item), now,
                            enroll=True, discovered_from=page,
                        )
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
    boards = None
    try:
        if claim.source.adapter == "career_page":
            postings, boards = discover_page(claim.source)
        else:
            postings = discover(claim.source, client)
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        retry = error.response.headers.get("retry-after", "")
        seconds = min(int(retry), 86400) if re.fullmatch(r"[0-9]{1,8}", retry) else 0
        complete_poll(engine, claim, datetime.now(UTC), error=f"HTTP {status}", retry_after=seconds)
    except (httpx.RequestError, OSError, ValueError, KeyError, TypeError, AttributeError):
        complete_poll(engine, claim, datetime.now(UTC), error="Feed request or validation failed")
    else:
        complete_poll(engine, claim, datetime.now(UTC), postings, boards=boards)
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
            return save_source(conn, source, datetime.now(UTC))

    @router.post("/sources/enroll")
    def enroll_sources(enrollment: Enrollment):
        if mode == "demo":
            raise HTTPException(409, "Enable live dry run to register public boards")
        boards = {source.identity: source for source in enrollment.boards()}
        with transaction(database(database_url())) as conn:
            now = datetime.now(UTC)
            return [save_source(conn, source, now, enroll=True) for source in boards.values()]

    @router.post("/sources/enroll-csv")
    def enroll_csv(payload: EmployerCSV):
        if mode == "demo":
            raise HTTPException(409, "Enable live dry run to register public boards")
        try:
            rows = DictReader(StringIO(payload.content.removeprefix("\ufeff")), strict=True)
            if rows.fieldnames != ["employer", "board_url"]:
                raise ValueError("Use the employer,board_url CSV headers")
            boards = {}
            for index, row in enumerate(rows, 1):
                if index > 100 or None in row:
                    raise ValueError("Use at most 100 employer and board URL pairs")
                enrollment = Enrollment(employer=(row["employer"] or "").strip(),
                                        board_urls=[(row["board_url"] or "").strip()])
                source, = enrollment.boards()
                if (source.identity in boards
                        and boards[source.identity].employer != source.employer):
                    raise ValueError("Use one employer name for each public board")
                boards[source.identity] = source
            if not boards:
                raise ValueError("Provide at least one employer and board URL")
        except (ValueError, CSVError):
            raise HTTPException(422, "Use at most 100 valid rows with employer,board_url headers"
                                ) from None
        with transaction(database(database_url())) as conn:
            now = datetime.now(UTC)
            return [save_source(conn, source, now, enroll=True) for source in boards.values()]

    @router.post("/sources/page-snapshot")
    def import_page(snapshot: PageSnapshot):
        if mode == "demo":
            raise HTTPException(409, "Enable live dry run to import a public board snapshot")
        try:
            page = public_url(snapshot.page_url)
            postings, suggested = normalize_page(page, snapshot.employer, snapshot.html)
            if not postings and not suggested:
                raise ValueError("The snapshot has no supported postings or board links")
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        if postings:
            with transaction(database(database_url())) as conn:
                identity = "page:" + sha256(page.encode()).hexdigest()
                record_postings(conn, identity, postings, datetime.now(UTC),
                                initial=True, complete=False)
        return {"imported": len(postings), "suggested_boards": list(suggested.values())}

    @router.get("/jobs")
    def list_jobs(offset: Annotated[int, Field(ge=0)] = 0):
        with database(database_url()).connect() as conn:
            profile = Profile.model_validate(profile_row(conn).data)
            now = datetime.now(UTC)
            identity = func.coalesce(jobs.c.data["vacancy_key"].as_string(), jobs.c.id)
            ranked = select(
                jobs, func.count().over(partition_by=identity).label("source_count"),
                func.row_number().over(partition_by=identity, order_by=(
                    jobs.c.data["open"].as_boolean().desc().nulls_last(),
                    jobs.c.data["first_seen"].as_string(), jobs.c.id,
                )).label("alias_rank"),
            ).subquery()
            return [
                {"id": row.id, "source": row.source, "version": row.version,
                 "vacancy_key": requisition_key(row.data) or vacancy_key(row.data, row.id),
                 "application_readiness": application_readiness(row.data, profile, now),
                 "source_count": row.source_count,
                 **{key: val for key, val in row.data.items() if key not in {"raw", "description"}}}
                for row in conn.execute(select(ranked).where(ranked.c.alias_rank == 1)
                                        .order_by(ranked.c.id).offset(offset).limit(100)).mappings()
            ]

    return router
