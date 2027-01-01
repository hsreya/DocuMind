"""Request and response bodies."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.chunking.models import ChunkingConfig, ChunkingStrategy
from app.ingestion.models import BlockType, ExtractionWarning, FileType
from app.models import DocumentStatus, IndexStatus
from app.retrieval.models import SearchFilters, SearchMode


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


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    limit: int = Field(default=10, ge=1, le=50)
    mode: SearchMode = SearchMode.HYBRID
    rerank: bool = True
    filters: SearchFilters = Field(default_factory=SearchFilters)
    context_tokens: int | None = Field(
        default=None,
        ge=100,
        le=32_000,
        description="Also return the passages an answer would be based on, up to this many tokens",
    )

    @field_validator("query")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("The query is blank.")
        return value.strip()


class RankedOut(_FromRow):
    rank: int
    score: float


class SearchHit(ChunkOut):
    model_config = ConfigDict(from_attributes=True)

    semantic: RankedOut | None
    keyword: RankedOut | None
    fused_score: float | None
    relevance: float | None


class SearchDiagnostics(BaseModel):
    mode: SearchMode
    reranked: bool
    keywords: list[str]
    semantic_candidates: int
    keyword_candidates: int
    timings_ms: dict[str, float]


class PassageOut(BaseModel):
    number: int
    document_id: str
    document_name: str
    chunk_ids: list[str]
    chunk_index: int = Field(description="The index of the first chunk in its document")
    text: str
    section_path: list[str]
    page_start: int | None
    page_end: int | None
    line_start: int | None
    line_end: int | None


class ContextOut(BaseModel):
    passages: list[PassageOut]
    token_count: int
    duplicates: int
    over_budget: int


class SearchResponse(BaseModel):
    items: list[SearchHit]
    diagnostics: SearchDiagnostics
    context: ContextOut | None


class AnswerRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    rewrite: bool = Field(
        default=False, description="Also search with other wordings, written by the language model"
    )

    @field_validator("question")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("The question is blank.")
        return value.strip()


class CollectionIn(BaseModel):
    name: str = Field(max_length=100)

    @field_validator("name")
    @classmethod
    def _tidy(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("The name is blank.")
        return value


class CollectionDocuments(BaseModel):
    document_ids: list[str] = Field(max_length=10_000)


class CollectionOut(BaseModel):
    id: str
    name: str
    document_ids: list[str]
    created_at: datetime


class CollectionList(BaseModel):
    items: list[CollectionOut]


class IndexOut(BaseModel):
    embedding_model: str
    reranker_model: str
    model_key: str
    dimensions: int
    max_chunk_tokens: int
    vectors: int
    documents: dict[IndexStatus, int]


class RetryResponse(BaseModel):
    queued: int


class ReprocessRequest(BaseModel):
    chunking: ChunkingConfig | None = None


class LanguageModelOut(BaseModel):
    service: str
    model: str
    configured: bool
    privacy: str


class ConfigOut(BaseModel):
    max_upload_mb: int
    extensions: list[str]
    ocr_enabled: bool
    chunking: ChunkingConfig
    max_chunk_tokens: int
    chunking_strategies: list[ChunkingStrategy]
    language_model: LanguageModelOut


class HealthOut(BaseModel):
    status: str
    version: str
