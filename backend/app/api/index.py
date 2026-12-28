from fastapi import APIRouter, Request

from app.api.dependencies import Service, Worker
from app.schemas import (
    ErrorResponse,
    IndexOut,
    RetryResponse,
)

router = APIRouter(
    prefix="/api/index",
    tags=["index"],
    responses={"4XX": {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)


@router.get("")
def get_index(service: Service, request: Request) -> IndexOut:
    """The model in use, and how much of the library is indexed with it."""
    indexing = service.indexing
    return IndexOut(
        embedding_model=indexing.model.name,
        reranker_model=request.app.state.search.reranker.model.name,
        model_key=indexing.model.key,
        dimensions=indexing.model.dimensions,
        max_chunk_tokens=indexing.model.max_chunk_tokens,
        vectors=len(indexing.vectors),
        documents=indexing.counts(),
    )


@router.post("/retry", status_code=202)
def retry_failed(service: Service, worker: Worker) -> RetryResponse:
    """Index documents again that failed, for example because the model was not available."""
    ids = service.indexing.reset_failed()
    for document_id in ids:
        worker.submit(document_id)
    return RetryResponse(queued=len(ids))
