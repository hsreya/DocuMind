"""The document life cycle: accept, process, reprocess and delete."""

import logging
import queue
import threading
import time
from contextlib import suppress
from typing import BinaryIO

from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.chunking.chunker import chunk_blocks
from app.chunking.models import Chunk, ChunkingConfig, ChunkingStrategy
from app.chunking.tokens import ESTIMATE
from app.config import Settings
from app.errors import Conflict, DocuMindError, ModelUnavailable, NotFound
from app.indexing.service import IndexingService
from app.ingestion.models import Block, ExtractedDocument, ExtractionOptions, FileType
from app.ingestion.runner import extract_isolated
from app.ingestion.validation import (
    CANONICAL_MIME,
    file_type_for,
    safe_filename,
    validate_content,
)
from app.models import Document, DocumentBlock, DocumentChunk, DocumentStatus, IndexStatus, utcnow
from app.storage import FileStorage

logger = logging.getLogger(__name__)

_ACTIVE = (DocumentStatus.QUEUED, DocumentStatus.PROCESSING)


class IngestionService:
    def __init__(
        self,
        settings: Settings,
        sessions: sessionmaker[Session],
        storage: FileStorage,
        indexing: IndexingService,
    ):
        self.indexing = indexing
        self.settings = settings
        self.sessions = sessions
        self.storage = storage

    def accept(
        self,
        source: BinaryIO,
        filename: str | None,
        declared_mime: str | None,
        chunking: ChunkingConfig | None = None,
    ) -> Document:
        """Validate and store an upload. Processing happens later, in the worker."""
        name = safe_filename(filename)
        file_type = file_type_for(name, declared_mime)
        received = self.storage.receive(source, self.settings.max_upload_bytes)
        try:
            validate_content(received.path, file_type, self.settings.max_unpacked_mb * 1024 * 1024)
            document = Document(
                filename=name,
                file_type=file_type.value,
                mime_type=CANONICAL_MIME[file_type],
                size_bytes=received.size,
                sha256=received.sha256,
                chunking=(chunking or self.settings.default_chunking()).model_dump(mode="json"),
            )
            with self.sessions(expire_on_commit=False) as session:
                session.add(document)
                try:
                    session.flush()
                except IntegrityError as exc:
                    session.rollback()
                    raise self._duplicate(session, received.sha256) from exc
                self.storage.keep(received, document.id, file_type)
                try:
                    session.commit()
                except BaseException:
                    self.storage.delete(document.id, file_type)
                    raise
            return document
        finally:
            received.path.unlink(missing_ok=True)

    @staticmethod
    def _duplicate(session: Session, sha256: str) -> Conflict:
        existing = session.scalar(select(Document).where(Document.sha256 == sha256))
        details = {"document_id": existing.id, "filename": existing.filename} if existing else {}
        return Conflict("duplicate_document", "This file is already in your library.", details)

    def request_reprocess(self, document_id: str, chunking: ChunkingConfig | None) -> Document:
        if chunking:
            self.indexing.check_chunking(chunking)
        with self.sessions(expire_on_commit=False) as session:
            document = session.get(Document, document_id)
            if document is None:
                raise NotFound("document_not_found", "This document does not exist.")
            values = {"status": DocumentStatus.QUEUED, "error_code": None, "error_message": None}
            if chunking:
                values["chunking"] = chunking.model_dump(mode="json")
            # The status check is part of the update, so two requests cannot both win.
            changed = session.execute(
                update(Document)
                .where(Document.id == document_id, Document.status.not_in(_ACTIVE))
                .values(**values)
            )
            if changed.rowcount == 0:
                raise Conflict("already_processing", "This document is still being processed.")
            session.commit()
            session.refresh(document)
            return document

    def delete(self, document_id: str) -> None:
        with self.sessions.begin() as session:
            document = session.get(Document, document_id)
            if document is None:
                raise NotFound("document_not_found", "This document does not exist.")
            file_type = FileType(document.file_type)
            session.execute(delete(Document).where(Document.id == document_id))
        self.indexing.vectors.remove(document_id)
        try:
            self.storage.delete(document_id, file_type)
        except OSError:  # Windows refuses while the file is open
            logger.warning("Could not delete the stored file of document %s", document_id)

    def recover(self) -> list[str]:
        """Put documents that a shutdown interrupted back in the queue."""
        with self.sessions.begin() as session:
            session.execute(
                update(Document)
                .where(Document.status == DocumentStatus.PROCESSING)
                .values(status=DocumentStatus.QUEUED)
            )
            return list(
                session.scalars(
                    select(Document.id)
                    .where(Document.status == DocumentStatus.QUEUED)
                    .order_by(Document.created_at)
                )
            )

    def process(self, document_id: str) -> None:
        """Extract, chunk and save one document. Always ends in `ready` or `failed`."""
        with self.sessions.begin() as session:
            started = session.execute(
                update(Document)
                .where(Document.id == document_id, Document.status == DocumentStatus.QUEUED)
                .values(status=DocumentStatus.PROCESSING)
            )
            if started.rowcount == 0:  # deleted, or handled already
                return
            document = session.get_one(Document, document_id)
            file_type = FileType(document.file_type)
            chunking = ChunkingConfig.model_validate(document.chunking)
        try:
            clock = time.perf_counter()
            extracted = extract_isolated(
                self.storage.path_for(document_id, file_type),
                file_type,
                self._options(),
                self.settings.extraction_timeout_seconds,
            )
            extraction_ms = (time.perf_counter() - clock) * 1000
            with suppress(ModelUnavailable):  # loading once is not part of the chunking time
                self.indexing.embedder.load()
            clock = time.perf_counter()
            chunks, counter = self._chunk(extracted.blocks, chunking)
            chunking_ms = (time.perf_counter() - clock) * 1000
            timings = {"extraction": round(extraction_ms), "chunking": round(chunking_ms)}
            self._save(document_id, extracted, chunks, counter, timings)
        except DocuMindError as exc:
            self._fail(document_id, exc.code, exc.message)
        except Exception:
            logger.exception("Processing document %s failed", document_id)
            self._fail(document_id, "internal_error", "Something went wrong while processing.")

    def _chunk(self, blocks: list[Block], config: ChunkingConfig) -> tuple[list[Chunk], str]:
        try:
            return self.indexing.make_chunks(blocks, config), self.indexing.model.key
        except ModelUnavailable:
            if config.strategy is ChunkingStrategy.SEMANTIC:
                raise
            # The text stays readable without the model. Indexing reports the problem, and
            # the recorded counter makes it chunk again once the model is there.
            return chunk_blocks(blocks, config), ESTIMATE.name

    def _options(self) -> ExtractionOptions:
        s = self.settings
        return ExtractionOptions(
            max_pages=s.max_pages,
            ocr_enabled=s.ocr_enabled,
            ocr_language=s.ocr_language,
            ocr_dpi=s.ocr_dpi,
            tessdata_dir=str(s.tessdata_dir) if s.tessdata_dir else None,
        )

    def _clear_content(self, session: Session, document_id: str) -> None:
        for table in (DocumentChunk, DocumentBlock):
            session.execute(delete(table).where(table.document_id == document_id))

    def _save(
        self,
        document_id: str,
        extracted: ExtractedDocument,
        chunks: list[Chunk],
        counter: str,
        timings: dict[str, int],
    ) -> None:
        # One transaction, so readers see the old content or the new, never a mixture.
        with self.sessions.begin() as session:
            self._clear_content(session, document_id)
            saved = session.execute(
                update(Document)
                .where(Document.id == document_id)
                .values(
                    status=DocumentStatus.READY,
                    title=extracted.title,
                    author=extracted.author,
                    page_count=extracted.page_count,
                    char_count=sum(len(block.text) for block in extracted.blocks),
                    block_count=len(extracted.blocks),
                    chunk_count=len(chunks),
                    token_counter=counter,
                    extraction=extracted.metadata,
                    warnings=[warning.model_dump() for warning in extracted.warnings],
                    timings_ms=timings,
                    processed_at=utcnow(),
                    index_status=IndexStatus.PENDING,
                    index_error=None,
                )
            )
            if saved.rowcount == 0:  # deleted while it was being processed
                return
            session.execute(
                insert(DocumentBlock),
                [
                    {"document_id": document_id, "index": index, **block.model_dump(mode="json")}
                    for index, block in enumerate(extracted.blocks)
                ],
            )
            self.indexing.write_chunks(session, document_id, chunks)
        # The old vectors describe the old chunks. `index` publishes the new ones.
        self.indexing.vectors.remove(document_id)

    def _fail(self, document_id: str, code: str, message: str) -> None:
        self.indexing.vectors.remove(document_id)
        with self.sessions.begin() as session:
            self._clear_content(session, document_id)
            session.execute(
                update(Document)
                .where(Document.id == document_id)
                .values(
                    status=DocumentStatus.FAILED,
                    error_code=code,
                    error_message=message,
                    char_count=0,
                    block_count=0,
                    chunk_count=0,
                    warnings=[],
                    timings_ms={},
                    index_status=IndexStatus.PENDING,
                    index_error=None,
                    processed_at=utcnow(),
                )
            )


class IngestionWorker:
    """Processes and indexes one document at a time in a background thread.

    The queue holds only ids. The database is the source of truth, so nothing is lost when
    the server stops.
    """

    def __init__(self, service: IngestionService):
        self._service = service
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="ingestion", daemon=True)

    def start(self) -> None:
        for document_id in [*self._service.recover(), *self._service.indexing.restore()]:
            self.submit(document_id)
        self._thread.start()

    def submit(self, document_id: str) -> None:
        self._queue.put(document_id)

    def stop(self) -> None:
        self._queue.put(None)
        self._thread.join(timeout=5)

    def _run(self) -> None:
        while (document_id := self._queue.get()) is not None:
            try:
                self._service.process(document_id)
                self._service.indexing.index(document_id)
            except Exception:  # such as a full disk: keep the worker alive for the rest
                logger.exception("The worker could not record a result for %s", document_id)
