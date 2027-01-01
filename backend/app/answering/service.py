"""Answers a question from the documents, and checks the answer.

The steps run in a fixed order: search, choose passages, write, check. Everything is reported as
events, so that the reader sees the answer while it is written.
"""

import logging
import re
import time
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.answering.citations import Marker, find_quote, parse
from app.answering.prompt import NO_ANSWER, answer_messages, rewrite_messages
from app.chunking.chunker import split_sentences
from app.errors import DocuMindError
from app.llm.client import LanguageModel
from app.models import DocumentBlock
from app.retrieval.context import Passage, assemble_context
from app.retrieval.models import SearchFilters
from app.retrieval.service import SearchService

logger = logging.getLogger(__name__)

_RESULTS = 15
_VARIANTS = 3


class AnswerStatus(StrEnum):
    ANSWERED = "answered"
    # The model found no answer in the passages, or the search found no passages.
    NOT_ENOUGH_EVIDENCE = "not_enough_evidence"
    # The model wrote an answer, but not one quote in it could be found in the documents.
    UNSUPPORTED = "unsupported"


@dataclass
class Citation:
    """One source of one sentence. `verified` means the quote really stands in the passage."""

    passage: int
    verified: bool
    quote: str | None  # as it stands in the document, or as the model wrote it if not found
    chunk_index: int | None = None
    page: int | None = None
    line: int | None = None


@dataclass
class Checks:
    """What was checked after the answer was written."""

    citations: int = 0
    verified: int = 0
    unknown_passages: int = 0  # citations of passages that do not exist, removed
    uncited_sentences: list[str] = field(default_factory=list)


@dataclass
class Prepared:
    question: str
    passages: list[Passage]
    variants: list[str]
    timings_ms: dict[str, float]


Event = dict[str, Any]


