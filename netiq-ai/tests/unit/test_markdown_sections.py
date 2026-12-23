"""Markdown knowledge files: sections from headings, chunks that keep tables and their section path."""
from pathlib import Path

from app.knowledge.markdown_sections import chunk_section, iter_sections
from app.knowledge.vector_store import _markdown_records

DOC = """# Executive Summary

NETIQ audits telecom inventory.

# 4 Core Features

Intro to core features.

## 4.3 Network Health Scorecard

The scorecard has three tabs.

### 4.3.2.1 Missing Field Detector

#### Columns

Circle, Entity ID, Site ID.

## 4.4 Repository

Repository text.
"""


def test_sections_follow_numbered_and_top_level_headings_only():
    secs = list(iter_sections(DOC))
    assert [(s.number, s.title) for s in secs] == [
        (None, "Executive Summary"), ("4", "Core Features"), ("4.3", "Network Health Scorecard"),
        ("4.3.2.1", "Missing Field Detector"), ("4.4", "Repository")]
    # an unnumbered sub-heading stays inside the section as a plain line
    assert "Columns" in secs[3].text and "Circle, Entity ID, Site ID." in secs[3].text


def test_section_path_lists_the_headings_above_it():
    secs = {s.number: s for s in iter_sections(DOC)}
    assert secs["4.3.2.1"].path == "4 Core Features > 4.3 Network Health Scorecard > 4.3.2.1 Missing Field Detector"
    assert secs["4.4"].path == "4 Core Features > 4.4 Repository"


def test_headings_inside_code_fences_are_text():
    secs = list(iter_sections("# 1 A\n\n```\n# 2 not a heading\n```\n"))
    assert [s.number for s in secs] == ["1"]


def test_every_chunk_starts_with_its_section_path():
    sec = [s for s in iter_sections(DOC) if s.number == "4.4"][0]
    assert chunk_section(sec, 1100, 180) == ["Section: 4 Core Features > 4.4 Repository\nRepository text."]


def test_a_long_table_is_cut_between_rows_and_every_piece_keeps_the_header():
    rows = "\n".join(f"|**Field{i}**|Description of field number {i} with some words|Yes|" for i in range(60))
    table = "|**Field**|**Description**|**Mandatory**|\n|---|---|---|\n" + rows
    sec = list(iter_sections(f"# 5 Tables\n\n{table}\n"))[0]
    chunks = chunk_section(sec, 600, 100)
    assert len(chunks) > 1
    for c in chunks:
        assert c.startswith("Section: 5 Tables\n|**Field**|**Description**|**Mandatory**|\n|---|---|---|")
        assert all(line.startswith("|") for line in c.splitlines()[1:])
    assert sum(c.count("Description of field number") for c in chunks) == 60  # no row lost or repeated


def test_a_long_paragraph_is_cut_at_word_boundaries_with_overlap():
    text = " ".join(f"word{i}" for i in range(400))
    sec = list(iter_sections(f"# 6 Long\n\n{text}\n"))[0]
    chunks = chunk_section(sec, 500, 80)
    assert len(chunks) > 2 and all(len(c) <= 520 for c in chunks)
    assert "word0" in chunks[0] and "word399" in chunks[-1]


def test_records_carry_section_metadata_and_no_page(tmp_path: Path):
    f = tmp_path / "NETIQ_User_Manual_Knowledge_Base.md"
    f.write_text(DOC, encoding="utf-8")
    records = _markdown_records(f, 1100, 180)
    by_section = {m.get("section"): m for _, _, m in records}
    meta = by_section["4.3.2.1"]
    assert meta["source_file"] == f.name and meta["section_title"] == "Missing Field Detector"
    assert "page" not in meta and meta["chunk"] == 1
    assert meta["section_path"].endswith("4.3.2.1 Missing Field Detector")
    assert len({r[0] for r in records}) == len(records)  # chunk ids are unique


def test_re_reading_an_unchanged_file_gives_the_same_chunk_ids(tmp_path: Path):
    f = tmp_path / "doc.md"
    f.write_text(DOC, encoding="utf-8")
    assert [r[0] for r in _markdown_records(f, 1100, 180)] == [r[0] for r in _markdown_records(f, 1100, 180)]


GUIDE = Path(__file__).resolve().parents[2] / "data" / "knowledge" / "NETIQ_MW_UBR_Reports_Guide_Knowledge_Base.md"


def test_the_mw_ubr_reports_guide_is_indexed_with_one_section_per_report():
    """The NETIQ team's MW/UBR reports guide (22 Dec): what each of its 16 reports and their columns mean."""
    from app.knowledge.vector_store import _paths

    assert GUIDE in _paths()[1]  # listed in configs/models.yaml
    records = _markdown_records(GUIDE, 1100, 180)
    reports = {m["section_title"] for _, _, m in records if m.get("section", "").count(".") == 2 or m.get("section") == "2.5"}
    assert len(reports) == 16 and {"MW Node Report", "UBR Link Inventory Report"} <= reports
    node = [text for _, text, m in records if m.get("section") == "2.1.1"]
    assert any("NODE CATEGORY" in t and "MW for microwave or UBR" in t for t in node)
    link = [text for _, text, m in records if m.get("section") == "2.4.1"]
    assert len(link) > 1 and all("MW Link Inventory Report" in t for t in link)  # each piece of the table names its report
    assert not any("Prepared by" in text for _, text, _ in records)
