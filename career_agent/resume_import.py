"""Reading order for selectable-text résumé PDFs."""

import re

GUTTER = re.compile(r"(?<=\S) {4,}(?=\S)")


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
