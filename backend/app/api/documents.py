from statistics import median
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.chunking.chunker import chunk_blocks
from app.chunking.models import Chunk, ChunkingConfig
from app.errors import Conflict, NotFound
from app.ingestion.models import FileType
from app.ingestion.service import IngestionService, IngestionWorker, chunk_id
from app.models import Document, DocumentBlock, DocumentChunk, DocumentStatus
from app.schemas import (
    BlockList,
    BlockOut,
    ChunkList,
    ChunkOut,
    ChunkStats,
    DocumentList,
    DocumentOut,
    ErrorResponse,
    ReprocessRequest,
)

router = APIRouter(
    prefix="/api/documents",
    tags=["documents"],
    responses={"4XX": {"model": ErrorResponse}},
)


def get_service(request: Request) -> IngestionService:
    return request.app.state.service


def get_worker(request: Request) -> IngestionWorker:
    return request.app.state.worker


def get_session(service: Annotated[IngestionService, Depends(get_service)]):
    with service.sessions() as session:
        yield session


Service = Annotated[IngestionService, Depends(get_service)]
Worker = Annotated[IngestionWorker, Depends(get_worker)]
Db = Annotated[Session, Depends(get_session)]
Limit = Annotated[int, Query(ge=1, le=500)]
Offset = Annotated[int, Query(ge=0)]


def _find(session: Session, document_id: str) -> Document:
    document = session.get(Document, document_id)
    if document is None:
        raise NotFound("document_not_found", "This document does not exist.")
    return document


# These are plain functions, not coroutines: FastAPI then runs their file and database work
# in a thread pool, and the event loop stays free.


@router.post("/upload", status_code=202)
def upload_document(
    service: Service, worker: Worker, file: Annotated[UploadFile, File()]
) -> DocumentOut:
    """Store one file and queue it. Poll the document until it is `ready` or `failed`."""
    document = service.accept(file.file, file.filename, file.content_type)
    result = DocumentOut.model_validate(document)
    worker.submit(document.id)
    return result


@router.get("")
def list_documents(
    session: Db,
    status: DocumentStatus | None = None,
    file_type: FileType | None = None,
    q: Annotated[str | None, Query(max_length=200, description="Part of name or title")] = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> DocumentList:
    query = select(Document)
    if status:
        query = query.where(Document.status == status)
    if file_type:
        query = query.where(Document.file_type == file_type)
    if q and q.strip():
        query = query.where(
            or_(
                Document.filename.icontains(q.strip(), autoescape=True),
                Document.title.icontains(q.strip(), autoescape=True),
            )
        )
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(Document.created_at.desc(), Document.id).limit(limit).offset(offset)
    )
    return DocumentList(items=[DocumentOut.model_validate(row) for row in rows], total=total)


@router.get("/{document_id}")
def get_document(document_id: str, session: Db) -> DocumentOut:
    return DocumentOut.model_validate(_find(session, document_id))


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: str, service: Service) -> Response:
    service.delete(document_id)
    return Response(status_code=204)


@router.post("/{document_id}/reprocess", status_code=202)
def reprocess_document(
    document_id: str, service: Service, worker: Worker, body: ReprocessRequest | None = None
) -> DocumentOut:
    """Extract and chunk again, for example after turning on OCR or changing chunk sizes."""
    document = service.request_reprocess(document_id, body.chunking if body else None)
    result = DocumentOut.model_validate(document)
    worker.submit(document.id)
    return result


@router.get("/{document_id}/file")
def get_file(document_id: str, session: Db, service: Service) -> FileResponse:
    """The original file. Only PDFs open in the browser, everything else downloads."""
    document = _find(session, document_id)
    file_type = FileType(document.file_type)
    path = service.storage.path_for(document.id, file_type)
    if not path.is_file():
        raise NotFound("file_missing", "The original file is no longer stored.")
    return FileResponse(
        path,
        media_type=document.mime_type,
        filename=document.filename,
        content_disposition_type="inline" if file_type is FileType.PDF else "attachment",
    )


@router.get("/{document_id}/blocks")
def list_blocks(
    document_id: str,
    session: Db,
    page: Annotated[int | None, Query(ge=1)] = None,
    limit: Limit = 200,
    offset: Offset = 0,
) -> BlockList:
    """The extracted text in reading order, with the location of every block."""
    _find(session, document_id)
    query = select(DocumentBlock).where(DocumentBlock.document_id == document_id)
    if page:
        query = query.where(DocumentBlock.page_number == page)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.order_by(DocumentBlock.index).limit(limit).offset(offset))
    return BlockList(items=[BlockOut.model_validate(row) for row in rows], total=total)


def _chunk_list(
    document: Document, chunks: list[Chunk], config: ChunkingConfig, limit: int, offset: int
) -> ChunkList:
    sizes = [chunk.token_count for chunk in chunks] or [0]
    return ChunkList(
        items=[
            ChunkOut(
                chunk_id=chunk_id(document.id, chunk),
                document_id=document.id,
                document_name=document.filename,
                section_title=chunk.section_path[-1] if chunk.section_path else None,
                **chunk.model_dump(include=set(ChunkOut.model_fields)),
            )
            for chunk in chunks[offset : offset + limit]
        ],
        total=len(chunks),
        stats=ChunkStats(
            count=len(chunks),
            min_tokens=min(sizes),
            median_tokens=round(median(sizes)),
            max_tokens=max(sizes),
        ),
        chunking=config,
    )


@router.get("/{document_id}/chunks")
def list_chunks(document_id: str, session: Db, limit: Limit = 200, offset: Offset = 0) -> ChunkList:
    """The saved chunks, for checking what retrieval will see."""
    document = _find(session, document_id)
    rows = session.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.index)
    )
    chunks = [Chunk.model_validate(row, from_attributes=True) for row in rows]
    config = ChunkingConfig.model_validate(document.chunking)
    return _chunk_list(document, chunks, config, limit, offset)


@router.post("/{document_id}/chunks/preview")
def preview_chunks(
    document_id: str,
    config: ChunkingConfig,
    session: Db,
    service: Service,
    limit: Limit = 200,
    offset: Offset = 0,
) -> ChunkList:
    """Try other chunking settings on the extracted text. Nothing is saved."""
    document = _find(session, document_id)
    if document.status != DocumentStatus.READY:
        raise Conflict("not_ready", "This document has not been processed yet.")
    chunks = chunk_blocks(service.load_blocks(session, document_id), config)
    return _chunk_list(document, chunks, config, limit, offset)
