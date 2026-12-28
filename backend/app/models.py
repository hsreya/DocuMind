"""Database tables."""

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy import DateTime as SADateTime
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class UTCDateTime(TypeDecorator):
    """SQLite drops time zones. Store UTC and always hand back aware datetimes."""

    impl = SADateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return value.astimezone(UTC).replace(tzinfo=None) if value else None

    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=UTC) if value else None


def utcnow() -> datetime:
    return datetime.now(UTC)


class IndexStatus(StrEnum):
    PENDING = "pending"
    INDEXING = "indexing"
    INDEXED = "indexed"
    FAILED = "failed"


class Base(DeclarativeBase):
    type_annotation_map = {  # noqa: RUF012 (SQLAlchemy reads this as a class attribute)
        datetime: UTCDateTime,
        dict[str, Any]: JSON,
        list[Any]: JSON,
    }


class DocumentStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: uuid.uuid4().hex)
    filename: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(16))
    mime_type: Mapped[str] = mapped_column(String(127))
    size_bytes: Mapped[int]
    # The unique hash is what stops duplicates, even when two uploads arrive together.
    sha256: Mapped[str] = mapped_column(String(64), unique=True)

    status: Mapped[str] = mapped_column(String(16), default=DocumentStatus.QUEUED, index=True)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)

    title: Mapped[str | None] = mapped_column(String(500))
    author: Mapped[str | None] = mapped_column(String(500))
    page_count: Mapped[int | None]
    char_count: Mapped[int] = mapped_column(default=0)
    block_count: Mapped[int] = mapped_column(default=0)
    chunk_count: Mapped[int] = mapped_column(default=0)

    chunking: Mapped[dict[str, Any]]
    token_counter: Mapped[str | None] = mapped_column(String(64))
    extraction: Mapped[dict[str, Any]] = mapped_column(default=dict)
    warnings: Mapped[list[Any]] = mapped_column(default=list)
    timings_ms: Mapped[dict[str, Any]] = mapped_column(default=dict)

    # Kept apart from `status`: a document is readable even when it cannot be indexed yet.
    index_status: Mapped[str] = mapped_column(
        String(16), default=IndexStatus.PENDING, server_default=IndexStatus.PENDING
    )
    index_error: Mapped[str | None] = mapped_column(Text)
    embedding_model: Mapped[str | None] = mapped_column(String(64))
    embedded_count: Mapped[int] = mapped_column(default=0, server_default="0")

    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    processed_at: Mapped[datetime | None]


class DocumentBlock(Base):
    """Extracted text with its location. Kept so chunks can be rebuilt and inspected."""

    __tablename__ = "document_blocks"

    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    index: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text)
    level: Mapped[int | None]
    page_number: Mapped[int | None]
    line_start: Mapped[int | None]
    line_end: Mapped[int | None]
    section_path: Mapped[list[Any]]
    table_header: Mapped[str | None] = mapped_column(Text)
    ocr: Mapped[bool] = mapped_column(default=False)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "index"),
        Index("ix_document_chunks_pages", "document_id", "page_start"),
        {"sqlite_autoincrement": True},
    )

    key: Mapped[int] = mapped_column(primary_key=True)  # the row number in the keyword index
    id: Mapped[str] = mapped_column(String(32), unique=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    index: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    context: Mapped[str] = mapped_column(Text)
    char_start: Mapped[int]
    char_end: Mapped[int]
    block_start: Mapped[int]
    block_end: Mapped[int]
    page_start: Mapped[int | None]
    page_end: Mapped[int | None]
    line_start: Mapped[int | None]
    line_end: Mapped[int | None]
    section_path: Mapped[list[Any]]
    token_count: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ChunkEmbedding(Base):
    """One vector, as little-endian 32-bit floats.

    `chunk_id` is deliberately not a foreign key. Processing a document again replaces its
    chunk rows, and vectors of unchanged chunks must survive that to be reused.
    """

    __tablename__ = "chunk_embeddings"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_id", "model_key"),
        {"sqlite_autoincrement": True},  # the search index uses these ids, so never reuse one
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    chunk_id: Mapped[str] = mapped_column(String(32))
    model_key: Mapped[str] = mapped_column(String(64))
    vector: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Collection(Base):
    """A named group of documents. A document can be in several."""

    __tablename__ = "collections"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: uuid.uuid4().hex)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class CollectionDocument(Base):
    __tablename__ = "collection_documents"
    __table_args__ = (Index("ix_collection_documents_document", "document_id"),)

    collection_id: Mapped[str] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True
    )
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
