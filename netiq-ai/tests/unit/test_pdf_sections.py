"""PDF cleaning for ingestion: header/footer removal, front-matter pages skipped, section of every piece."""
import pymupdf

from app.knowledge.pdf_sections import iter_sections, parse_heading, skipped_pages, split_sections


def test_parse_heading_splits_number_and_title():
    assert parse_heading("4.1.2.2  How to use it") == ("4.1.2.2", "How to use it")
    assert parse_heading("Executive Summary") == (None, "Executive Summary")


def test_front_matter_pages_are_skipped_until_the_next_entry_starts():
    toc = [(1, "Document Control", 2), (1, "Table of Contents", 4), (1, "Executive Summary", 9), (1, "1 Objective", 12)]
    assert skipped_pages(toc, ["Document Control", "Table of Contents"]) == {2, 3, 4, 5, 6, 7, 8}


def test_a_front_matter_entry_sharing_its_page_with_content_skips_nothing():
    assert skipped_pages([(1, "Table of Contents", 4), (1, "1 Intro", 4)], ["Table of Contents"]) == set()


def test_page_text_is_split_where_each_heading_starts():
    text = "end of login\n4.1.2  Alarms\nalarm text\n4.1.3  Reports\nreport text"
    assert split_sections(text, ["4.1.2  Alarms", "4.1.3  Reports"], current="4.1.1  Login") == [
        ("4.1.1  Login", "end of login"),
        ("4.1.2  Alarms", "4.1.2  Alarms\nalarm text"),
        ("4.1.3  Reports", "4.1.3  Reports\nreport text"),
    ]


def test_a_heading_wrapped_over_two_lines_is_still_found():
    title = "9.10.6.4 MW Node Identification — VLAN Probability Match"
    text = "before\n9.10.6.4 MW Node Identification — VLAN\nProbability Match\nbody"
    assert [s for s, _ in split_sections(text, [title], current="9.10.6.3 Wireline")] == ["9.10.6.3 Wireline", title]


def test_a_page_without_headings_stays_in_the_current_section():
    assert split_sections("more login text", [], current="1.1 Login") == [("1.1 Login", "more login text")]


def _pdf(pages, toc):
    doc = pymupdf.open()
    for lines in pages:
        doc.new_page().insert_text((72, 72), "\n".join(lines))
    doc.set_toc(toc)
    return doc


def test_iter_sections_drops_headers_footers_and_contents_pages_and_tracks_sections():
    header = "ACME Solution Document | v3.3 | Confidential"
    pages = [
        [header, "Table of Contents", "1 Intro .......... 2", "Page 1 of 4"],
        [header, "1 Intro", "intro text", "1.1 Login", "login text", "Page 2 of 4"],
        [header, "more login text", "Page 3 of 4"],
        [header, "2 Reports", "report text", "Page 4 of 4"],
    ]
    toc = [[1, "Table of Contents", 1], [1, "1 Intro", 2], [2, "1.1 Login", 2], [1, "2 Reports", 4]]
    with _pdf(pages, toc) as doc:
        got = [(page, section, " ".join(text.split())) for page, section, text in iter_sections(doc, ["Table of Contents"])]
    assert got == [
        (2, "1 Intro", "1 Intro intro text"),
        (2, "1.1 Login", "1.1 Login login text"),
        (3, "1.1 Login", "more login text"),
        (4, "2 Reports", "2 Reports report text"),
    ]


def test_a_heading_with_no_text_before_the_next_heading_is_not_a_piece():
    pages = [["9 Module-Wise System Design", "9.1 Ingestion", "ingestion text"],
             ["9.2 Stitching"], ["stitching text"]]
    toc = [[1, "9 Module-Wise System Design", 1], [2, "9.1 Ingestion", 1], [2, "9.2 Stitching", 2]]
    with _pdf(pages, toc) as doc:
        got = [(page, section) for page, section, _ in iter_sections(doc, [], min_share=1.1)]
    assert got == [(1, "9.1 Ingestion"), (3, "9.2 Stitching")]
