"""Chunking strategies.

All strategies work on one string, the blocks joined by blank lines, and return character
ranges in it. Pages, lines and sections are then looked up from the blocks each range
covers. This way no strategy can lose or invent a location.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from app.chunking.models import Chunk, ChunkingConfig, ChunkingStrategy
from app.chunking.tokens import TokenIndex
from app.ingestion.models import Block, BlockType

SEPARATOR = "\n\n"
Span = tuple[int, int]


@dataclass
class _Source:
    text: str
    blocks: list[Block]
    spans: list[Span]  # position of each block in `text`
    tokens: TokenIndex

    @classmethod
    def from_blocks(cls, blocks: list[Block]) -> "_Source":
        spans, position = [], 0
        for block in blocks:
            spans.append((position, position + len(block.text)))
            position += len(block.text) + len(SEPARATOR)
        text = SEPARATOR.join(block.text for block in blocks)
        return cls(text, blocks, spans, TokenIndex(text))


def chunk_blocks(blocks: list[Block], config: ChunkingConfig) -> list[Chunk]:
    if not blocks:
        return []
    source = _Source.from_blocks(blocks)
    spans = _STRATEGIES[config.strategy](source, config)
    chunks: list[Chunk] = []
    for start, end in spans:
        trimmed = _trim(source.text, start, end)
        if trimmed:
            chunks.append(_make_chunk(source, len(chunks), *trimmed))
    return chunks


def _trim(text: str, start: int, end: int) -> Span | None:
    piece = text[start:end]
    if not piece.strip():
        return None
    return start + len(piece) - len(piece.lstrip()), end - len(piece) + len(piece.rstrip())


def _make_chunk(source: _Source, index: int, start: int, end: int) -> Chunk:
    covered = [i for i, (first, last) in enumerate(source.spans) if first < end and last > start]
    blocks = [source.blocks[i] for i in covered]
    pages = [block.page_number for block in blocks if block.page_number is not None]
    # Leading headings only introduce the content, so the first real block names the section.
    content = next((b for b in blocks if b.type is not BlockType.HEADING), blocks[-1])

    context = [" > ".join(content.section_path)] if content.section_path else []
    first_block = blocks[0]
    starts_inside = start > source.spans[covered[0]][0]
    if first_block.type is BlockType.TABLE and first_block.table_header and starts_inside:
        context.append(first_block.table_header)

    line_start, line_end = _lines(source, covered, start, end)
    return Chunk(
        index=index,
        text=source.text[start:end],
        context="\n".join(context),
        char_start=start,
        char_end=end,
        block_start=covered[0],
        block_end=covered[-1],
        page_start=min(pages, default=None),
        page_end=max(pages, default=None),
        line_start=line_start,
        line_end=line_end,
        section_path=content.section_path,
        token_count=source.tokens.count(start, end),
    )


def _lines(source: _Source, covered: list[int], start: int, end: int):
    first, last = source.blocks[covered[0]], source.blocks[covered[-1]]
    if first.line_start is None or last.line_start is None or last.line_end is None:
        return None, None
    line_start = first.line_start
    line_end = last.line_end
    # Paragraph text keeps the line breaks of the file. Headings do not, and are one unit.
    if first.type is not BlockType.HEADING:
        line_start += source.text.count("\n", source.spans[covered[0]][0], start)
    if last.type is not BlockType.HEADING:
        line_end = last.line_start + source.text.count("\n", source.spans[covered[-1]][0], end)
    return line_start, line_end


# --- strategies ---------------------------------------------------------------------------


def _fixed(source: _Source, config: ChunkingConfig) -> list[Span]:
    """Equal token windows. The simple baseline that the others should beat."""
    tokens = source.tokens.spans
    step = config.chunk_size - config.chunk_overlap
    spans = []
    for first in range(0, len(tokens), step):
        window = tokens[first : first + config.chunk_size]
        spans.append((window[0][0], window[-1][1]))
        if first + config.chunk_size >= len(tokens):
            break
    return spans


def _recursive(source: _Source, config: ChunkingConfig) -> list[Span]:
    """Split at the largest separator that gives small enough pieces."""
    pieces = _split_recursive(source, (0, len(source.text)), config.chunk_size)
    return _pack(source, pieces, config)


def _sentence(source: _Source, config: ChunkingConfig) -> list[Span]:
    """Whole sentences, packed up to the size limit."""
    pieces: list[Span] = []
    for block, span in zip(source.blocks, source.spans, strict=True):
        pieces.extend(_split_block(source, block, span, config.chunk_size, always=True))
    return _pack(source, pieces, config)


def _structure(source: _Source, config: ChunkingConfig) -> list[Span]:
    """Never mix sections, and keep paragraphs, lists and tables whole when they fit."""
    spans: list[Span] = []
    for group in _sections(source.blocks):
        pieces: list[Span] = []
        for index in group:
            pieces.extend(
                _split_block(source, source.blocks[index], source.spans[index], config.chunk_size)
            )
        spans.extend(_pack(source, pieces, config))
    return spans


_STRATEGIES: dict[ChunkingStrategy, Callable[[_Source, ChunkingConfig], list[Span]]] = {
    ChunkingStrategy.FIXED: _fixed,
    ChunkingStrategy.RECURSIVE: _recursive,
    ChunkingStrategy.SENTENCE: _sentence,
    ChunkingStrategy.STRUCTURE: _structure,
}


# --- helpers ------------------------------------------------------------------------------


def _sections(blocks: list[Block]) -> Iterable[list[int]]:
    """Group blocks by section. A heading with no text of its own joins the next section."""
    group: list[int] = []
    has_content = False
    for index, block in enumerate(blocks):
        if block.type is BlockType.HEADING and has_content:
            yield group
            group, has_content = [], False
        group.append(index)
        has_content = has_content or block.type is not BlockType.HEADING
    if group:
        yield group


_SENTENCE_END = re.compile(r"[.!?][\"'”’)\]]*\s+|[。！？]")
_ABBREVIATION = re.compile(
    r"(?:\b(?:mr|mrs|ms|dr|prof|sr|jr|st|vs|etc|inc|ltd|co|corp|no|nos|fig|figs|eq|sec|art|"
    r"vol|pp|p|al|approx|dept|e\.g|i\.e|cf)|\b[a-z])\.$",
    re.IGNORECASE,
)


def _split_sentences(text: str, span: Span) -> list[Span]:
    start, end = span
    pieces: list[Span] = []
    for match in _SENTENCE_END.finditer(text, start, end):
        before = text[max(start, match.start() - 12) : match.start() + 1]
        following = text[match.end() : match.end() + 1]
        if match[0][0] == "." and (_ABBREVIATION.search(before) or following.islower()):
            continue
        pieces.append((start, match.end()))
        start = match.end()
    if start < end:
        pieces.append((start, end))
    return pieces


def _split_at(text: str, span: Span, separator: str) -> list[Span]:
    pieces, start = [], span[0]
    while (found := text.find(separator, start, span[1])) != -1:
        pieces.append((start, found + len(separator)))
        start = found + len(separator)
    if start < span[1]:
        pieces.append((start, span[1]))
    return pieces


def _split_recursive(
    source: _Source, span: Span, limit: int, separators: tuple[str, ...] = ("\n\n", "\n", ". ", " ")
) -> list[Span]:
    if source.tokens.count(*span) <= limit:
        return [span]
    if not separators:
        return _split_tokens(source, span, limit)
    pieces = []
    for piece in _split_at(source.text, span, separators[0]):
        pieces.extend(_split_recursive(source, piece, limit, separators[1:]))
    return pieces


def _split_tokens(source: _Source, span: Span, limit: int) -> list[Span]:
    """Last resort for text with no spaces, such as a long URL or encoded data."""
    inside = [t for t in source.tokens.spans if t[0] < span[1] and t[1] > span[0]]
    starts = [max(inside[i][0], span[0]) for i in range(0, len(inside), limit)]
    starts[0] = span[0]
    return list(zip(starts, [*starts[1:], span[1]], strict=True))


def _split_block(
    source: _Source, block: Block, span: Span, limit: int, always: bool = False
) -> list[Span]:
    if source.tokens.count(*span) <= limit and not (always and block.type is BlockType.PARAGRAPH):
        return [span]
    if block.type in {BlockType.TABLE, BlockType.CODE, BlockType.LIST}:
        pieces = _split_at(source.text, span, "\n")  # rows, code lines and items stay whole
    else:
        pieces = _split_sentences(source.text, span)
    return [part for piece in pieces for part in _split_recursive(source, piece, limit)]


def _pack(source: _Source, pieces: list[Span], config: ChunkingConfig) -> list[Span]:
    """Join neighbouring pieces up to the limit, repeating whole pieces as overlap."""
    count = source.tokens.count
    spans: list[Span] = []
    first = 0
    for index in range(len(pieces)):
        if index == first or count(pieces[first][0], pieces[index][1]) <= config.chunk_size:
            continue
        spans.append((pieces[first][0], pieces[index - 1][1]))
        start = index
        while (
            start - 1 > first
            and count(pieces[start - 1][0], pieces[index - 1][1]) <= config.chunk_overlap
            and count(pieces[start - 1][0], pieces[index][1]) <= config.chunk_size
        ):
            start -= 1
        first = start
    if pieces:
        spans.append((pieces[first][0], pieces[-1][1]))
    return spans
