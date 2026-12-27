from enum import StrEnum

from pydantic import BaseModel, Field, model_validator


class ChunkingStrategy(StrEnum):
    FIXED = "fixed"
    RECURSIVE = "recursive"
    SENTENCE = "sentence"
    STRUCTURE = "structure"
    SEMANTIC = "semantic"


class ChunkingConfig(BaseModel):
    strategy: ChunkingStrategy = ChunkingStrategy.STRUCTURE
    chunk_size: int = Field(default=350, ge=50, le=2000, description="Maximum tokens per chunk")
    chunk_overlap: int = Field(default=50, ge=0, description="Tokens repeated between chunks")

    @model_validator(mode="after")
    def _overlap_is_small(self) -> "ChunkingConfig":
        if self.chunk_overlap > self.chunk_size // 2:
            raise ValueError("chunk_overlap must be at most half of chunk_size")
        return self


class Chunk(BaseModel):
    """`text` is always an exact slice of the extracted text, so citations can quote it.

    Anything added to help retrieval lives in `context` and is never shown as a quote.
    """

    index: int
    text: str
    context: str
    char_start: int
    char_end: int
    block_start: int
    block_end: int
    page_start: int | None
    page_end: int | None
    line_start: int | None
    line_end: int | None
    section_path: list[str]
    token_count: int
