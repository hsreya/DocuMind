"""Request and response bodies."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.chunking.models import ChunkingConfig, ChunkingStrategy
from app.ingestion.models import BlockType, ExtractionWarning, FileType
from app.models import DocumentStatus


class _FromRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = {}


class ErrorResponse(BaseModel):
    error: ErrorBody


class DocumentOut(_FromRow):
    id: str
    filename: str
    file_type: FileType
    mime_type: str
    size_bytes: int
    sha256: str
    status: DocumentStatus
    error_code: str | None
    error_message: str | None
    title: str | None
    author: str | None
    page_count: int | None
    char_count: int
    block_count: int
    chunk_count: int
    chunking: ChunkingConfig
    token_counter: str | None
    extraction: dict[str, Any]
    warnings: list[ExtractionWarning]
    timings_ms: dict[str, int]
    created_at: datetime
    processed_at: datetime | None


class DocumentList(BaseModel):
    items: list[DocumentOut]
    total: int


class BlockOut(_FromRow):
    index: int
    type: BlockType
    text: str
    level: int | None
    page_number: int | None
    line_start: int | None
    line_end: int | None
    section_path: list[str]
    ocr: bool


class BlockList(BaseModel):
    items: list[BlockOut]
    total: int


class ChunkOut(BaseModel):
    chunk_id: str
    document_id: str
    document_name: str
    index: int
    text: str
    context: str
    page_start: int | None
    page_end: int | None
    line_start: int | None
    line_end: int | None
    section_title: str | None
    section_path: list[str]
    token_count: int


class ChunkStats(BaseModel):
    count: int
    min_tokens: int
    median_tokens: int
    max_tokens: int


class ChunkList(BaseModel):
    items: list[ChunkOut]
    total: int
    stats: ChunkStats
    chunking: ChunkingConfig


class ReprocessRequest(BaseModel):
    chunking: ChunkingConfig | None = None


class ConfigOut(BaseModel):
    max_upload_mb: int
    extensions: list[str]
    ocr_enabled: bool
    chunking: ChunkingConfig
    chunking_strategies: list[ChunkingStrategy]


class HealthOut(BaseModel):
    status: str
    version: str
