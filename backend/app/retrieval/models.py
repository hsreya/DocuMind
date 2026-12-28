"""What a search takes and returns inside the application."""

from dataclasses import dataclass, field
from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from app.ingestion.models import FileType
from app.models import DocumentChunk


class SearchMode(StrEnum):
    HYBRID = "hybrid"
    SEMANTIC = "semantic"
    KEYWORD = "keyword"


class SearchFilters(BaseModel):
    """All given filters must match. Within a list, one match is enough."""

    document_ids: list[str] | None = Field(default=None, max_length=500)
    collection_ids: list[str] | None = Field(default=None, max_length=100)
    file_types: list[FileType] | None = None
    # Moments, not dates, because only the caller knows in which time zone a day starts.
    added_from: AwareDatetime | None = None
    added_before: AwareDatetime | None = None
    section: str | None = Field(default=None, max_length=200, description="Part of a heading")
    page_from: int | None = Field(default=None, ge=1)
    page_to: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _ranges_are_ordered(self) -> "SearchFilters":
        if self.page_from and self.page_to and self.page_from > self.page_to:
            raise ValueError("page_from must not be after page_to")
        if self.added_from and self.added_before and self.added_from > self.added_before:
            raise ValueError("added_from must not be after added_before")
        return self


@dataclass
class Ranked:
    """A place in one of the ranked lists, counted from 1."""

    rank: int
    score: float


@dataclass
class Hit:
    chunk: DocumentChunk
    document_name: str
    semantic: Ranked | None = None
    keyword: Ranked | None = None
    fused_score: float | None = None
    relevance: float | None = None  # from the reranker, between 0 and 1


@dataclass
class SearchResult:
    hits: list[Hit]
    mode: SearchMode
    reranked: bool
    keywords: list[str]
    semantic_candidates: int
    keyword_candidates: int
    timings_ms: dict[str, float] = field(default_factory=dict)
