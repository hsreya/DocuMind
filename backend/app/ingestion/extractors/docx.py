"""Word documents.

python-docx skips content controls and tracked insertions when it lists paragraphs, which
silently loses text. This module walks the document body itself to keep them.

A .docx does not store page numbers (Word computes them when it draws the document), so
blocks carry their section and never a page.
"""

import re
from collections.abc import Iterator
from pathlib import Path

from docx import Document as open_docx
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml.ns import qn

from app.errors import ExtractionFailed
from app.ingestion.models import (
    Block,
    BlockType,
    ExtractedDocument,
    ExtractionOptions,
    ExtractionWarning,
)
from app.ingestion.text import SectionTracker, collapse_spaces, table_to_markdown

_WRAPPERS = {qn("w:sdt"), qn("w:sdtContent"), qn("w:ins"), qn("w:moveTo"), qn("w:customXml")}
# Deleted text, and the legacy copy that Word keeps beside each modern drawing.
_SKIPPED = {
    qn("w:del"),
    qn("w:moveFrom"),
    "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback",
}


def extract(path: Path, options: ExtractionOptions) -> ExtractedDocument:
    try:
        source = open_docx(str(path))
    except Exception as exc:  # python-docx raises many types for damaged files
        raise ExtractionFailed(
            "corrupted_file", "The Word file is damaged and could not be opened."
        ) from exc

    document = ExtractedDocument(blocks=[])
    # When a file has no properties, python-docx makes some up ("Word Document"). Skip those.
    if any(
        rel.reltype == RELATIONSHIP_TYPE.CORE_PROPERTIES
        for rel in source.part.package.rels.values()
    ):
        properties = source.core_properties
        document.title = collapse_spaces(properties.title or "") or None
        document.author = collapse_spaces(properties.author or "") or None
    headings, lists = _classify_styles(source)
    sections = SectionTracker()

    for element in _body_elements(source.element.body):
        if element.tag == qn("w:tbl"):
            rows = _table_rows(element)
            if not rows:
                continue
            text, header = table_to_markdown(rows)
            document.blocks.append(
                Block(
                    type=BlockType.TABLE,
                    text=text,
                    table_header=header,
                    section_path=sections.path,
                )
            )
            continue

        text = _paragraph_text(element)
        if not text:
            continue
        level, is_list = _paragraph_style(element, headings, lists)
        if level is not None:
            title = collapse_spaces(text.replace("\n", " "))
            sections.enter(level, title)
            block = Block(type=BlockType.HEADING, text=title, level=level)
            document.title = document.title or title
        elif is_list:
            block = Block(type=BlockType.LIST, text=f"- {text}")
        else:
            block = Block(type=BlockType.PARAGRAPH, text=text)
        block.section_path = sections.path
        document.blocks.append(block)

    if _has_footnotes(source):
        document.warnings.append(
            ExtractionWarning(
                code="footnotes_not_extracted",
                message="This document has footnotes or endnotes. Their text is not searchable.",
            )
        )
    return document


def _body_elements(parent) -> Iterator:
    for child in parent.iterchildren():
        if child.tag in {qn("w:p"), qn("w:tbl")}:
            yield child
        elif child.tag in _WRAPPERS:
            yield from _body_elements(child)


def _paragraph_text(element) -> str:
    parts: list[str] = []

    def walk(node) -> None:
        for child in node.iterchildren():
            if child.tag in _SKIPPED:
                continue
            if child.tag == qn("w:t"):
                parts.append(child.text or "")
            elif child.tag == qn("w:tab"):
                parts.append(" ")
            elif child.tag in {qn("w:br"), qn("w:cr")}:
                parts.append("\n")
            elif child.tag == qn("w:noBreakHyphen"):
                parts.append("-")
            elif child.tag not in {qn("w:pPr"), qn("w:rPr")}:
                walk(child)
                if child.tag == qn("w:p"):  # a paragraph inside a text box
                    parts.append("\n")

    walk(element)
    lines = (collapse_spaces(line) for line in "".join(parts).split("\n"))
    return "\n".join(line for line in lines if line)


def _table_rows(table) -> list[list[str]]:
    """Read rows in order. A merged cell keeps its text once, in its first position."""
    rows: list[list[str]] = []
    for row in _descend(table, qn("w:tr")):
        cells: list[str] = []
        for cell in _descend(row, qn("w:tc")):
            properties = cell.find(qn("w:tcPr"))
            span, continues = 1, False
            if properties is not None:
                grid_span = properties.find(qn("w:gridSpan"))
                if grid_span is not None:
                    span = min(max(int(grid_span.get(qn("w:val"), "1")), 1), 63)
                merge = properties.find(qn("w:vMerge"))
                continues = merge is not None and merge.get(qn("w:val")) != "restart"
            cells.append("" if continues else _cell_text(cell))
            cells.extend([""] * (span - 1))
        if any(cells):
            rows.append(cells)
    return rows


def _descend(parent, tag: str) -> Iterator:
    for child in parent.iterchildren():
        if child.tag == tag:
            yield child
        elif child.tag in _WRAPPERS:
            yield from _descend(child, tag)


def _cell_text(cell) -> str:
    parts = []
    for element in _body_elements(cell):
        if element.tag == qn("w:tbl"):
            parts.extend(" / ".join(filter(None, row)) for row in _table_rows(element))
        else:
            parts.append(_paragraph_text(element))
    return "; ".join(part.replace("\n", " ") for part in parts if part)


def _classify_styles(source) -> tuple[dict[str, int], set[str]]:
    """Map style ids to heading levels, following the "based on" chain of custom styles."""
    headings: dict[str, int] = {}
    lists: set[str] = set()
    for style in source.styles:
        current, hops = style, 0
        while current is not None and hops < 10:
            name = (current.name or "").lower()
            match = re.fullmatch(r"heading (\d)", name)
            if match or name == "title":
                headings[style.style_id] = int(match[1]) if match else 1
                break
            if name.startswith("list") and name != "list paragraph":
                lists.add(style.style_id)
                break
            current, hops = getattr(current, "base_style", None), hops + 1
    return headings, lists


def _paragraph_style(element, headings, lists) -> tuple[int | None, bool]:
    properties = element.find(qn("w:pPr"))
    if properties is None:
        return None, False
    style_node = properties.find(qn("w:pStyle"))
    style = style_node.get(qn("w:val")) if style_node is not None else None
    level = headings.get(style)
    outline = properties.find(qn("w:outlineLvl"))
    if level is None and outline is not None:
        value = int(outline.get(qn("w:val"), "9"))
        level = value + 1 if value < 9 else None  # 9 means body text
    return level, style in lists or properties.find(qn("w:numPr")) is not None


def _has_footnotes(source) -> bool:
    body = source.element.body
    return any(
        next(body.iter(qn(tag)), None) is not None
        for tag in ("w:footnoteReference", "w:endnoteReference")
    )
