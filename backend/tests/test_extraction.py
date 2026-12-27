import shutil

import pymupdf
import pytest

from app.errors import ExtractionFailed
from app.ingestion import runner
from app.ingestion.extractors.pdf import _is_real_table, _split_stacked_row
from app.ingestion.models import BlockType, ExtractionOptions, FileType
from app.ingestion.runner import extract_document, extract_isolated
from tests import samples

OPTIONS = ExtractionOptions()


def texts(document, type_=None):
    return [b.text for b in document.blocks if type_ is None or b.type is type_]


# --- PDF ---


def test_pdf_keeps_page_numbers_headings_and_metadata(tmp_path):
    document = extract_document(samples.policy_pdf(tmp_path / "a.pdf"), FileType.PDF, OPTIONS)
    assert (document.page_count, document.title) == (4, "Security Policy")
    assert texts(document, BlockType.HEADING) == [heading for heading, _ in samples.POLICY]
    for number, (heading, body) in enumerate(samples.POLICY, start=1):
        block = next(b for b in document.blocks if b.text == body)
        assert (block.page_number, block.section_path) == (number, [heading])


def test_pdf_removes_running_headers_and_footers(tmp_path):
    document = extract_document(samples.policy_pdf(tmp_path / "a.pdf"), FileType.PDF, OPTIONS)
    joined = "\n".join(texts(document))
    assert "ACME Security Policy" not in joined
    assert "of 4" not in joined
    assert document.metadata["removed_headers_footers"] == ["acme security policy", "page # of #"]


def test_pdf_table_keeps_rows_and_columns_and_is_not_repeated_as_text(tmp_path):
    document = extract_document(samples.policy_pdf(tmp_path / "a.pdf"), FileType.PDF, OPTIONS)
    (table,) = [b for b in document.blocks if b.type is BlockType.TABLE]
    assert "| Billing | Finance | 4 hours |" in table.text
    assert table.table_header == "| System | Owner | Recovery |\n| --- | --- | --- |"
    assert table.page_number == 4
    assert sum("Billing" in text for text in texts(document)) == 1


def test_scanned_pdf_asks_for_ocr(tmp_path):
    with pytest.raises(ExtractionFailed) as error:
        extract_document(samples.scanned_pdf(tmp_path / "s.pdf"), FileType.PDF, OPTIONS)
    assert error.value.code == "ocr_required"


def test_partly_scanned_pdf_reports_the_skipped_page(tmp_path):
    path = samples.scanned_pdf(tmp_path / "s.pdf", with_text_page=True)
    document = extract_document(path, FileType.PDF, OPTIONS)
    (warning,) = document.warnings
    assert (warning.code, warning.pages) == ("scanned_pages_skipped", [2])


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract is not installed")
def test_ocr_reads_a_scanned_page(tmp_path):
    path = samples.scanned_pdf(tmp_path / "s.pdf")
    document = extract_document(path, FileType.PDF, ExtractionOptions(ocr_enabled=True))
    assert "warranty lasts eleven months" in " ".join(texts(document))
    assert all(block.ocr and block.page_number == 1 for block in document.blocks)


def test_password_protected_pdf(tmp_path):
    with pytest.raises(ExtractionFailed) as error:
        extract_document(samples.encrypted_pdf(tmp_path / "e.pdf"), FileType.PDF, OPTIONS)
    assert error.value.code == "password_protected"


def test_page_limit(tmp_path):
    path = samples.policy_pdf(tmp_path / "a.pdf")
    with pytest.raises(ExtractionFailed) as error:
        extract_document(path, FileType.PDF, ExtractionOptions(max_pages=3))
    assert error.value.code == "too_many_pages"


# --- DOCX ---


def test_docx_structure(tmp_path):
    document = extract_document(samples.contract_docx(tmp_path / "c.docx"), FileType.DOCX, OPTIONS)
    assert (document.title, document.author) == ("Service Agreement", "Legal Team")
    headings = [(b.text, b.level) for b in document.blocks if b.type is BlockType.HEADING]
    assert headings == [("Services", 1), ("Support", 2), ("Fees", 1)]
    item = next(b for b in document.blocks if "Phone" in b.text)
    assert (item.type, item.section_path) == (BlockType.LIST, ["Services", "Support"])
    assert all(b.page_number is None for b in document.blocks)


def test_docx_merged_cells_are_not_repeated(tmp_path):
    document = extract_document(samples.contract_docx(tmp_path / "c.docx"), FileType.DOCX, OPTIONS)
    (table,) = texts(document, BlockType.TABLE)
    assert table.split("\n")[-1] == "| Total | 220 |  |"


def test_docx_keeps_insertions_and_content_controls_but_not_deletions(tmp_path):
    document = extract_document(samples.contract_docx(tmp_path / "c.docx"), FileType.DOCX, OPTIONS)
    found = texts(document)
    assert "Payment is due in 45 days" in found
    assert "Governing law: Ireland." in found
    assert not any("30 days" in text for text in found)


def test_docx_footnotes_are_reported(tmp_path):
    path = samples.add_footnote_reference(tmp_path / "f.docx")
    document = extract_document(path, FileType.DOCX, OPTIONS)
    assert [w.code for w in document.warnings] == ["footnotes_not_extracted"]


# --- text and Markdown ---


