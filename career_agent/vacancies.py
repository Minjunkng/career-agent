"""Stable vacancy identity and automatic-application freshness rules."""

import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def vacancy_key(posting, job_id):
    url = posting.get("url")
    if not url:
        return digest(["job", job_id])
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


def application_readiness(posting, profile, now):
    if not posting.get("open"):
        return "closed"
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
