"""Clean tables for the knowledge index, read from the Word copy of each approved PDF.

PDF text extraction runs table cells together into one long line. The .docx keeps every row and
column, and its heading numbers are the same as the PDF outline, so each table gets the right
section; its page is found in the PDF. Each table becomes "cell | cell" rows, stored next to the
PDF chunks with content_type "table". Uses only the standard library (zipfile + XML).
"""
from __future__ import annotations

import hashlib
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator
from xml.etree import ElementTree

from .pdf_sections import DEFAULT_SKIP_SECTIONS, parse_heading, section_ranges

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


@dataclass(frozen=True)
class DocxTable:
    heading: str             # the heading above the table, e.g. "2.3.1  Key elements on this screen"
    rows: list[list[str]]    # first row is the header


def _norm(text: str) -> str:
    return " ".join(text.split())


def _text(element: ElementTree.Element) -> str:
    return "".join(t.text or "" for t in element.iter(_W + "t"))


def _is_data_table(rows: list[list[str]]) -> bool:
    """A real table: a header with 2+ filled cells and at least one data row with 2+ filled cells.
    Word "note boxes" (one filled cell per row) and one-row tables are left to the PDF text."""
    filled = lambda row: sum(1 for c in row if c)
    return len(rows) >= 2 and filled(rows[0]) >= 2 and any(filled(r) >= 2 for r in rows[1:])


def iter_tables(docx_path: str | Path) -> Iterator[DocxTable]:
    with zipfile.ZipFile(docx_path) as z:
        body = ElementTree.fromstring(z.read("word/document.xml")).find(_W + "body")
    heading = ""
    for element in body if body is not None else []:
        if element.tag == _W + "p":
            style = element.find(f"{_W}pPr/{_W}pStyle")
            if style is not None and style.get(_W + "val", "").lower().startswith("heading") and _norm(_text(element)):
                heading = _text(element)
        elif element.tag == _W + "tbl":
            rows = [[_norm(" ".join(_text(p) for p in cell.iter(_W + "p"))).replace("|", "/")
                     for cell in row.findall(_W + "tc")] for row in element.findall(_W + "tr")]
            if _is_data_table(rows):
                yield DocxTable(heading, rows)


def table_chunks(table: DocxTable, max_chars: int) -> list[str]:
    """Rows as "cell | cell" lines, split into parts of about max_chars; every part repeats the header."""
    head = [f"{_norm(table.heading)} (table)", " | ".join(table.rows[0])]
    parts, current = [], list(head)
    for row in table.rows[1:]:
        line = " | ".join(row)
        if len(current) > len(head) and len("\n".join(current + [line])) > max_chars:
            parts.append("\n".join(current))
            current = list(head)
        current.append(line)
    parts.append("\n".join(current))
    return parts


def table_page(pages: list[str], table: DocxTable, first: int, last: int) -> int:
    """First page in the section whose (lowercased, normalized) text shows the first two header cells."""
    probes = [c.lower() for c in table.rows[0] if c][:2]
    for page in range(first, min(last, len(pages)) + 1):
        if all(p in pages[page - 1] for p in probes):
            return page
    return first


def table_records(pdf: Any, docx_path: str | Path, base_metadata: dict[str, Any], max_chars: int,
                  skip_titles: list[str] | tuple[str, ...] = DEFAULT_SKIP_SECTIONS) -> list[tuple[str, str, dict[str, Any]]]:
    """(chunk_id, text, metadata) for every data table of the Word copy, cited to the PDF's section and page."""
    toc = [(level, title, page) for level, title, page, *_ in pdf.get_toc()]
    by_number = section_ranges(toc, len(pdf))
    by_title = {_norm(title).lower(): (page, toc[i + 1][2] if i + 1 < len(toc) else page)
                for i, (_, title, page) in enumerate(toc)}
    skip = {_norm(t).lower() for t in skip_titles}
    pages = [_norm(page.get_text("text")).lower() for page in pdf]
    records = []
    for table_no, table in enumerate(iter_tables(docx_path), start=1):
        number, title = parse_heading(table.heading)
        if not title or title.lower() in skip:
            continue
        first, last = by_number.get(number) if number in by_number else by_title.get(title.lower(), (1, len(pdf)))
        page = table_page(pages, table, first, last)
        for part, text in enumerate(table_chunks(table, max_chars), start=1):
            source = base_metadata.get("source_file", "")
            digest = hashlib.sha256(f"{source}|table|{table_no}|{part}|{text}".encode("utf-8")).hexdigest()
            metadata = {**base_metadata, "page": page, "chunk": part, "table": table_no,
                        "content_type": "table", "section_title": title}
            if number:
                metadata["section"] = number
            records.append((digest, text, metadata))
    return records
