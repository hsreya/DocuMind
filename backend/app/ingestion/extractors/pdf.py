"""PDF extraction with page numbers, headings, tables and optional OCR.

PyMuPDF is not thread-safe, so this module must only run inside the extraction process
started by `app.ingestion.runner`.
"""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from app.errors import ExtractionFailed
from app.ingestion.models import (
    Block,
    BlockType,
    ExtractedDocument,
    ExtractionOptions,
    ExtractionWarning,
)
from app.ingestion.text import (
    SectionTracker,
    collapse_spaces,
    join_wrapped_lines,
    table_to_markdown,
)

# Splitting ligatures lets a search for "office" find a word drawn with an "ffi" glyph.
_TEXT_FLAGS = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_LIGATURES
_TEXT_FLAGS &= ~pymupdf.TEXT_PRESERVE_IMAGES

_SCANNED_MAX_CHARS = 30
_SCANNED_MIN_IMAGE_COVERAGE = 0.5
_MARGIN = 0.1  # share of the page height searched for running headers and footers
_MAX_HEADING_LEVELS = 4
_BULLET = re.compile(r"^([•◦▪‣●○■–]|\(?\d{1,2}[.)]|\(?[a-z][.)])\s+")

_CAPTION = re.compile(r"^(fig(ure|\.)?|table|chart|listing)\s*\d", re.IGNORECASE)


@dataclass
class _Line:
    text: str
    size: float
    bold: bool
    bbox: pymupdf.Rect


@dataclass
class _Item:
    """A paragraph or a table, before headings are recognised."""

    lines: list[_Line] = field(default_factory=list)
    table: list[list[str]] | None = None


@dataclass
class _Page:
    number: int
    height: float
    items: list[_Item]
    ocr: bool = False


def extract(path: Path, options: ExtractionOptions) -> ExtractedDocument:
    try:
        pdf = pymupdf.open(path, filetype="pdf")
    except Exception as exc:
        raise ExtractionFailed(
            "corrupted_file", "The PDF is damaged and could not be opened."
        ) from exc
    with pdf:
        if pdf.needs_pass:
            raise ExtractionFailed(
                "password_protected", "The PDF needs a password. Remove it and upload again."
            )
        if pdf.page_count == 0:
            raise ExtractionFailed("corrupted_file", "The PDF has no readable pages.")
        if pdf.page_count > options.max_pages:
            raise ExtractionFailed(
                "too_many_pages",
                f"The PDF has {pdf.page_count} pages. The limit is {options.max_pages}.",
            )
        return _extract_open(pdf, options)


def _extract_open(pdf: pymupdf.Document, options: ExtractionOptions) -> ExtractedDocument:
    pages: list[_Page] = []
    scanned: list[int] = []
    failed: list[int] = []

    for index in range(pdf.page_count):
        number = index + 1
        try:
            page = pdf[index]
            if _is_scanned(page):
                scanned.append(number)
                if options.ocr_enabled:
                    pages.append(_ocr_page(page, number, options))
                continue
            pages.append(_Page(number, page.rect.height, _page_items(page)))
        except ExtractionFailed:
            raise
        except Exception:  # one damaged page must not lose the rest of the document
            failed.append(number)

    info = pdf.metadata or {}
    document = ExtractedDocument(
        blocks=[],
        page_count=pdf.page_count,
        title=collapse_spaces(info.get("title") or "") or None,
        author=collapse_spaces(info.get("author") or "") or None,
        metadata={"scanned_pages": scanned, "ocr_applied": options.ocr_enabled and bool(scanned)},
    )
    if len(failed) == pdf.page_count:
        raise ExtractionFailed("corrupted_file", "No page of the PDF could be read.")
    if scanned and not options.ocr_enabled:
        if len(scanned) + len(failed) == pdf.page_count:
            raise ExtractionFailed(
                "ocr_required",
                "This PDF contains only scanned images. Turn on OCR and reprocess it.",
            )
        document.warnings.append(
            ExtractionWarning(
                code="scanned_pages_skipped",
                message="Some pages are scanned images and were not read, because OCR is off.",
                pages=scanned,
            )
        )
    if failed:
        document.warnings.append(
            ExtractionWarning(
                code="unreadable_pages", message="Some pages could not be read.", pages=failed
            )
        )

    removed = _remove_running_lines(pages)
    if removed:
        document.metadata["removed_headers_footers"] = removed
    document.blocks = _build_blocks(pages)
    return document


def _is_scanned(page: pymupdf.Page) -> bool:
    if len(page.get_text("text").strip()) >= _SCANNED_MAX_CHARS:
        return False
    area = abs(page.rect)
    covered = sum(abs(pymupdf.Rect(i["bbox"]) & page.rect) for i in page.get_image_info())
    return area > 0 and covered / area >= _SCANNED_MIN_IMAGE_COVERAGE


