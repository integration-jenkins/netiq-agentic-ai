"""Clean PDF pages for ingestion and tell which section each piece of text belongs to.

Uses the PDF's own bookmark outline: both approved documents have one entry per numbered heading,
and every heading also appears as a line on its page, so sections are read, not guessed.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Iterator

DEFAULT_SKIP_SECTIONS = ("Table of Contents", "Document Control", "Document Revision History")
_NUMBERED = re.compile(r"^\s*(\d+(?:\.\d+)*)\s+(.*\S)\s*$")


def _norm(text: str) -> str:
    return " ".join(text.split())


def _shape(line: str) -> str:
    """A line with its numbers blanked, so "Page 4 of 187" and "Page 41 of 187" look the same."""
    return re.sub(r"\d+", "#", _norm(line))


def parse_heading(title: str) -> tuple[str | None, str]:
    """("4.1.2.2", "How to use it") for a numbered heading, (None, title) otherwise."""
    m = _NUMBERED.match(title)
    return (m.group(1), _norm(m.group(2))) if m else (None, _norm(title))


def section_ranges(toc: list, last_page: int) -> dict[str, tuple[int, int]]:
    """Section number -> (first page, last page); a section ends where the next non-child entry starts."""
    ranges: dict[str, tuple[int, int]] = {}
    for i, (_, title, page) in enumerate(toc):
        number, _ = parse_heading(title)
        if number is None:
            continue
        end = last_page
        for _, later_title, later_page in toc[i + 1:]:
            later, _ = parse_heading(later_title)
            if not (later and later.startswith(number + ".")):
                end = later_page
                break
        ranges[number] = (page, end)
    return ranges


def repeated_lines(pages: list[str], min_share: float = 0.8) -> set[str]:
    """Line shapes found on at least `min_share` of the pages: page headers and footers."""
    counts = Counter(shape for text in pages for shape in {_shape(l) for l in text.splitlines() if l.strip()})
    return {shape for shape, n in counts.items() if n >= min_share * len(pages)}


def strip_lines(text: str, repeated: set[str]) -> str:
    return "\n".join(l for l in text.splitlines() if _shape(l) not in repeated)


def skipped_pages(toc: list, skip_titles: list[str] | tuple[str, ...]) -> set[int]:
    """Pages that belong only to front-matter entries (contents, document control, revision history)."""
    wanted = {_norm(t).lower() for t in skip_titles}
    skip: set[int] = set()
    for i, (_, title, page) in enumerate(toc):
        if _norm(title).lower() in wanted:
            next_page = toc[i + 1][2] if i + 1 < len(toc) else page + 1
            skip.update(range(page, next_page))
    return skip


def _is_heading(line: str, title: str) -> bool:
    line, title = _norm(line), _norm(title)
    return bool(line) and (line == title or line.startswith(title[:30]) or (len(line) > 8 and title.startswith(line)))


def split_sections(text: str, headings: list[str], current: str) -> list[tuple[str, str]]:
    """Cut one page's text where each of its headings starts; text before the first one stays in `current`."""
    pieces: list[tuple[str, str]] = []
    pending, buffer = list(headings), []
    for line in text.splitlines():
        hit = next((i for i, title in enumerate(pending) if _is_heading(line, title)), None)
        if hit is not None:
            if any(l.strip() for l in buffer):
                pieces.append((current, "\n".join(buffer)))
            current, pending, buffer = pending[hit], pending[hit + 1:], [line]
        else:
            buffer.append(line)
    if any(l.strip() for l in buffer):
        pieces.append((current, "\n".join(buffer)))
    return pieces


def iter_sections(pdf: Any, skip_titles: list[str] | tuple[str, ...] = DEFAULT_SKIP_SECTIONS,
                  min_share: float = 0.8) -> Iterator[tuple[int, str, str]]:
    """Yield (page number, heading title, text) for every content page of an open PyMuPDF document."""
    toc = [(level, title, page) for level, title, page, *_ in pdf.get_toc()]
    headings: dict[int, list[str]] = defaultdict(list)
    for _, title, page in toc:
        headings[page].append(title)
    skip = skipped_pages(toc, skip_titles)
    texts = [page.get_text("text") for page in pdf]
    repeated = repeated_lines(texts, min_share)
    current = ""
    for page_no, raw in enumerate(texts, start=1):
        if page_no not in skip:
            for section, text in split_sections(strip_lines(raw, repeated), headings.get(page_no, []), current):
                if _norm(text) != _norm(section):  # a heading with nothing under it on this page adds only noise
                    yield page_no, section, text
        if headings.get(page_no):
            current = headings[page_no][-1]
