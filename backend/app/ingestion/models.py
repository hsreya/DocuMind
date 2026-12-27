"""The format-independent result of extraction.

Every extractor produces an ordered list of blocks. A block is the smallest unit that
still knows where it came from, so page numbers and line numbers are recorded here once
and never guessed later.
"""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class FileType(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    TXT = "txt"
    MARKDOWN = "md"


class BlockType(StrEnum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST = "list"
    TABLE = "table"
    CODE = "code"


class Block(BaseModel):
    type: BlockType
    text: str
    level: int | None = None  # heading depth, 1 is the highest
    page_number: int | None = None  # only for formats that really have pages
    line_start: int | None = None
    line_end: int | None = None
    section_path: list[str] = Field(default_factory=list)
    table_header: str | None = None  # header rows, so a split table keeps its column names
    ocr: bool = False


class ExtractionWarning(BaseModel):
    code: str
    message: str
    pages: list[int] = Field(default_factory=list)


class ExtractedDocument(BaseModel):
    blocks: list[Block]
    page_count: int | None = None
    title: str | None = None
    author: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    warnings: list[ExtractionWarning] = Field(default_factory=list)


class ExtractionOptions(BaseModel):
    max_pages: int = 2000
    ocr_enabled: bool = False
    ocr_language: str = "eng"
    ocr_dpi: int = 300
    tessdata_dir: str | None = None