def _ocr_page(page: pymupdf.Page, number: int, options: ExtractionOptions) -> _Page:
    try:
        textpage = page.get_textpage_ocr(
            flags=_TEXT_FLAGS,
            language=options.ocr_language,
            dpi=options.ocr_dpi,
            full=True,
            tessdata=options.tessdata_dir,
        )
    except Exception as exc:
        raise ExtractionFailed(
            "ocr_failed",
            "OCR could not run. Check that Tesseract and its language data are installed.",
        ) from exc
    content = page.get_text("dict", textpage=textpage, flags=_TEXT_FLAGS)
    return _Page(number, page.rect.height, _text_items(content), ocr=True)


def _page_items(page: pymupdf.Page) -> list[_Item]:
    tables: list[tuple[pymupdf.Rect, list[list[str]]]] = []
    for table in page.find_tables().tables:
        rows = [[cell or "" for cell in row] for row in table.extract()]
        rows = [row for row in rows if any(cell.strip() for cell in row)]
        if _is_real_table(rows):
            split = [part for row in rows for part in _split_stacked_row(row)]
            tables.append((pymupdf.Rect(table.bbox), split))
    return _text_items(page.get_text("dict", flags=_TEXT_FLAGS), tables)


def _is_real_table(rows: list[list[str]]) -> bool:
    """Reject layouts that only look like tables. Their text is then read as paragraphs."""
    if len(rows) < 2 or len(rows[0]) < 2:
        return False
    cells = [cell.strip() for row in rows for cell in row]
    if sum(map(bool, cells)) < len(cells) / 2:
        return False
    # Two rows with a long passage are usually a text column beside a small table.
    return len(rows) > 2 or max(map(len, cells)) <= 200


def _split_stacked_row(row: list[str]) -> list[list[str]]:
    """Undo rows merged into one because the table has no line between them.

    Only done when every cell has the same number of lines and there are at least three,
    because two lines in each cell are more likely to be wrapped text.
    """
    lines = [cell.strip().split("\n") for cell in row]
    count = len(lines[0])
    if count < 3 or any(len(cell) != count for cell in lines):
        return [row]
    return [list(part) for part in zip(*lines, strict=True)]


def _text_items(content: dict, tables=()) -> list[_Item]:
    """Keep the PDF's own reading order, and put each table where its text was."""
    items: list[_Item] = []
    placed: set[int] = set()
    for raw_block in content["blocks"]:
        current = _Item()
        for raw_line in raw_block.get("lines", []):
            line = _make_line(raw_line)
            if line is None:
                continue
            centre = (line.bbox.tl + line.bbox.br) / 2
            inside = next((i for i, (box, _) in enumerate(tables) if centre in box), None)
            if inside is None:
                current.lines.append(line)
                continue
            if current.lines:
                items.append(current)
                current = _Item()
            if inside not in placed:
                placed.add(inside)
                items.append(_Item(table=tables[inside][1]))
        if current.lines:
            items.append(current)
    return items


def _make_line(raw: dict) -> _Line | None:
    spans = [span for span in raw["spans"] if span["text"].strip()]
    if not spans:
        return None
    weights: Counter[float] = Counter()
    bold = total = 0
    for span in spans:
        length = len(span["text"].strip())
        weights[round(span["size"] * 2) / 2] += length
        total += length
        if span["flags"] & pymupdf.TEXT_FONT_BOLD or "bold" in span["font"].lower():
            bold += length
    return _Line(
        text=re.sub(r"\s+", " ", "".join(span["text"] for span in raw["spans"])).strip(),
        size=weights.most_common(1)[0][0],
        bold=bold / total > 0.95,
        bbox=pymupdf.Rect(raw["bbox"]),
    )


def _remove_running_lines(pages: list[_Page]) -> list[str]:
    """Drop headers and footers: near-identical margin lines on most pages.

    Digits are ignored in the comparison, so "Page 3 of 10" matches "Page 4 of 10".
    """
    if len(pages) < 3:
        return []

    def key(page: _Page, line: _Line) -> tuple[str, str] | None:
        if line.bbox.y1 <= page.height * _MARGIN:
            zone = "top"
        elif line.bbox.y0 >= page.height * (1 - _MARGIN):
            zone = "bottom"
        else:
            return None
        return zone, re.sub(r"\d+", "#", line.text.lower())

    seen: dict[tuple[str, str], set[int]] = defaultdict(set)
    for page in pages:
        for item in page.items:
            for line in item.lines:
                if found := key(page, line):
                    seen[found].add(page.number)
    # Under half the pages, because books often alternate headers between left and right pages.
    needed = max(3, len(pages) * 0.4)
    running = {found for found, numbers in seen.items() if len(numbers) >= needed}
    if not running:
        return []
    for page in pages:
        for item in page.items:
            item.lines = [line for line in item.lines if key(page, line) not in running]
        page.items = [item for item in page.items if item.lines or item.table]
    return sorted({text for _, text in running})


