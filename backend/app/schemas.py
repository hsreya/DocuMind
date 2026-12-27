"""Request and response bodies."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.chunking.models import ChunkingConfig, ChunkingStrategy
from app.ingestion.models import BlockType, ExtractionWarning, FileType
from app.models import DocumentStatus, IndexStatus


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
    index_status: IndexStatus
    index_error: str | None
    embedding_model: str | None
    embedded_count: int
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


class NearestRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    limit: int = Field(default=5, ge=1, le=50)
    document_ids: list[str] | None = Field(default=None, max_length=500)

    @field_validator("text")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("The text is blank.")
        return value.strip()


class NearestChunk(ChunkOut):
    similarity: float


class NearestResponse(BaseModel):
    items: list[NearestChunk]
    took_ms: float


class IndexOut(BaseModel):
    embedding_model: str
    model_key: str
    dimensions: int
    max_chunk_tokens: int
    vectors: int
    documents: dict[IndexStatus, int]


class RetryResponse(BaseModel):
    queued: int


class ReprocessRequest(BaseModel):
    chunking: ChunkingConfig | None = None


class ConfigOut(BaseModel):
    max_upload_mb: int
    extensions: list[str]
    ocr_enabled: bool
    chunking: ChunkingConfig
    max_chunk_tokens: int
    chunking_strategies: list[ChunkingStrategy]


class HealthOut(BaseModel):
    status: str
    version: str
