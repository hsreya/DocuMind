"""Plain text and Markdown. Both record line numbers as their location."""

import re
from pathlib import Path

from markdown_it import MarkdownIt

from app.errors import ValidationFailed
from app.ingestion.models import (
    Block,
    BlockType,
    ExtractedDocument,
    ExtractionOptions,
    ExtractionWarning,
)
from app.ingestion.text import SectionTracker

_BOMS = [
    (b"\xef\xbb\xbf", "utf-8-sig"),
    (b"\xff\xfe\x00\x00", "utf-32"),
    (b"\x00\x00\xfe\xff", "utf-32"),
    (b"\xff\xfe", "utf-16"),
    (b"\xfe\xff", "utf-16"),
]


def decode_text(data: bytes) -> tuple[str, str]:
    """Decode bytes to text and return the encoding used."""
    for bom, encoding in _BOMS:
        if data.startswith(bom):
            try:
                return data.decode(encoding), encoding
            except UnicodeDecodeError as exc:
                raise ValidationFailed("undecodable_text", "The text is damaged.") from exc
    control = sum(data.count(byte) for byte in range(32) if byte not in b"\t\n\r\x0b\x0c\x1b")
    if b"\x00" in data or control > len(data) * 0.02:
        raise ValidationFailed("binary_content", "The file contains binary data, not text.")
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace"), "cp1252"


def _read(path: Path) -> tuple[list[str], ExtractedDocument]:
    text, encoding = decode_text(path.read_bytes())
    document = ExtractedDocument(blocks=[], metadata={"encoding": encoding})
    if encoding == "cp1252":
        document.warnings.append(
            ExtractionWarning(
                code="encoding_guessed",
                message="The text is not UTF-8. It was read as Windows-1252, so some "
                "characters may be wrong.",
            )
        )
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    document.metadata["line_count"] = len(lines)
    return lines, document


def extract_text(path: Path, options: ExtractionOptions) -> ExtractedDocument:
    """Split on blank lines. Plain text has no reliable headings, so none are inferred."""
    lines, document = _read(path)
    start: int | None = None
    for index, line in enumerate([*lines, ""]):
        if line.strip():
            start = index if start is None else start
        elif start is not None:
            document.blocks.append(
                Block(
                    type=BlockType.PARAGRAPH,
                    text="\n".join(part.rstrip() for part in lines[start:index]),
                    line_start=start + 1,
                    line_end=index,
                )
            )
            start = None
    return document


_BLOCK_TYPES = {
    "bullet_list_open": BlockType.LIST,
    "ordered_list_open": BlockType.LIST,
    "table_open": BlockType.TABLE,
    "fence": BlockType.CODE,
    "code_block": BlockType.CODE,
}


def extract_markdown(path: Path, options: ExtractionOptions) -> ExtractedDocument:
    """Use a real Markdown parser for the structure, and the raw source for the text."""
    lines, document = _read(path)
    body_start = _front_matter_end(lines, document)
    # Blank out front matter instead of cutting it, so line numbers stay correct.
    source = "\n".join([""] * body_start + lines[body_start:])
    tokens = MarkdownIt("commonmark").enable("table").parse(source)
    sections = SectionTracker()

    for position, token in enumerate(tokens):
        if token.level != 0 or token.map is None or token.nesting == -1 or token.type == "hr":
            continue
        first, last = token.map
        while last > first and not lines[last - 1].strip():
            last -= 1
        raw = "\n".join(line.rstrip() for line in lines[first:last]).strip("\n")
        if not raw.strip():
            continue
        block = Block(
            type=_BLOCK_TYPES.get(token.type, BlockType.PARAGRAPH),
            text=raw,
            line_start=first + 1,
            line_end=last,
        )
        if token.type == "heading_open":
            title = tokens[position + 1].content.strip()
            if not title:
                continue
            block.type = BlockType.HEADING
            block.text = title
            block.level = int(token.tag[1])
            sections.enter(block.level, title)
            document.title = document.title or title
        elif block.type is BlockType.TABLE:
            block.table_header = "\n".join(raw.split("\n")[:2])
        block.section_path = sections.path
        document.blocks.append(block)
    return document


def _front_matter_end(lines: list[str], document: ExtractedDocument) -> int:
    """Read simple `key: value` front matter. Returns the first line after it."""
    if not lines or lines[0].strip() != "---":
        return 0
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() in {"---", "..."}:
            for entry in lines[1:index]:
                match = re.match(r"(title|author):\s*(.+)", entry, re.IGNORECASE)
                if match:
                    setattr(document, match[1].lower(), match[2].strip().strip("\"'"))
            return index + 1
    return 0