def _build_blocks(pages: list[_Page]) -> list[Block]:
    sizes: Counter[float] = Counter()
    for page in pages:
        for item in page.items:
            for line in item.lines:
                sizes[line.size] += len(line.text)
    body_size = sizes.most_common(1)[0][0] if sizes else 0.0
    # OCR sizes are noisy estimates, so OCR pages never contribute headings.
    heading_sizes = sorted(
        {
            item.lines[0].size
            for page in pages
            if not page.ocr
            for item in page.items
            if item.lines and _is_larger_heading(item.lines, body_size)
        },
        reverse=True,
    )

    sections = SectionTracker()
    blocks: list[Block] = []
    for page in pages:
        for item in _join_split_headings(page.items, body_size):
            if item.table is not None:
                text, header = table_to_markdown(item.table)
                blocks.append(
                    Block(
                        type=BlockType.TABLE,
                        text=text,
                        table_header=header,
                        page_number=page.number,
                        section_path=sections.path,
                        ocr=page.ocr,
                    )
                )
                continue
            for type_, level, text in _classify(item.lines, body_size, heading_sizes, page.ocr):
                if level is not None:
                    sections.enter(level, text)
                blocks.append(
                    Block(
                        type=type_,
                        text=text,
                        level=level,
                        page_number=page.number,
                        section_path=sections.path,
                        ocr=page.ocr,
                    )
                )
    return blocks


def _is_short(lines: list[_Line]) -> bool:
    text = " ".join(line.text for line in lines)
    return (
        len(lines) <= 3
        and len(text) <= 150
        and sum(char.isalpha() for char in text) >= 2
        and not text.endswith((".", ",", ";"))
        and not _CAPTION.match(text)
    )


def _is_larger_heading(lines: list[_Line], body_size: float) -> bool:
    return _is_short(lines) and all(line.size >= body_size * 1.12 for line in lines)


def _is_bold_heading(lines: list[_Line], body_size: float) -> bool:
    # Bold text smaller than the body is a label in a figure, not a heading.
    return _is_short(lines) and all(line.bold and line.size >= body_size * 0.95 for line in lines)


def _join_split_headings(items: list[_Item], body_size: float) -> list[_Item]:
    """Rejoin a large title whose wrapped lines the PDF stores as separate blocks."""
    joined: list[_Item] = []
    for item in items:
        previous = joined[-1].lines if joined else []
        if (
            previous
            and item.lines
            and previous[-1].size == item.lines[0].size
            and _is_larger_heading(previous + item.lines, body_size)
            and 0.5 <= (item.lines[0].bbox.y0 - previous[-1].bbox.y0) / item.lines[0].size <= 1.6
        ):
            previous.extend(item.lines)
        else:
            joined.append(item)
    return joined


def _classify(
    lines: list[_Line], body_size: float, heading_sizes: list[float], ocr: bool
) -> list[tuple[BlockType, int | None, str]]:
    """Split one visual block into headings, list items and paragraphs."""
    result: list[tuple[BlockType, int | None, str]] = []
    group: list[_Line] = []

    def flush() -> None:
        if not group:
            return
        text = join_wrapped_lines([line.text for line in group])
        if not ocr and _is_larger_heading(group, body_size):
            rank = sum(size > group[0].size for size in heading_sizes) + 1
            level = min(rank, _MAX_HEADING_LEVELS)
            result.append((BlockType.HEADING, level, text))
        elif not ocr and _is_bold_heading(group, body_size):
            level = min(len(heading_sizes) + 1, _MAX_HEADING_LEVELS)
            result.append((BlockType.HEADING, level, text))
        elif _BULLET.match(text):
            result.append((BlockType.LIST, None, text))
        else:
            result.append((BlockType.PARAGRAPH, None, text))
        group.clear()

    for line in lines:
        if group:
            previous = group[-1]
            style_changed = previous.size != line.size or previous.bold != line.bold
            # Inside a paragraph, a bold or resized word is emphasis. Only a change that
            # starts or ends a heading-like line splits the block.
            heading_edge = max(previous.size, line.size) >= body_size * 1.12 or (
                previous.bold != line.bold and _is_short(group) and len(group) == 1
            )
            if (style_changed and heading_edge) or _BULLET.match(line.text):
                flush()
        group.append(line)
    flush()
    return [(type_, level, text) for type_, level, text in result if text]
