import json
from collections.abc import Iterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.answering.service import AnswerService
from app.api.search import passage_out
from app.schemas import AnswerRequest, ErrorResponse

router = APIRouter(
    prefix="/api",
    tags=["answers"],
    responses={"4XX": {"model": ErrorResponse}, "5XX": {"model": ErrorResponse}},
)


@router.post(
    "/answers",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/x-ndjson": {}}}},
)
def answer(body: AnswerRequest, request: Request) -> StreamingResponse:
    """Answer a question from the documents. One JSON object per line, as they happen:

    - `sources`: the passages that the language model reads, and the extra wordings searched
    - `text`: the next piece of the answer
    - `citation`: a source for the text before it, with its quote, and whether it was found
    - `done`: the status (`answered`, `not_enough_evidence` or `unsupported`), checks and timings
    - `error`: the language model failed while writing
    """
    service: AnswerService = request.app.state.answers
    prepared = service.prepare(body.question, body.filters, body.rewrite)

    def lines() -> Iterator[str]:
        sources = {
            "type": "sources",
            "service": service.llm.label,
            "model": service.llm.name,
            "variants": prepared.variants,
            "passages": [
                passage_out(number, passage).model_dump()
                for number, passage in enumerate(prepared.passages, start=1)
            ],
        }
        yield json.dumps(sources) + "\n"
        for event in service.write(prepared):
            yield json.dumps(event) + "\n"

    return StreamingResponse(
        lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"}
    )
