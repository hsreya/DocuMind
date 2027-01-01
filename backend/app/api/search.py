from fastapi import APIRouter, Request

from app.api.documents import chunk_out
from app.chunking.models import Chunk
from app.retrieval.context import Passage, assemble_context
from app.retrieval.service import SearchService
from app.schemas import (
    ContextOut,
    ErrorResponse,
    PassageOut,
    SearchDiagnostics,
    SearchHit,
    SearchRequest,
    SearchResponse,
)

router = APIRouter(
    prefix="/api",
    tags=["search"],
    responses={"4XX": {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)


def passage_out(number: int, passage: Passage) -> PassageOut:
    first, last = passage.chunks[0], passage.chunks[-1]
    return PassageOut(
        number=number,
        document_id=passage.document_id,
        document_name=passage.document_name,
        chunk_ids=[chunk.id for chunk in passage.chunks],
        chunk_index=first.index,
        text=passage.text,
        section_path=first.section_path,
        page_start=first.page_start,
        page_end=last.page_end,
        line_start=first.line_start,
        line_end=last.line_end,
    )


@router.post("/search")
def search(body: SearchRequest, request: Request) -> SearchResponse:
    """Find passages by meaning, by keywords, or both. Results explain their own ranking."""
    service: SearchService = request.app.state.search
    result = service.search(body.query, body.limit, body.mode, body.rerank, body.filters)
    context = None
    if body.context_tokens:
        assembled = assemble_context(result.hits, body.context_tokens)
        context = ContextOut(
            passages=[
                passage_out(number, passage)
                for number, passage in enumerate(assembled.passages, start=1)
            ],
            token_count=assembled.token_count,
            duplicates=assembled.duplicates,
            over_budget=assembled.over_budget,
        )
    return SearchResponse(
        items=[
            SearchHit(
                **chunk_out(
                    hit.chunk.id,
                    hit.chunk.document_id,
                    hit.document_name,
                    Chunk.model_validate(hit.chunk, from_attributes=True),
                ).model_dump(),
                semantic=hit.semantic,
                keyword=hit.keyword,
                fused_score=hit.fused_score,
                relevance=hit.relevance,
            )
            for hit in result.hits
        ],
        diagnostics=SearchDiagnostics(
            mode=result.mode,
            reranked=result.reranked,
            keywords=result.keywords,
            semantic_candidates=result.semantic_candidates,
            keyword_candidates=result.keyword_candidates,
            timings_ms=result.timings_ms,
        ),
        context=context,
    )
