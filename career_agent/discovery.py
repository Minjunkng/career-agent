import json
import re
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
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
from pydantic import (
    BaseModel,
    Field,
    StrictBool,
    StringConstraints,
    ValidationError,
    model_validator,
)
from sqlalchemy import JSON, Boolean, Column, String, Table, func, or_, select

from career_agent.career_pages import (
    CareerPageError,
    CareerPageRateLimited,
    CareerPageReader,
    career_scope,
    extract_page,
    fetch_career_page,
    linked_career_pages,
    posting_url,
    public_url,
)
from career_agent.knowledge import Profile, profile_row
from career_agent.rendered_careers import bamboo_page
from career_agent.storage import (
    database,
    database_url,
    job_versions,
    jobs,
    metadata,
    outbox,
    transaction,
)
from career_agent.vacancies import (
    application_readiness,
    ats_posting_key,
    public_ats_posting,
    requisition_key,
    vacancy_key,
)

PAGE_BOARD_LIMIT = 30
LINKED_PAGE_LIMIT = 5
NO_LISTINGS = "No structured job postings or supported public board links were found on this page."
NOTIFIER_HOME = "https://my-job-notifier.vercel.app/"
NOTIFIER_BOARD = "canada"
NOTIFIER_COUNTRIES = {"canada", "both"}
NOTIFIER_DETAIL_LIMIT = 24
NOTIFIER_ORIGIN = NOTIFIER_HOME.removesuffix("/")
NOTIFIER_PATH = "/api/jobs"
NOTIFIER_SOURCE_ID = "job_notifier:" + NOTIFIER_BOARD
NOTIFIER_EMPLOYER_FIELDS = (
    "title", "location", "description", "work_mode", "employment_type", "salary", "published_at",
    "requisition_id", "employer_url", "employer_closed", "listing_only", "location_conflict",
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
    adapter: Literal[
        "greenhouse", "lever", "lever_eu", "ashby", "career_page",
        "smartrecruiters", "job_notifier",
    ]
    board: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")]
    employer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    interval: int = Field(default=60, ge=15, le=1440)
    enabled: bool = True
    page_url: str | None = None
    page_polling_permitted: StrictBool = False
    auto_enroll_public_boards: bool = False
    scan_linked_pages: bool = False
    render_public_page: StrictBool = False

    @model_validator(mode="before")
    @classmethod
    def read_board_url(cls, values):
        if not isinstance(values, dict) or not isinstance(values.get("board"), str):
            return values
        if values.get("adapter") == "job_notifier":
            if values.get("page_polling_permitted") is not True:
                raise ValueError("Confirm that JobNotifier permits recurring reads")
            if values["board"] not in {NOTIFIER_BOARD, NOTIFIER_HOME}:
                raise ValueError("Use the Canadian JobNotifier source")
            return {
                **values, "board": NOTIFIER_BOARD, "page_url": NOTIFIER_HOME,
                "employer": "JobNotifier", "scan_linked_pages": False,
                "auto_enroll_public_boards": False, "render_public_page": False,
            }
        if values.get("adapter") == "career_page":
            if values.get("page_polling_permitted") is not True:
                raise ValueError("Confirm that the employer permits recurring reads")
            page_url = values.get("page_url") or values["board"]
            if not isinstance(page_url, str):
                raise ValueError("Use a public HTTPS career page URL")
            page = public_url(page_url)
            if values.get("render_public_page") is True:
                bamboo_page(page)
            if values.get("scan_linked_pages"):
                career_scope(page)
            return {**values, "board": sha256(page.encode()).hexdigest(), "page_url": page}
        if values.get("scan_linked_pages"):
            raise ValueError("Linked-page scans are available for approved employer career pages")
        if values.get("render_public_page"):
            raise ValueError("Browser rendering is available for approved BambooHR career pages")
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
    def __init__(self, keep_lines=False):
        super().__init__()
        self.parts = []
        self.keep_lines = keep_lines

    def handle_starttag(self, tag, _attrs):
        if self.keep_lines and tag in {"br", "p", "li", "h1", "h2", "h3", "h4"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        self.handle_starttag(tag, ())

    def handle_data(self, data):
        self.parts.append(data)


def plain_text(value, *, keep_lines=False):
    parser = Description(keep_lines)
    parser.feed(unescape(value))
    if keep_lines:
        return "\n".join(filter(None, (" ".join(line.split()) for line in
                                       " ".join(parser.parts).splitlines())))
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
    return normalize_page_data(page, employer, *extract_page(html))


def normalize_page_data(page, employer, nodes, links):
    postings = {}
    for node in nodes:
        title, description = node.get("title"), node.get("description")
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 300:
            raise CareerPageError("A structured posting has a missing or invalid title")
        if not isinstance(description, str) or not description.strip():
            raise CareerPageError("A structured posting has no description")
        url = posting_url(page, node.get("url"))
        key = vacancy_key({"url": url}, "")
        if key in postings:
            raise CareerPageError("Multiple structured postings share the same URL")
        identifier = node.get("identifier")
        published = node.get("datePosted")
        postings[key] = {
            "title": title.strip(), "description": plain_text(description, keep_lines=True)[:20000],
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
        raise CareerPageError(NO_LISTINGS)
    return postings, boards


def discover_linked_pages(source, after=None, backfill_complete=False):
    deadline = monotonic() + 45
    page = source.page_url
    reader = CareerPageReader(page)
    nodes, links = extract_page(reader.read(page))
    postings, boards = normalize_page_data(page, source.employer, nodes, links)
    candidates = linked_career_pages(page, links)
    if not candidates and not postings and not boards:
        raise CareerPageError(NO_LISTINGS)
    start = bisect_right(candidates, after) if after else 0
    if start >= len(candidates):
        start = 0
    checked = blocked = failed = 0
    for linked in candidates[start:start + LINKED_PAGE_LIMIT]:
        if monotonic() >= deadline:
            break
        checked += 1
        if not reader.allows(linked):
            blocked += 1
            continue
        try:
            found, suggested = normalize_page(linked, source.employer, reader.read(linked))
        except CareerPageRateLimited:
            raise
        except (OSError, ValueError):
            failed += 1
            continue
        for ident, posting in found.items():
            postings.setdefault(ident, posting)
        boards.update(suggested)
    end = start + checked
    more = end < len(candidates)
    scan = {
        "available": len(candidates), "checked": checked, "blocked": blocked, "failed": failed,
        "after": (candidates[end - 1] if checked else after) if more else None,
        "backfill_complete": backfill_complete or not more,
    }
    return postings, dict(list(boards.items())[:PAGE_BOARD_LIMIT]), scan


def discover_rendered_page(source, render, after, backfill_complete):
    payload = render(source.page_url, after)
    postings = {}
    checked = payload["checked"]
    for row in payload["rows"]:
        url = posting_url(source.page_url, row["url"])
        if bamboo_page(url).path.rstrip("/").split("/")[-1] != row["id"]:
            raise CareerPageError("The browser returned an invalid public posting")
        key = vacancy_key({"url": url}, "")
        if not row["title"] or not row["description"].strip() or key in postings:
            raise CareerPageError("The browser returned invalid posting details")
        postings[key] = {
            "title": row["title"][:300], "employer": source.employer,
            "location": row["location"][:300] or None, "description": row["description"][:20000],
            "url": url, "origin_page": source.page_url, "published_at": None,
        }
    scan = {
        "available": payload["available"], "checked": checked, "failed": payload["failed"],
        "blocked": 0, "after": payload["after"],
        "backfill_complete": backfill_complete or payload["backfill_complete"],
    }
    return postings, scan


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
            result[ident] = normalize_smartrecruiters(detail, ident, source, listing)
    return result


def normalize_smartrecruiters(detail, ident, source, listing):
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
    return {
        "title": title, "employer": source.employer,
        "location": ", ".join(filter(None, (location.get("city"), location.get("region"),
                                           location.get("country")))) or None,
        "description": description, "url": safe_link(detail["postingUrl"]),
        "work_mode": "remote" if location.get("remote") is True else None,
        "published_at": detail.get("releasedDate") or listing.get("releasedDate"),
        "employment_type": (detail.get("typeOfEmployment") or {}).get("label"),
        "requisition_id": detail.get("jobId"),
    }


def notifier_detail(client, target, listing):
    adapter, board, ident = target
    source = Source(adapter=adapter, board=board, employer=listing["employer"])
    if adapter == "ashby":
        rows = discover(source, client).values()
        return next((row for row in rows if public_ats_posting(row["url"]) == target), None)
    if adapter == "greenhouse":
        endpoint = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{ident}"
        payload = read_json(client, endpoint, {})
    elif adapter == "smartrecruiters":
        endpoint = f"https://api.smartrecruiters.com/v1/companies/{board}/postings/{ident}"
        return normalize_smartrecruiters(read_json(client, endpoint, {}), ident, source, {})
    else:
        host = "api.eu.lever.co" if adapter == "lever_eu" else "api.lever.co"
        payload = read_json(client, f"https://{host}/v0/postings/{board}/{ident}", {"mode": "json"})
    if str(payload["id"]).lower() != ident:
        return None
    return normalize(payload, source)[1]


def notifier_rows(client):
    endpoint = NOTIFIER_ORIGIN + NOTIFIER_PATH
    next_page = endpoint
    visited = set()
    rows = []
    total = None
    deadline = monotonic() + 70
    for _ in range(30):
        if monotonic() >= deadline:
            raise CareerPageError("JobNotifier pagination exceeded the scan time limit")
        if next_page in visited or not next_page.startswith(endpoint):
            raise CareerPageError("JobNotifier returned invalid pagination")
        visited.add(next_page)
        payload = read_json(client, next_page, None)
        batch = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(batch, list) or len(rows) + len(batch) > 10000:
            raise CareerPageError("JobNotifier returned an invalid or oversized jobs response")
        expected = payload.get("total")
        if expected is None:
            expected = total
        if expected is not None and (
            type(expected) is not int or not 0 <= expected <= 10000
            or total is not None and expected != total
        ):
            raise CareerPageError("JobNotifier changed its inventory count during pagination")
        total = expected
        rows.extend(batch)
        following = payload.get("next")
        if following is None:
            if total is not None and len(rows) != total:
                raise CareerPageError("JobNotifier returned an incomplete inventory")
            return rows
        if not isinstance(following, str) or not batch:
            raise CareerPageError("JobNotifier returned invalid pagination")
        next_page = public_url(urljoin(next_page, following))
        parts = urlsplit(next_page)
        if parts.netloc != urlsplit(endpoint).netloc or parts.path != NOTIFIER_PATH:
            raise CareerPageError("JobNotifier returned an out-of-scope next page")
    raise CareerPageError("JobNotifier exceeded the pagination limit")


def notifier_date(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
        return parsed.astimezone(UTC).isoformat() if parsed.tzinfo is not None else None
    except ValueError:
        return None


def us_only_location(location):
    return bool(re.search(
        r"\b(?:us|usa|united states)[ -]+only\b|\b(?:only|exclusive to)[ -]+(?:the )?"
        r"(?:us|usa|united states)\b|\b(?:no|excludes?) canada\b",
        location or "", re.IGNORECASE,
    ))


def normalize_notifier(payload):
    rows = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or len(rows) > 10000:
        raise CareerPageError("JobNotifier returned an unsupported or oversized listings response")
    postings = {}
    excluded = 0
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("country"), str):
            raise CareerPageError("JobNotifier returned an invalid country field")
        if row["country"].casefold() not in NOTIFIER_COUNTRIES:
            excluded += 1
            continue
        employer, title, location = (row.get(field) for field in ("company", "title", "location"))
        try:
            url = public_url(row["url"]) if isinstance(row.get("url"), str) else None
        except ValueError:
            url = None
        if (not url or not all(isinstance(value, str) and 0 < len(value.strip()) <= limit
                               for value, limit in ((employer, 200), (title, 300)))
                or not isinstance(location, str) or len(location) > 1000):
            raise CareerPageError("JobNotifier returned an invalid Canadian posting")
        key = vacancy_key({"url": url}, "")
        country = row["country"].casefold()
        origin = {
            "id": row.get("id"), "publisher": row.get("source"),
            "first_seen_at": notifier_date(row.get("firstSeenAt")),
            "location": location.strip() or None, "country": country, "url": url,
        }
        origin = {
            k: v for k, v in origin.items() if v is None or isinstance(v, str) and len(v) <= 2000
        }
        posting = {
            "employer": employer.strip(), "title": title.strip(),
            "location": location.strip() or None, "country": country,
            "url": url, "description": "", "origin_page": NOTIFIER_HOME, "listing_only": True,
            "published_at": None, "source_listed": True,
            "location_conflict": us_only_location(location),
        }
        previous = postings.get(key)
        originals = (previous or {}).get("notifier_observations", [])
        chosen = min((previous, posting), key=lambda item: (
            item["url"], item["employer"], item["title"], item["location"] or "",
        )) if previous else posting
        postings[key] = {**chosen, "notifier_observations": [*originals, origin],
                         "location_conflict": posting["location_conflict"]
                         or bool(previous and previous.get("location_conflict"))}
    return postings, excluded


def enrich_notifier(client, postings, after):
    targets = sorted((key, target) for key, posting in postings.items()
                     if not posting["location_conflict"]
                     and (target := public_ats_posting(posting["url"])))
    offset = bisect_right([key for key, _ in targets], after) if after else 0
    selected = (targets[offset:] + targets[:offset])[:NOTIFIER_DETAIL_LIMIT]
    deadline = monotonic() + 35

    def detail(item):
        key, target = item
        if monotonic() >= deadline:
            return key, None, False
        try:
            return key, notifier_detail(client, target, postings[key]), True
        except httpx.HTTPStatusError as error:
            if error.response.status_code in (404, 410):
                return key, {"employer_closed": True}, True
            return key, None, True
        except (httpx.HTTPError, OSError, ValueError, TypeError, AttributeError, KeyError):
            return key, None, True

    checked = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for key, result, attempted in pool.map(detail, selected):
            if attempted:
                checked.append(key)
            if result and result.get("employer_closed"):
                postings[key]["employer_closed"] = True
            elif result and result["description"].strip():
                listing = postings[key]
                postings[key] = {
                    **listing, **{k: v for k, v in result.items() if k not in {"url", "raw"}},
                    "description": result["description"][:20000],
                    "location": result.get("location") or listing["location"],
                    "employer_url": result["url"],
                    "location_conflict": us_only_location(result.get("location")),
                    "requisition_id": result.get("requisition_id")
                    or (result.get("raw") or {}).get("requisition_id"),
                    "listing_only": False, "employer_closed": False,
                }
    return checked


def discover_notifier(client, *, enrich=True):
    postings, _ = normalize_notifier({"jobs": notifier_rows(client)})
    if enrich:
        enrich_notifier(client, postings, None)
    return postings


def reuse_employer_observations(conn, postings, now):
    """Use current details from another owner-approved source for the same vacancy."""
    waiting = {key for key, posting in postings.items() if posting["listing_only"]
               and not posting.get("location_conflict") and not posting.get("employer_closed")}
    if not waiting:
        return
    candidates = conn.execute(select(jobs.c.data).select_from(jobs).join(
        sources, sources.c.id == jobs.c.source,
    ).where(
        sources.c.enabled.is_(True), jobs.c.source != NOTIFIER_SOURCE_ID,
        jobs.c.data["open"].as_boolean().is_(True),
        jobs.c.data["last_seen"].as_string() >= stamp(now - timedelta(hours=48)),
        jobs.c.data["vacancy_key"].as_string().in_(sorted(waiting)),
    ).order_by(jobs.c.data["last_seen"].as_string().desc(), jobs.c.id)).scalars()
    for employer in candidates:
        key = employer["vacancy_key"]
        if key not in waiting or not employer.get("description", "").strip():
            continue
        waiting.remove(key)
        postings[key].update({
            field: employer[field] for field in NOTIFIER_EMPLOYER_FIELDS
            if field in employer
        })
        postings[key].update(
            listing_only=False, employer_url=employer["url"], employer_closed=False,
            location_conflict=us_only_location(employer.get("location")),
        )


def discover(source: Source, client: httpx.Client):
    if source.adapter == "job_notifier":
        return discover_notifier(client)
    if source.adapter == "smartrecruiters":
        return discover_smartrecruiters(source, client)
    if source.adapter == "career_page":
        if source.scan_linked_pages:
            return discover_linked_pages(source)[0]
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
    scan_after: str | None = None
    backfill_complete: bool = False
    notifier_after: str | None = None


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
        health = row.data.get("health", {})
        scan = health.get("linked_scan", {})
        return Claim(Source.model_validate(row.data["config"]), token,
                     scan.get("after"), scan.get("backfill_complete", False),
                     health.get("notifier_after"))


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
        previous = row.data if row else {}
        if source_id == NOTIFIER_SOURCE_ID:
            if posting is None:
                if previous.get("source_listed") is False:
                    continue
                posting = {"source_listed": False}
            open_status = not posting.get("employer_closed", previous.get("employer_closed", False))
        else:
            open_status = posting is not None
            if not open_status and not previous["open"]:
                continue
        listed = posting is not None and posting.get("source_listed") is not False
        material = {key: value for key, value in (posting or {}).items() if key not in (
            "raw", "updated_at_source", "notifier_observations",
        )}
        digest = sha256(json.dumps(material, sort_keys=True).encode()).hexdigest()
        changed = not row or previous["open"] != open_status or (
            posting is not None and previous["hash"] != digest
        )
        data = {
            **previous, **(posting or {}), "hash": digest if posting else previous["hash"],
            "first_seen": previous.get("first_seen", stamp(now)),
            "last_seen": stamp(now) if listed else previous["last_seen"],
            "open": open_status,
            "initial_backfill": previous.get("initial_backfill", True) if row else initial,
        }
        job_id = row.id if row else str(uuid4())
        data["vacancy_key"] = (ats_posting_key(data, source_id) or requisition_key(data)
                               or vacancy_key(data, job_id))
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


def complete_poll(engine, claim, now, postings=None, error=None, retry_after=0,
                  *, boards=None, scan=None, notifier=None):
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
            initial = not health.get("last_success") or (scan is not None
                                                         and not claim.backfill_complete)
            if notifier is not None:
                checked, excluded = notifier
                if checked:
                    health["notifier_after"] = checked[-1]
                health["notifier_details_checked"] = len(checked)
                health["notifier_excluded"] = excluded
                unchecked = set(postings).difference(checked)
                prior = conn.execute(select(jobs.c.external_id, jobs.c.data).where(
                    jobs.c.source == claim.source.identity,
                )).mappings()
                for prior_job in prior:
                    key = prior_job.external_id
                    if (key in unchecked and not postings[key]["location_conflict"]
                            and prior_job.data.get("source_listed", True)):
                        postings[key].update({
                            field: prior_job.data[field] for field in NOTIFIER_EMPLOYER_FIELDS
                            if field in prior_job.data
                        })
                reuse_employer_observations(conn, postings, now)
            update_jobs(conn, claim.source, postings, now, initial=initial)
            health.update(last_success=stamp(now), count=len(postings))
            if claim.source.adapter == "job_notifier":
                health["details_verified"] = sum(
                    not posting["listing_only"] and not posting.get("location_conflict")
                    and not posting.get("employer_closed") for posting in postings.values()
                )
                health["notifier_held"] = len(postings) - health["details_verified"]
            if scan is not None:
                health["linked_scan"] = scan
            else:
                health.pop("linked_scan", None)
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


def poll_once(engine, client, render=None):
    claim = claim_due(engine, datetime.now(UTC))
    if not claim:
        return False
    boards = scan = notifier = None
    try:
        if claim.source.render_public_page:
            if render is None:
                raise CareerPageError("The optional public browser worker is unavailable")
            cursor = claim.scan_after if (claim.scan_after or "").isdigit() else None
            postings, scan = discover_rendered_page(
                claim.source, render, cursor, claim.backfill_complete,
            )
        elif claim.source.scan_linked_pages:
            postings, boards, scan = discover_linked_pages(
                claim.source, claim.scan_after, claim.backfill_complete,
            )
        elif claim.source.adapter == "career_page":
            postings, boards = discover_page(claim.source)
        elif claim.source.adapter == "job_notifier":
            postings, excluded = normalize_notifier({"jobs": notifier_rows(client)})
            notifier = enrich_notifier(client, postings, claim.notifier_after), excluded
        else:
            postings = discover(claim.source, client)
    except CareerPageRateLimited as error:
        complete_poll(engine, claim, datetime.now(UTC), error=str(error),
                      retry_after=error.retry_after)
    except CareerPageError as error:
        complete_poll(engine, claim, datetime.now(UTC), error=str(error))
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        retry = error.response.headers.get("retry-after", "")
        seconds = min(int(retry), 86400) if re.fullmatch(r"[0-9]{1,8}", retry) else 0
        complete_poll(engine, claim, datetime.now(UTC), error=f"HTTP {status}", retry_after=seconds)
    except (httpx.RequestError, OSError, ValueError, KeyError, TypeError, AttributeError):
        complete_poll(engine, claim, datetime.now(UTC), error="Feed request or validation failed")
    else:
        complete_poll(engine, claim, datetime.now(UTC), postings, boards=boards, scan=scan,
                      notifier=notifier)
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
                    func.coalesce(jobs.c.data["source_listed"].as_boolean(), True).desc(),
                    func.coalesce(jobs.c.data["listing_only"].as_boolean(), False),
                    jobs.c.data["first_seen"].as_string(), jobs.c.id,
                )).label("alias_rank"),
            ).subquery()
            return [
                {"id": row.id, "source": row.source, "version": row.version,
                 "vacancy_key": row.data.get("vacancy_key") or vacancy_key(row.data, row.id),
                 "application_readiness": application_readiness(row.data, profile, now),
                 "source_count": row.source_count,
                 **{key: val for key, val in row.data.items() if key not in {"raw", "description"}}}
                for row in conn.execute(select(ranked).where(ranked.c.alias_rank == 1)
                                        .order_by(ranked.c.id).offset(offset).limit(100)).mappings()
            ]

    return router
