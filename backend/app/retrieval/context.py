"""Chooses which search results a language model would read, within a token budget."""

import re
from dataclasses import dataclass, field

from app.models import DocumentChunk
from app.retrieval.models import Hit

_SAME_TEXT = 0.9  # share of common words above which two passages say the same
_DOCUMENT_SHARE = 0.6  # of the budget, while other documents still have something to add


@dataclass
class Passage:
    """Neighbouring chunks of one section, joined into one text."""

    document_id: str
    document_name: str
    chunks: list[DocumentChunk]
    text: str = ""
    # The place of the best chunk in the search results. Passages are ordered by it.
    rank: int = 0

    @property
    def token_count(self) -> int:
        """Counts overlapping text twice, so the real number is never higher."""
        return sum(chunk.token_count for chunk in self.chunks)


@dataclass
class Context:
    passages: list[Passage] = field(default_factory=list)
    duplicates: int = 0
    over_budget: int = 0

    @property
    def token_count(self) -> int:
        return sum(passage.token_count for passage in self.passages)


def assemble_context(hits: list[Hit], max_tokens: int) -> Context:
    context = Context()
    chosen: list[tuple[int, Hit]] = []
    words: list[set[str]] = []
    used = 0
    per_document: dict[str, int] = {}
    several = len({hit.chunk.document_id for hit in hits}) > 1

    def take(rank: int, hit: Hit) -> None:
        nonlocal used
        chosen.append((rank, hit))
        used += hit.chunk.token_count
        document_id = hit.chunk.document_id
        per_document[document_id] = per_document.get(document_id, 0) + hit.chunk.token_count

    postponed: list[tuple[int, Hit]] = []
    for rank, hit in enumerate(hits):
        own = set(re.findall(r"\w+", hit.chunk.text.lower()))
        if any(_overlap(own, other) >= _SAME_TEXT for other in words):
            context.duplicates += 1
            continue
        words.append(own)
        share = per_document.get(hit.chunk.document_id, 0) + hit.chunk.token_count
        if several and per_document and share > max_tokens * _DOCUMENT_SHARE:
            postponed.append((rank, hit))
        elif used + hit.chunk.token_count <= max_tokens:
            take(rank, hit)
        else:
            context.over_budget += 1
    for rank, hit in postponed:  # room that no other document needed
        if used + hit.chunk.token_count <= max_tokens:
            take(rank, hit)
        else:
            context.over_budget += 1

    context.passages = _join_neighbours(chosen)
    return context


def _overlap(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a or b else 1.0


def _join_neighbours(chosen: list[tuple[int, Hit]]) -> list[Passage]:
    passages: list[Passage] = []
    in_order = sorted(chosen, key=lambda item: (item[1].chunk.document_id, item[1].chunk.index))
    for rank, hit in in_order:
        chunk = hit.chunk
        last = passages[-1] if passages else None
        previous = last.chunks[-1] if last else None
        if (
            last
            and last.document_id == chunk.document_id
            and chunk.index == previous.index + 1
            and chunk.section_path == previous.section_path
        ):
            overlap = previous.char_end - chunk.char_start
            # Chunks are slices of the same text, so an overlap can be cut exactly.
            last.text += chunk.text[overlap:] if overlap > 0 else f"\n{chunk.text}"
            last.chunks.append(chunk)
            last.rank = min(last.rank, rank)
        else:
            passages.append(
                Passage(chunk.document_id, hit.document_name, [chunk], chunk.text, rank)
            )
    return sorted(passages, key=lambda passage: passage.rank)
