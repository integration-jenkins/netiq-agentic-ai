"""Tables taken from the Word copy of each PDF: clean rows, the right section and the right PDF page."""
import zipfile

import pymupdf

from app.knowledge.docx_tables import DocxTable, iter_tables, table_chunks, table_page, table_records

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _p(text, style=None):
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{ppr}<w:r><w:t>{text}</w:t></w:r></w:p>"


def _tbl(rows):
    cells = lambda row: "".join(f"<w:tc>{_p(c)}</w:tc>" for c in row)
    return "<w:tbl>" + "".join(f"<w:tr>{cells(r)}</w:tr>" for r in rows) + "</w:tbl>"


def _docx(path, body):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{body}</w:body></w:document>")
    return path


LOGIN_TABLE = [["Element / Field", "Description", "Mandatory"],
               ["Username", "Registered user e-mail", "Yes"],
               ["Password", "Account password", "Yes"]]


def test_data_tables_come_with_the_heading_above_them_and_note_boxes_are_skipped(tmp_path):
    body = (_p("2.3  Login", "Heading2") + _p("intro text")
            + _tbl([["Result: you are signed in", ""], ["In practice: use SSO", ""]])  # a note box, not data
            + _p("2.3.1  Key elements on this screen", "Heading3")
            + _tbl(LOGIN_TABLE)
            + _tbl([["Only one row", "here"]]))
    tables = list(iter_tables(_docx(tmp_path / "um.docx", body)))
    assert tables == [DocxTable("2.3.1  Key elements on this screen", LOGIN_TABLE)]


def test_a_long_table_is_split_by_rows_and_every_part_repeats_the_header():
    rows = [["Field", "Meaning"]] + [[f"F{i}", "x" * 40] for i in range(1, 7)]
    parts = table_chunks(DocxTable("4.1  Fields", rows), max_chars=140)
    assert len(parts) > 1
    for part in parts:
        lines = part.splitlines()
        assert lines[:2] == ["4.1 Fields (table)", "Field | Meaning"]
    body_rows = [l for part in parts for l in part.splitlines()[2:]]
    assert body_rows == [f"F{i} | {'x' * 40}" for i in range(1, 7)]


def test_table_page_is_the_first_page_of_the_section_that_shows_the_header():
    pages = ["2.3 login intro", "more intro text", "element / field description mandatory username", "end"]
    assert table_page(pages, DocxTable("2.3.1  Key elements", LOGIN_TABLE), first=1, last=4) == 3
    assert table_page(pages, DocxTable("9  Other", [["Zeta", "Eta"], ["a", "b"]]), first=2, last=4) == 2


def test_table_records_carry_the_pdf_source_section_and_page(tmp_path):
    pdf = pymupdf.open()
    for lines in (["2.3  Login", "intro text"], ["2.3.1  Key elements on this screen", "Element / Field  Description"]):
        pdf.new_page().insert_text((72, 72), "\n".join(lines))
    pdf.set_toc([[1, "2.3  Login", 1], [2, "2.3.1  Key elements on this screen", 2]])
    docx = _docx(tmp_path / "um.docx", _p("2.3.1  Key elements on this screen", "Heading3") + _tbl(LOGIN_TABLE))
    base = {"source_file": "um.pdf", "document_title": "um", "doc_type": "NETIQ_OFFICIAL_DOCUMENTATION",
            "source_path": "data/knowledge/um.pdf"}
    [(chunk_id, text, meta)] = table_records(pdf, docx, base, max_chars=1100)
    pdf.close()
    assert text.splitlines()[1:] == ["Element / Field | Description | Mandatory",
                                     "Username | Registered user e-mail | Yes", "Password | Account password | Yes"]
    assert (meta["source_file"], meta["page"], meta["section"], meta["section_title"], meta["content_type"]) == (
        "um.pdf", 2, "2.3.1", "Key elements on this screen", "table")
    assert len(chunk_id) == 64
