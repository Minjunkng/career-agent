"""Stable vacancy identity and automatic-application freshness rules."""

import json
import re
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def public_ats_posting(url):
    """Recognize the provider's stable public posting ID from its hosted URLs."""
    if not url:
        return None
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != parts.hostname:
        return None
    host = parts.hostname
    path = parts.path.rstrip("/")
    board = r"([A-Za-z0-9][A-Za-z0-9_-]{0,79})"
    uuid = r"([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})"
    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io"}:
        adapter, pattern = "greenhouse", rf"/{board}/(?:jobs/)?([0-9]{{1,20}})"
    elif host in {"jobs.lever.co", "jobs.eu.lever.co", "jobs.ashbyhq.com"}:
        adapter = {"jobs.lever.co": "lever", "jobs.eu.lever.co": "lever_eu",
                   "jobs.ashbyhq.com": "ashby"}[host]
        pattern = rf"/{board}/{uuid}(?:/(?:apply|application))?"
    elif host in {"careers.smartrecruiters.com", "jobs.smartrecruiters.com"}:
        adapter = "smartrecruiters"
        pattern = rf"/{board}/([0-9]{{1,30}})(?:-[^/]+)?"
    else:
        return None
    match = re.fullmatch(pattern, path)
    if match:
        return adapter, match[1], match[2].lower()
    return None


def ats_posting_target(posting, source=None):
    target = public_ats_posting(posting.get("url"))
    if not target and source and source.startswith("greenhouse:"):
        board = source.removeprefix("greenhouse:")
        ident = str((posting.get("raw") or {}).get("id", ""))
        if (re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", board)
                and re.fullmatch(r"[0-9]{1,20}", ident)):
            target = "greenhouse", board, ident
    return target


def ats_posting_key(posting, source=None):
    target = ats_posting_target(posting, source)
    return digest(["ats-posting", target[0], target[1].lower(), target[2]]) if target else None


def vacancy_key(posting, job_id, source=None):
    url = posting.get("url")
    if not url:
        return digest(["job", job_id])
    if key := ats_posting_key(posting, source):
        return key
    parts = urlsplit(url)
    query = sorted(
        (key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.casefold().startswith("utm_")
    )
    canonical = urlunsplit((parts.scheme.lower(), parts.netloc.lower(),
                            parts.path.rstrip("/") or "/", urlencode(query), ""))
    return digest(["url", canonical])


def requisition_key(posting):
    employer = " ".join((posting.get("employer") or "").casefold().split())
    raw = posting.get("raw") or {}
    requisition = posting.get("requisition_id") or raw.get("requisition_id")
    if employer and isinstance(requisition, (str, int)) and not isinstance(requisition, bool):
        normalized = str(requisition).strip()
        if 0 < len(normalized) <= 180:
            return digest(["requisition", employer, normalized])
    return None


def posting_detail_hold(posting):
    if posting.get("source_listed") is False:
        return "source_delisted_unconfirmed"
    if posting.get("location_conflict"):
        return "location_conflict"
    if posting.get("listing_only"):
        return "unverified_posting_details"
    return None


def application_readiness(posting, profile, now):
    if not posting.get("open"):
        return "closed"
    if reason := posting_detail_hold(posting):
        return reason
    published = posting.get("published_at")
    published_at = None
    if isinstance(published, str):
        try:
            parsed = datetime.fromisoformat(published)
            if parsed.tzinfo is not None and parsed <= now:
                published_at = parsed.astimezone(UTC)
        except ValueError:
            pass
    if published_at is None and not profile.automation_allow_unknown_dates:
        return "unknown_publication"
    if published_at and now - published_at > timedelta(days=profile.automation_max_age_days):
        return "stale_publication"
    if posting.get("initial_backfill", True) and not profile.automation_allow_initial_backfill:
        return "initial_backfill"
    return "eligible"
