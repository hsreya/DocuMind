import time

from fastapi import APIRouter

from app.api.dependencies import Service, Worker
from app.api.documents import chunk_out
from app.chunking.models import Chunk
from app.schemas import (
    ErrorResponse,
    IndexOut,
    NearestChunk,
    NearestRequest,
    NearestResponse,
    RetryResponse,
)

router = APIRouter(
    prefix="/api/index",
    tags=["index"],
    responses={"4XX": {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)


@router.get("")
def get_index(service: Service) -> IndexOut:
    """The model in use, and how much of the library is indexed with it."""
    indexing = service.indexing
    return IndexOut(
        embedding_model=indexing.model.name,
        model_key=indexing.model.key,
        dimensions=indexing.model.dimensions,
        max_chunk_tokens=indexing.model.max_chunk_tokens,
        vectors=len(indexing.vectors),
        documents=indexing.counts(),
    )


@router.post("/nearest")
def nearest_chunks(body: NearestRequest, service: Service) -> NearestResponse:
    """The chunks closest in meaning to a text.

    This inspects the index. It has no keyword search, reranking or relevance cut-off, so it
    always returns the closest chunks, even when none of them is relevant.
    """
    clock = time.perf_counter()
    hits = service.indexing.nearest(body.text, body.limit, body.document_ids)
    took = (time.perf_counter() - clock) * 1000
    items = []
    for hit in hits:
        chunk = Chunk.model_validate(hit.chunk, from_attributes=True)
        out = chunk_out(hit.chunk.id, hit.chunk.document_id, hit.document_name, chunk)
        items.append(NearestChunk(**out.model_dump(), similarity=round(hit.score, 4)))
    return NearestResponse(items=items, took_ms=round(took, 1))


@router.post("/retry", status_code=202)
def retry_failed(service: Service, worker: Worker) -> RetryResponse:
    """Index documents again that failed, for example because the model was not available."""
    ids = service.indexing.reset_failed()
    for document_id in ids:
        worker.submit(document_id)
    return RetryResponse(queued=len(ids))
