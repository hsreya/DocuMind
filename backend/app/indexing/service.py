"""Chunks, vectors and the index of each document."""

import hashlib
import logging
import time
from dataclasses import dataclass

import numpy as np
from sqlalchemy import delete, func, insert, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.chunking.chunker import chunk_blocks
from app.chunking.models import Chunk, ChunkingConfig
from app.embeddings.embedder import Embedder, passage_input
from app.errors import DocuMindError, ValidationFailed
from app.indexing.vectors import VectorIndex
from app.ingestion.models import Block
from app.models import (
    ChunkEmbedding,
    Document,
    DocumentBlock,
    DocumentChunk,
    DocumentStatus,
    IndexStatus,
)

logger = logging.getLogger(__name__)

_BATCH = 64


@dataclass
class Hit:
    chunk: DocumentChunk
    document_name: str
    score: float


class _Outdated(Exception):
    """The document was deleted or processed again while it was being indexed."""


def chunk_id(document_id: str, chunk: Chunk) -> str:
    """The same content at the same place gets the same id, so its vector can be reused."""
    key = f"{document_id}|{chunk.char_start}|{chunk.context}|{chunk.text}"
    return hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()[:32]


class IndexingService:
    def __init__(self, sessions: sessionmaker[Session], embedder: Embedder):
        self.sessions = sessions
        self.embedder = embedder
        self.model = embedder.model
        self.vectors = VectorIndex(self.model.dimensions)

    # --- chunking ---

    def check_chunking(self, config: ChunkingConfig) -> None:
        limit = self.model.max_chunk_tokens
        if config.chunk_size > limit:
            raise ValidationFailed(
                "chunk_too_large",
                f"The embedding model reads at most {limit} tokens. Use smaller chunks.",
            )

    def make_chunks(self, blocks: list[Block], config: ChunkingConfig) -> list[Chunk]:
        """Chunk with the real tokenizer. Raises `ModelUnavailable` without the model."""
        tokenizer = self.embedder.load()
        return chunk_blocks(blocks, config, tokenizer, self.embedder.embed_passages)

    @staticmethod
    def load_blocks(session: Session, document_id: str) -> list[Block]:
        rows = session.scalars(
            select(DocumentBlock)
            .where(DocumentBlock.document_id == document_id)
            .order_by(DocumentBlock.index)
        )
        return [Block.model_validate(row, from_attributes=True) for row in rows]

    @staticmethod
    def write_chunks(session: Session, document_id: str, chunks: list[Chunk]) -> None:
        session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
        if chunks:
            session.execute(
                insert(DocumentChunk),
                [
                    {
                        "id": chunk_id(document_id, chunk),
                        "document_id": document_id,
                        **chunk.model_dump(),
                    }
                    for chunk in chunks
                ],
            )

    # --- indexing ---

    def _is_current(self):
        return (
            (Document.index_status == IndexStatus.INDEXED)
            & (Document.embedding_model == self.model.key)
            & (Document.token_counter == self.model.key)
        )

    def restore(self) -> list[str]:
        """Load saved vectors, and return the documents that still need indexing.

        That includes every document indexed with another model. Their old vectors are never
        loaded, so vectors of two models cannot meet in one search.
        """
        with self.sessions.begin() as session:
            for document_id in session.scalars(
                select(Document.id).where(
                    Document.status == DocumentStatus.READY, self._is_current()
                )
            ).all():
                self._publish(session, document_id)
            return self._mark_outdated(session)

    def _mark_outdated(self, session: Session) -> list[str]:
        outdated = [
            Document.status == DocumentStatus.READY,
            or_(
                Document.index_status != IndexStatus.INDEXED,
                Document.embedding_model.is_distinct_from(self.model.key),
                Document.token_counter.is_distinct_from(self.model.key),
            ),
        ]
        ids = session.scalars(select(Document.id).where(*outdated).order_by(Document.created_at))
        result = list(ids)
        session.execute(
            update(Document)
            .where(*outdated)
            .values(index_status=IndexStatus.PENDING, index_error=None)
        )
        return result

    def index(self, document_id: str) -> None:
        """Bring one document up to date. Only chunks without a vector are embedded."""
        with self.sessions.begin() as session:
            claimed = session.execute(
                update(Document)
                .where(
                    Document.id == document_id,
                    Document.status == DocumentStatus.READY,
                    Document.index_status != IndexStatus.INDEXED,
                )
                .values(index_status=IndexStatus.INDEXING, index_error=None)
            )
            if claimed.rowcount == 0:
                return
        try:
            tokenizer = self.embedder.load()
            self._rechunk_if_needed(document_id)
            clock = time.perf_counter()
            embedded = self._embed_missing(document_id, tokenizer)
            elapsed = round((time.perf_counter() - clock) * 1000)
            self._finish(document_id, embedded, elapsed)
        except _Outdated:
            return
        except DocuMindError as exc:
            self._fail(document_id, exc.message)
        except Exception:
            logger.exception("Indexing document %s failed", document_id)
            self._fail(document_id, "Something went wrong while indexing.")

    def _touch(self, session: Session, document_id: str, **values) -> None:
        """Update the document only while this run still owns it."""
        changed = session.execute(
            update(Document)
            .where(
                Document.id == document_id,
                Document.status == DocumentStatus.READY,
                Document.index_status == IndexStatus.INDEXING,
            )
            .values(index_status=IndexStatus.INDEXING, **values)
        )
        if changed.rowcount == 0:
            raise _Outdated

    def _rechunk_if_needed(self, document_id: str) -> None:
        """Chunks measured by another tokenizer could be too long for this model."""
        with self.sessions() as session:
            document = session.get(Document, document_id)
            if document is None:
                raise _Outdated
            if document.token_counter == self.model.key:
                return
            config = ChunkingConfig.model_validate(document.chunking)
            blocks = self.load_blocks(session, document_id)
        size = min(config.chunk_size, self.model.max_chunk_tokens)
        config = ChunkingConfig(
            strategy=config.strategy,
            chunk_size=size,
            chunk_overlap=min(config.chunk_overlap, size // 2),
        )
        chunks = self.make_chunks(blocks, config)
        with self.sessions.begin() as session:
            self._touch(
                session,
                document_id,
                chunking=config.model_dump(mode="json"),
                token_counter=self.model.key,
                chunk_count=len(chunks),
            )
            self.write_chunks(session, document_id, chunks)

    def _embed_missing(self, document_id: str, tokenizer) -> int:
        has_vector = (
            select(ChunkEmbedding.id)
            .where(
                ChunkEmbedding.document_id == document_id,
                ChunkEmbedding.chunk_id == DocumentChunk.id,
                ChunkEmbedding.model_key == self.model.key,
            )
            .exists()
        )
        with self.sessions() as session:
            missing = session.execute(
                select(DocumentChunk.id, DocumentChunk.text, DocumentChunk.context)
                .where(DocumentChunk.document_id == document_id, ~has_vector)
                .order_by(DocumentChunk.index)
            ).all()
        # Every batch is saved, so an interrupted run continues where it stopped.
        for first in range(0, len(missing), _BATCH):
            batch = missing[first : first + _BATCH]
            vectors = self.embedder.embed_passages(
                [
                    passage_input(row.text, row.context, tokenizer, self.model.max_chunk_tokens)
                    for row in batch
                ]
            )
            with self.sessions.begin() as session:
                self._touch(session, document_id)
                session.execute(
                    insert(ChunkEmbedding),
                    [
                        {
                            "chunk_id": row.id,
                            "document_id": document_id,
                            "model_key": self.model.key,
                            "vector": vector.astype("<f4").tobytes(),
                        }
                        for row, vector in zip(batch, vectors, strict=True)
                    ],
                )
        return len(missing)

    def _finish(self, document_id: str, embedded: int, elapsed_ms: int) -> None:
        with self.sessions.begin() as session:
            self._touch(session, document_id, embedding_model=self.model.key)
            document = session.get_one(Document, document_id)
            document.index_status = IndexStatus.INDEXED
            document.timings_ms = {**document.timings_ms, "embedding": elapsed_ms}
            document.embedded_count = embedded
            # Vectors of chunks that no longer exist, or of another model
            current = select(DocumentChunk.id).where(DocumentChunk.document_id == document_id)
            session.execute(
                delete(ChunkEmbedding).where(
                    ChunkEmbedding.document_id == document_id,
                    or_(
                        ChunkEmbedding.model_key != self.model.key,
                        ChunkEmbedding.chunk_id.not_in(current),
                    ),
                )
            )
            self._publish(session, document_id)

    def _publish(self, session: Session, document_id: str) -> None:
        rows = session.execute(
            select(ChunkEmbedding.id, ChunkEmbedding.vector).where(
                ChunkEmbedding.document_id == document_id,
                ChunkEmbedding.model_key == self.model.key,
            )
        ).all()
        vectors = np.frombuffer(b"".join(row.vector for row in rows), dtype="<f4")
        self.vectors.replace(
            document_id,
            [row.id for row in rows],
            vectors.reshape(len(rows), self.model.dimensions),
        )

    def _fail(self, document_id: str, message: str) -> None:
        with self.sessions.begin() as session:
            session.execute(
                update(Document)
                .where(Document.id == document_id, Document.index_status == IndexStatus.INDEXING)
                .values(index_status=IndexStatus.FAILED, index_error=message)
            )

    def reset_failed(self) -> list[str]:
        with self.sessions.begin() as session:
            return list(
                session.scalars(
                    update(Document)
                    .where(
                        Document.status == DocumentStatus.READY,
                        Document.index_status == IndexStatus.FAILED,
                    )
                    .values(index_status=IndexStatus.PENDING, index_error=None)
                    .returning(Document.id)
                )
            )

    # --- reading ---

    def nearest(self, text: str, limit: int, document_ids: list[str] | None = None) -> list[Hit]:
        """The chunks closest in meaning to a text."""
        found = self.vectors.search(self.embedder.embed_query(text), limit, document_ids)
        scores = dict(found)
        with self.sessions(expire_on_commit=False) as session:
            # The join drops anything deleted since the index was searched.
            rows = session.execute(
                select(ChunkEmbedding.id, DocumentChunk, Document.filename)
                .join(
                    DocumentChunk,
                    (DocumentChunk.id == ChunkEmbedding.chunk_id)
                    & (DocumentChunk.document_id == ChunkEmbedding.document_id),
                )
                .join(Document, Document.id == DocumentChunk.document_id)
                .where(ChunkEmbedding.id.in_(scores))
            ).all()
        hits = [Hit(chunk, filename, scores[key]) for key, chunk, filename in rows]
        return sorted(hits, key=lambda hit: hit.score, reverse=True)

    def counts(self) -> dict[str, int]:
        """How many processed documents are in each index state."""
        with self.sessions() as session:
            rows = session.execute(
                select(Document.index_status, func.count())
                .where(Document.status == DocumentStatus.READY)
                .group_by(Document.index_status)
            ).all()
        return {status.value: 0 for status in IndexStatus} | {row[0]: row[1] for row in rows}
