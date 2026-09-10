"""HTML table parsing that preserves the value context required by datasheets."""

from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup

_SPACE = re.compile(r"\s+")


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
