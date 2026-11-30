"""Reading order and conservative draft extraction for résumé imports."""

import re
from datetime import date

GUTTER = re.compile(r"(?<=\S) {4,}(?=\S)")
BULLET = re.compile(r"^(?:[-*•▪]\s+|\d{1,2}[.)]\s+)")
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
DATE_SEPARATOR = re.compile(r"\s*(?:[–—]|\s+-\s+|\s+to\s+)\s*", re.IGNORECASE)
GROUP_SECTIONS = {"experience", "education", "project"}
NON_EVIDENCE_SECTIONS = {"contact", "summary", "profile", "references"}


def pdf_segments(pages, *, columns=False):
    result = []
    for page, text in enumerate(pages, 1):
        lines = [(number, line) for number, line in enumerate(text.splitlines(), 1)
                 if line.strip()]
        if not columns or not lines:
            result.extend({"page": page, "line": number, "text": line} for number, line in lines)
            continue
        # The layout extractor pads each row to approximate horizontal position.
        # A genuine two-column gutter recurs across multiple rows.
        gaps = [match.span() for _, line in lines for match in GUTTER.finditer(line)]
        if not gaps:
            raise ValueError(f"No shared two-column gutter on page {page}; use visual rows")
        edges = sorted({point for pair in gaps for point in pair})
        width = max(len(line) for _, line in lines)
        # Sweep intervals so a large horizontal gap doesn't increase work per character.
        starts = {}
        ends = {}
        for left, right in gaps:
            starts[left] = starts.get(left, 0) + 1
            ends[right] = ends.get(right, 0) + 1
        support = best_support = 0
        split = 0
        for left, right in zip(edges, edges[1:]):
            support += starts.get(left, 0) - ends.get(left, 0)
            candidate = (left + right) // 2
            if (support, -abs(candidate - width // 2)) > (
                best_support, -abs(split - width // 2),
            ):
                best_support, split = support, candidate
        if best_support < 2:
            raise ValueError(f"No shared two-column gutter on page {page}; use visual rows")
        left_rows = []
        right_rows = []
        for number, line in lines:
            shared_gap = any(match.start() <= split < match.end()
                             for match in GUTTER.finditer(line))
            if shared_gap:
                pieces = ((left_rows, 1, line[:split]), (right_rows, 2, line[split:]))
            elif len(line) - len(line.lstrip()) >= split:
                pieces = ((right_rows, 2, line),)
            else:
                pieces = ((left_rows, 1, line),)
            for destination, column, value in pieces:
                destination.append({"page": page, "line": number, "column": column, "text": value})
        result.extend(left_rows)
        result.extend(right_rows)
    return result


def group_fields(line):
    parts = [item.strip() for item in line.split("|")]
    if len(parts) not in {2, 3} or any(not 1 <= len(item) <= 200 for item in parts):
        return None
    role, organization, *dates = parts
    values = {"title": role, "organization": organization}
    if not dates:
        return values, []
    tokens = DATE_SEPARATOR.split(dates[0])
    try:
        if len(tokens) != 2 or not ISO_DATE.fullmatch(tokens[0]):
            raise ValueError
        start = date.fromisoformat(tokens[0])
        end = None
        if tokens[1].casefold() not in {"present", "current"}:
            if not ISO_DATE.fullmatch(tokens[1]):
                raise ValueError
            end = date.fromisoformat(tokens[1])
        if end is not None and end < start:
            raise ValueError
    except ValueError:
        return values, ["Dates need owner review. Use an exact date range if known."]
    return {**values, "started_on": start, "ended_on": end}, []


def extracted_claims(segments, sections):
    """Group explicitly labelled roles and keep each claim linked to its original lines."""
    def section_of(segment):
        return sections.get(segment["text"].strip().rstrip(":").casefold())

    if not any(section_of(segment) for segment in segments):
        return None

    claims = []
    kind = None
    heading = group = None
    fields, warnings = {}, []
    group_has_claim = False
    bullet_lines = []
    previous_scope = None

    def emit(lines):
        nonlocal group_has_claim
        source = {**lines[0], "segments": list(lines), "warnings": warnings}
        if heading:
            source["heading"] = heading
        if group:
            source["group"] = group
        body = "\n".join(
            BULLET.sub("", item["text"].strip()) if index == 0 else item["text"].strip()
            for index, item in enumerate(lines)
        )
        if body:
            claims.append(({
                "kind": kind, "title": f"Résumé line {len(claims) + 1}", "text": body, **fields,
            }, source))
            group_has_claim = True

    def flush():
        if bullet_lines:
            emit(bullet_lines)
            bullet_lines.clear()

    def finish_group():
        flush()
        if group and not group_has_claim:
            emit([group])

    for segment in segments:
        scope = (segment.get("page"), segment.get("column"))
        if scope != previous_scope:
            finish_group()
            kind, heading, group = "experience", None, None
            fields, group_has_claim = {}, False
            warnings = ["This line is outside a recognized career section."]
            previous_scope = scope
        line = segment["text"].strip()
        section = section_of(segment)
        if section or line.rstrip(":").casefold() in NON_EVIDENCE_SECTIONS:
            finish_group()
            kind, heading, group = section, segment if section else None, None
            fields, warnings, group_has_claim = {}, [], False
            continue
        if not kind:
            continue
        if kind in GROUP_SECTIONS and not (segment.get("bullet") or BULLET.match(line)):
            if parsed := group_fields(line):
                finish_group()
                fields, warnings = parsed
                group, group_has_claim = segment, False
                continue
        if segment.get("bullet") or BULLET.match(line):
            flush()
            bullet_lines.append(segment)
        elif (bullet_lines and segment["line"] == bullet_lines[-1]["line"] + 1
              and indentation(segment) > indentation(bullet_lines[0])):
            bullet_lines.append(segment)
        else:
            flush()
            emit([segment])
    finish_group()
    return claims


def indentation(segment):
    text = segment["text"].expandtabs(4)
    return len(text) - len(text.lstrip())