class AnswerService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        search: SearchService,
        llm: LanguageModel,
        context_tokens: int = 3000,
    ):
        self.sessions = sessions
        self.search = search
        self.llm = llm
        self.context_tokens = context_tokens

    def prepare(
        self, question: str, filters: SearchFilters | None = None, rewrite: bool = False
    ) -> Prepared:
        """Everything before the writing, so that its errors can still be a normal response."""
        self.llm.check()
        timings: dict[str, float] = {}
        variants: list[str] = []
        if rewrite:
            clock = time.perf_counter()
            variants = self.rewrite(question)
            timings["rewrite"] = _since(clock)
        result = self.search.search(question, _RESULTS, filters=filters, variants=variants)
        timings |= result.timings_ms
        context = assemble_context(result.hits, self.context_tokens)
        return Prepared(question, context.passages, variants, timings)

    def rewrite(self, question: str) -> list[str]:
        text = "".join(self.llm.stream(rewrite_messages(question, _VARIANTS), 1024))
        lines = [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip() for line in text.split("\n")]
        known = {question.lower()}
        variants = []
        for line in lines:
            if line and line.lower() not in known:
                known.add(line.lower())
                variants.append(line[:500])
        return variants[:_VARIANTS]

    def write(self, prepared: Prepared) -> Iterator[Event]:
        """Events: `text` and `citation` while writing, then `done` or `error`."""
        timings = dict(prepared.timings_ms)
        if not prepared.passages:
            yield self._done(AnswerStatus.NOT_ENOUGH_EVIDENCE, Checks(), timings)
            return

        clock = time.perf_counter()
        checks = Checks()
        written: list[str | Citation] = []
        try:
            messages = answer_messages(prepared.question, prepared.passages)
            pieces = _unless_no_answer(self.llm.stream(messages))
            with self.sessions() as session:
                for part in parse(pieces):
                    if "first_words" not in timings:
                        timings["first_words"] = _since(clock)
                    if isinstance(part, str):
                        written.append(part)
                        yield {"type": "text", "text": part}
                        continue
                    if not 1 <= part.number <= len(prepared.passages):
                        checks.unknown_passages += 1
                        continue
                    citation = self._check(session, part, prepared.passages)
                    checks.citations += 1
                    checks.verified += citation.verified
                    written.append(citation)
                    yield {"type": "citation", **asdict(citation)}
        except _NoAnswer:
            timings["writing"] = _since(clock)
            yield self._done(AnswerStatus.NOT_ENOUGH_EVIDENCE, Checks(), timings)
            return
        except DocuMindError as exc:
            yield {"type": "error", "code": exc.code, "message": exc.message}
            return
        except Exception:
            # The response has started, so the usual error handler can no longer answer.
            logger.exception("Writing an answer failed")
            yield {
                "type": "error",
                "code": "internal_error",
                "message": "Something went wrong on the server.",
            }
            return

        timings["writing"] = _since(clock)
        checks.uncited_sentences = uncited_sentences(written)
        status = AnswerStatus.ANSWERED if checks.verified else AnswerStatus.UNSUPPORTED
        yield self._done(status, checks, timings)

    def _done(self, status: AnswerStatus, checks: Checks, timings: dict[str, float]) -> Event:
        return {
            "type": "done",
            "status": status.value,
            "checks": asdict(checks),
            "timings_ms": timings,
        }

    @staticmethod
    def _check(session: Session, marker: Marker, passages: list[Passage]) -> Citation:
        # Models sometimes mix up the numbers. The quote decides, so look at the others too.
        numbers = [marker.number, *(n for n in range(1, len(passages) + 1) if n != marker.number)]
        for number in numbers if marker.quote else []:
            passage = passages[number - 1]
            if found := find_quote(marker.quote, passage.text):
                break
        else:
            return Citation(marker.number, False, marker.quote)
        quote = passage.text[found[0] : found[1]]
        citation = Citation(number, True, quote)
        # A passage can cover several chunks and pages. Point to the exact one.
        for chunk in passage.chunks:
            if find_quote(quote, chunk.text):
                citation.chunk_index = chunk.index
                break
        blocks = session.scalars(
            select(DocumentBlock)
            .where(
                DocumentBlock.document_id == passage.document_id,
                DocumentBlock.index >= passage.chunks[0].block_start,
                DocumentBlock.index <= passage.chunks[-1].block_end,
            )
            .order_by(DocumentBlock.index)
        )
        for block in blocks:
            if find_quote(quote, block.text):
                citation.page, citation.line = block.page_number, block.line_start
                break
        return citation


class _NoAnswer(Exception):
    pass


def _unless_no_answer(pieces: Iterable[str]) -> Iterator[str]:
    """Holds back the start of the answer until it cannot be the sign for "no answer"."""
    start: str | None = ""
    for piece in pieces:
        if start is None:
            yield piece
            continue
        start += piece
        words = start.lstrip(" \n*`\"'")
        if words.startswith(NO_ANSWER):
            raise _NoAnswer
        if words and not NO_ANSWER.startswith(words):
            yield start.lstrip()
            start = None
    if start is not None:
        if not start.strip():
            raise _NoAnswer  # An empty answer is not an answer.
        yield start.lstrip()


def uncited_sentences(written: list[str | Citation]) -> list[str]:
    """Sentences that are not followed by a checked source."""
    text = ""
    sources: list[int] = []  # places in the text with a verified citation
    for part in written:
        if isinstance(part, str):
            text += part
        elif part.verified:
            sources.append(len(text.rstrip()))
    # Joining the text leaves "word . Next" where a citation stood before the full stop.
    result = []
    for line in re.finditer(r"[^\n]+", text):
        for start, end in split_sentences(text, line.span()):
            sentence = text[start:end].strip()
            if not re.search(r"\w", sentence) or sentence.endswith(":"):
                continue
            last = start + len(text[start:end].rstrip())
            if not any(start < place <= last + 1 for place in sources):
                result.append(sentence.lstrip("-• "))
    return result


def _since(clock: float) -> float:
    return round((time.perf_counter() - clock) * 1000, 1)
