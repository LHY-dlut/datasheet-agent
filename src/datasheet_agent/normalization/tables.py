"""HTML table parsing that preserves the value context required by datasheets."""

from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup

_SPACE = re.compile(r"\s+")
# Bounded with surrounding spaces so a clipped string never exceeds max_chars.
_TRUNCATION_MARKER = " [...truncated...] "


def _span(value: Any) -> int:
    try:
        return max(1, int(str(value or 1)))
    except ValueError:
        return 1


def compact_text(value: str) -> str:
    return _SPACE.sub(" ", value).strip()


def expand_html_table(html: str) -> list[list[str]]:
    """Return a rectangular cell matrix with ``rowspan`` and ``colspan`` expanded."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table")
    if table is None:
        return []

    rows: list[list[str]] = []
    active: dict[int, tuple[int, str]] = {}
    for tr in table.find_all("tr"):
        output: list[str] = []
        column = 0

        def fill_active(output_row: list[str]) -> None:
            nonlocal column
            while column in active:
                remaining, value = active[column]
                output_row.append(value)
                if remaining == 1:
                    del active[column]
                else:
                    active[column] = (remaining - 1, value)
                column += 1

        fill_active(output)
        for cell in tr.find_all(["th", "td"], recursive=False):
            fill_active(output)
            value = compact_text(cell.get_text(" ", strip=True))
            colspan = _span(cell.get("colspan"))
            rowspan = _span(cell.get("rowspan"))
            for offset in range(colspan):
                output.append(value)
                if rowspan > 1:
                    active[column + offset] = (rowspan - 1, value)
            column += colspan
        fill_active(output)
        if output:
            rows.append(output)

    width = max((len(row) for row in rows), default=0)
    return [row + [""] * (width - len(row)) for row in rows]


def table_row_text(headers: list[str], row: list[str]) -> str:
    """Render a row with headers, so a detached row remains self-describing."""
    values = []
    for index, value in enumerate(row):
        header = (
            headers[index] if index < len(headers) and headers[index] else f"column_{index + 1}"
        )
        values.append(f"{header}: {value}" if value else f"{header}: <empty>")
    return "; ".join(values)


def is_synthetic_column_name(header: str, index: int) -> bool:
    """True when ``header`` is the positional placeholder this package invents.

    Header detection emits ``column_{index + 1}`` for cells it cannot label
    (empty header cells, or tables whose first row is data).  Matching both the
    text and the position keeps a genuine header that happens to read
    ``column_7`` at a different index.
    """
    return header == f"column_{index + 1}"


def retrieval_column_headers(headers: list[str]) -> list[str]:
    """Drop auto-generated ``column_N`` placeholders from the Columns context.

    A ``Columns:`` line made of synthetic names carries no retrieval signal yet
    can dominate the chunk (a 960-column VID table once produced 957 of them).
    Row rendering keeps the placeholders so detached rows stay self-describing.
    """
    return [
        header
        for index, header in enumerate(headers)
        if header and not is_synthetic_column_name(header, index)
    ]


def clip_head_tail(text: str, max_chars: int, *, marker: str = _TRUNCATION_MARKER) -> str:
    """Deterministically bound ``text`` while keeping both of its ends.

    Degenerate rows (hundreds of glued cells) and extremely wide header sets
    must not grow retrieval text without limit, but a plain tail cut would drop
    the trailing cells where datasheets park units and conditions.  Three
    quarters of the budget go to the head -- real column labels come first --
    and the remainder to the tail.  Text within the budget is returned as is,
    so normal tables are unchanged.
    """
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    head = max_chars * 3 // 4
    tail = max_chars - head - len(marker)
    if tail < 0:
        # Budget barely covers the marker: shrink the head instead of exceeding.
        head = max(max_chars - len(marker), 0)
        tail = 0
    clipped = f"{text[:head].rstrip()}{marker}"
    if tail:
        clipped = f"{clipped}{text[len(text) - tail :].lstrip()}"
    return clipped
