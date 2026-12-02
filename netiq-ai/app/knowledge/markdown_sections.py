"""Markdown knowledge files -> sections -> chunks for the knowledge index.

The two approved knowledge files (the solution document and the user manual, converted to markdown)
have one heading per numbered section, so the section of every chunk is read from the headings, not
guessed. A chunk never spans two numbered sections, tables are cut between rows with their header
repeated, and every chunk starts with its section path so a passage on its own still says where it
belongs (and so keyword search can match section numbers such as "9.10.6").
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterator

from .pdf_sections import parse_heading

_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_TABLE_LINE = re.compile(r"^\s*\|")
_TABLE_SEPARATOR = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
_PATH_LIMIT = 240


@dataclass(frozen=True)
class MarkdownSection:
    number: str | None        # "4.3.2.1", or None for an unnumbered top-level heading
    title: str                # heading text without the number
    path: str                 # "4 Core Features > 4.3 Network Health Scorecard > 4.3.2 ..."
    text: str                 # body, including unnumbered sub-headings as plain lines


def _is_section_start(level: int, number: str | None) -> bool:
    """Numbered headings and top-level headings open a new section; other headings stay inside it."""
    return number is not None or level == 1


def iter_sections(markdown: str) -> Iterator[MarkdownSection]:
    """Yield every section with text. Headings inside code fences are ignored."""
    stack: list[tuple[int, str]] = []     # (heading level, "4.3 Title") of the open numbered sections
    current: dict | None = None
    in_fence = False

    def close() -> Iterator[MarkdownSection]:
        if current and current["lines"] and any(l.strip() for l in current["lines"]):
            text = "\n".join(current["lines"]).strip()
            if text:
                yield MarkdownSection(current["number"], current["title"], current["path"], text)

    for line in markdown.splitlines():
        if _FENCE.match(line):
            in_fence = not in_fence
        m = None if in_fence else _HEADING.match(line)
        if m:
            level, raw = len(m.group(1)), m.group(2).strip()
            number, title = parse_heading(raw)
            if _is_section_start(level, number):
                yield from close()
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, raw))
                path = " > ".join(h for _, h in stack)
                if len(path) > _PATH_LIMIT:
                    path = "... > " + " > ".join(h for _, h in stack[-2:])
                current = {"number": number, "title": title, "path": path, "lines": []}
                continue
            line = raw  # an unnumbered sub-heading stays in the text as a plain line
        if current is None:
            current = {"number": None, "title": "", "path": "", "lines": []}
        current["lines"].append(line)
    yield from close()


def _blocks(text: str) -> list[str]:
    """Paragraphs, list items and whole tables as separate blocks (blank lines separate blocks)."""
    blocks: list[str] = []
    para: list[str] = []
    table: list[str] = []

    def flush_para() -> None:
        if para:
            blocks.append("\n".join(para).strip())
            para.clear()

    def flush_table() -> None:
        if table:
            blocks.append("\n".join(table))
            table.clear()

    for line in text.splitlines():
        if _TABLE_LINE.match(line):
            flush_para()
            table.append(line.rstrip())
        elif not line.strip():
            flush_para()
            flush_table()
        else:
            flush_table()
            para.append(line.rstrip())
    flush_para()
    flush_table()
    return [b for b in blocks if b]


def _split_text(block: str, size: int, overlap: int) -> list[str]:
    """Cut one over-long paragraph at word boundaries (same rule as the plain-text chunker)."""
    block = " ".join(block.split())
    parts, start = [], 0
    while start < len(block):
        end = min(start + size, len(block))
        if end < len(block):
            boundary = block.rfind(" ", start + int(size * 0.65), end)
            if boundary > start:
                end = boundary
        piece = block[start:end].strip()
        if piece:
            parts.append(piece)
        if end >= len(block):
            break
        start = max(end - overlap, start + 1)
    return parts


def _split_table(block: str, size: int) -> list[str]:
    """Cut a table between rows; each piece repeats the header and separator rows."""
    lines = block.splitlines()
    head = lines[:2] if len(lines) > 1 and _TABLE_SEPARATOR.match(lines[1]) else []
    rows = lines[len(head):]
    head_text = "\n".join(head)
    pieces, current = [], []
    used = len(head_text)
    for row in rows:
        if current and used + len(row) + 1 > size:
            pieces.append("\n".join([*head, *current]))
            current, used = [], len(head_text)
        if len(row) > size:  # one very long row: keep it whole rather than breaking cells apart
            if current:
                pieces.append("\n".join([*head, *current]))
                current, used = [], len(head_text)
            pieces.append("\n".join([*head, row]))
            continue
        current.append(row)
        used += len(row) + 1
    if current:
        pieces.append("\n".join([*head, *current]))
    return pieces or [block]


def chunk_section(section: MarkdownSection, size: int, overlap: int) -> list[str]:
    """Chunks of at most about `size` characters, each starting with the section path."""
    prefix = f"Section: {section.path}\n" if section.path else ""
    budget = max(size - len(prefix), 200)
    units: list[tuple[str, bool]] = []  # (text, is_table)
    for block in _blocks(section.text):
        is_table = block.lstrip().startswith("|")
        if len(block) <= budget:
            units.append((block, is_table))
        elif is_table:
            units.extend((p, True) for p in _split_table(block, budget))
        else:
            units.extend((p, False) for p in _split_text(block, budget, min(overlap, budget // 4)))

    chunks: list[str] = []
    current: list[str] = []
    used = 0
    for text, is_table in units:
        extra = len(text) + 2
        if current and used + extra > budget:
            chunks.append("\n\n".join(current))
            # carry the last short block into the next chunk as overlap (never a table piece)
            tail = current[-1]
            current = [tail] if len(tail) <= overlap and not tail.lstrip().startswith("|") else []
            used = sum(len(t) + 2 for t in current)
        current.append(text)
        used += extra
    if current:
        chunks.append("\n\n".join(current))
    # A last chunk made only of the carried overlap would repeat the previous one.
    if len(chunks) > 1 and chunks[-1] in chunks[-2]:
        chunks.pop()
    return [prefix + c for c in chunks if c.strip()]