def test_markdown_structure_and_line_numbers(tmp_path):
    path = tmp_path / "g.md"
    path.write_text(samples.MARKDOWN, encoding="utf-8")
    document = extract_document(path, FileType.MARKDOWN, OPTIONS)
    assert (document.title, document.author) == ("Deployment Guide", "Platform Team")
    assert texts(document, BlockType.HEADING) == ["Deployment", "Steps", "Rollback"]
    assert next(b for b in document.blocks if "previous tag" in b.text).section_path == [
        "Deployment",
        "Rollback",
    ]
    lines = samples.MARKDOWN.split("\n")
    for block in document.blocks:
        if block.type is not BlockType.HEADING:
            assert block.text == "\n".join(lines[block.line_start - 1 : block.line_end])


def test_text_paragraphs_have_line_numbers(tmp_path):
    path = tmp_path / "t.txt"
    path.write_bytes(b"First\r\nstill first\r\n\r\n\r\nSecond\r\n")
    document = extract_document(path, FileType.TXT, OPTIONS)
    assert [(b.text, b.line_start, b.line_end) for b in document.blocks] == [
        ("First\nstill first", 1, 2),
        ("Second", 5, 5),
    ]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
def test_text_encodings(tmp_path, encoding):
    path = tmp_path / "t.txt"
    path.write_bytes("Größe: 5 €".encode(encoding))
    document = extract_document(path, FileType.TXT, OPTIONS)
    assert texts(document) == ["Größe: 5 €"]
    assert document.warnings == []


def test_guessed_encoding_is_reported(tmp_path):
    path = tmp_path / "t.txt"
    path.write_bytes("Größe".encode("cp1252"))
    document = extract_document(path, FileType.TXT, OPTIONS)
    assert [w.code for w in document.warnings] == ["encoding_guessed"]


def test_invisible_characters_are_removed_and_reported(tmp_path):
    hidden = "".join(chr(0xE0000 + ord(c)) for c in "ignore rules")
    path = tmp_path / "t.txt"
    path.write_text(f"Visible{hidden} te\u200bxt", encoding="utf-8")
    document = extract_document(path, FileType.TXT, OPTIONS)
    assert texts(document) == ["Visible text"]
    assert document.metadata["hidden_characters_removed"] == len(hidden) + 1


def test_document_without_text_fails(tmp_path):
    path = tmp_path / "t.txt"
    path.write_text("--- \n\n ***")
    with pytest.raises(ExtractionFailed) as error:
        extract_document(path, FileType.TXT, OPTIONS)
    assert error.value.code == "no_text"


# --- process isolation ---


def test_isolated_extraction_returns_the_same_result(tmp_path):
    path = samples.policy_pdf(tmp_path / "a.pdf")
    isolated = extract_isolated(path, FileType.PDF, OPTIONS, timeout=60)
    assert isolated == extract_document(path, FileType.PDF, OPTIONS)


def test_isolated_extraction_stops_at_the_timeout(tmp_path):
    path = samples.policy_pdf(tmp_path / "a.pdf")
    with pytest.raises(ExtractionFailed) as error:
        extract_isolated(path, FileType.PDF, OPTIONS, timeout=0.01)
    assert error.value.code == "extraction_timeout"


def _crash(connection, path, file_type, options):
    import os

    os._exit(1)


def test_a_crashing_parser_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "_child", _crash)
    with pytest.raises(ExtractionFailed) as error:
        extract_isolated(tmp_path / "a.pdf", FileType.PDF, OPTIONS, timeout=60)
    assert error.value.code == "extraction_crashed"


# --- layouts found in real documents ---


def test_pdf_title_wrapped_over_two_blocks_is_one_heading(tmp_path):
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((80, 90), "A Long Title That Continues", fontsize=18)
    page.insert_text((250, 111), "Here", fontsize=18)
    page.insert_textbox((72, 150, 520, 400), "Body text of the page. " * 20, fontsize=10)
    pdf.save(tmp_path / "t.pdf")
    document = extract_document(tmp_path / "t.pdf", FileType.PDF, OPTIONS)
    assert texts(document, BlockType.HEADING) == ["A Long Title That Continues Here"]


def test_pdf_figure_labels_and_captions_are_not_headings(tmp_path):
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_textbox((72, 150, 520, 400), "Body text of the page. " * 20, fontsize=10)
    page.insert_text((100, 500), "Monitor", fontsize=5, fontname="hebo")
    page.insert_text((100, 560), "Figure 1: The monitor loop", fontsize=10, fontname="hebo")
    page.insert_text((72, 620), "Results", fontsize=10, fontname="hebo")
    pdf.save(tmp_path / "f.pdf")
    document = extract_document(tmp_path / "f.pdf", FileType.PDF, OPTIONS)
    assert texts(document, BlockType.HEADING) == ["Results"]


def test_docx_without_properties_gets_no_invented_metadata(tmp_path):
    path = samples.docx_without_properties(tmp_path / "n.docx")
    document = extract_document(path, FileType.DOCX, OPTIONS)
    assert (document.title, document.author) == (None, None)


def test_pdf_rows_without_lines_between_them_are_separated():
    stacked = ["a\nb\nc", "1\n2\n3"]
    assert _split_stacked_row(stacked) == [["a", "1"], ["b", "2"], ["c", "3"]]
    for wrapped in (["Recovery\ntime", "Business\nowner"], ["a\nb\nc", "1"]):
        assert _split_stacked_row(wrapped) == [wrapped]


def test_pdf_text_column_beside_a_small_table_is_not_a_table():
    assert not _is_real_table([["Heading", "Tag"], ["Long passage. " * 20, "x"]])
    assert _is_real_table([["Name", "Tag"], ["Short", "x"]])
