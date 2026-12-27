import itertools

import pytest
from pydantic import ValidationError

from app.chunking.chunker import SEPARATOR, chunk_blocks
from app.chunking.models import ChunkingConfig, ChunkingStrategy
from app.chunking.tokens import TokenIndex
from app.ingestion.models import Block, BlockType
from app.ingestion.text import table_to_markdown
from tests.fakes import FakeEmbedder

STRATEGIES = list(ChunkingStrategy)


def heading(text, page=1, path=None):
    return Block(
        type=BlockType.HEADING, text=text, level=1, page_number=page, section_path=path or [text]
    )


def paragraph(text, page=1, path=()):
    return Block(type=BlockType.PARAGRAPH, text=text, page_number=page, section_path=list(path))


def long_text(name, sentences=30):
    return " ".join(f"Sentence {i} of {name} has a few plain words." for i in range(sentences))


@pytest.fixture
def blocks():
    return [
        heading("Alpha", 1),
        paragraph(long_text("alpha"), 1, ["Alpha"]),
        paragraph(long_text("more"), 2, ["Alpha"]),
        heading("Beta", 3),
        paragraph(long_text("beta"), 3, ["Beta"]),
        paragraph("x" * 3000, 4, ["Beta"]),
    ]


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_every_strategy_respects_the_basic_guarantees(blocks, strategy):
    config = ChunkingConfig(strategy=strategy, chunk_size=80, chunk_overlap=20)
    chunks = chunk_blocks(blocks, config, embed=FakeEmbedder().embed_passages)
    text = SEPARATOR.join(block.text for block in blocks)

    covered = set()
    for chunk in chunks:
        assert chunk.text == text[chunk.char_start : chunk.char_end]
        assert 0 < chunk.token_count <= config.chunk_size
        covered.update(range(chunk.char_start, chunk.char_end))
        pages = {b.page_number for b in blocks[chunk.block_start : chunk.block_end + 1]}
        assert (chunk.page_start, chunk.page_end) == (min(pages), max(pages))
    assert [chunk.index for chunk in chunks] == list(range(len(chunks)))
    missing = "".join(text[i] for i in range(len(text)) if i not in covered)
    assert missing.strip() == "", "no text may be lost"


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_overlap_repeats_a_limited_amount(blocks, strategy):
    config = ChunkingConfig(strategy=strategy, chunk_size=80, chunk_overlap=20)
    embed = FakeEmbedder().embed_passages
    chunks = chunk_blocks(blocks, config, embed=embed)
    index = TokenIndex(SEPARATOR.join(block.text for block in blocks))
    overlaps = [
        index.count(b.char_start, a.char_end) if b.char_start < a.char_end else 0
        for a, b in itertools.pairwise(chunks)
    ]
    assert any(overlaps)
    assert max(overlaps) <= config.chunk_overlap

    none = chunk_blocks(
        blocks, ChunkingConfig(strategy=strategy, chunk_size=80, chunk_overlap=0), embed=embed
    )
    assert all(a.char_end <= b.char_start for a, b in itertools.pairwise(none))


def test_structure_never_mixes_sections(blocks):
    for chunk in chunk_blocks(blocks, ChunkingConfig(chunk_size=80, chunk_overlap=20)):
        paths = {tuple(b.section_path) for b in blocks[chunk.block_start : chunk.block_end + 1]}
        assert len(paths) == 1
        assert chunk.context == chunk.section_path[0]


def test_structure_keeps_a_heading_with_the_text_below_it():
    chapter = heading("2 Methods")
    section = Block(
        type=BlockType.HEADING, text="2.1 Data", level=2, section_path=["2 Methods", "2.1 Data"]
    )
    body = paragraph("We used surveys.", path=section.section_path)
    (chunk,) = chunk_blocks([chapter, section, body], ChunkingConfig())
    assert chunk.section_path == ["2 Methods", "2.1 Data"]
    assert chunk.text.startswith("2 Methods")


def test_split_table_keeps_rows_whole_and_carries_its_header():
    rows = [["Name", "Value"], *([f"item {i}", str(i)] for i in range(60))]
    text, header = table_to_markdown(rows)
    table = Block(type=BlockType.TABLE, text=text, table_header=header, section_path=["Data"])
    chunks = chunk_blocks([table], ChunkingConfig(chunk_size=100, chunk_overlap=0))
    assert len(chunks) > 1
    for chunk in chunks:
        assert all(line.startswith("|") and line.endswith("|") for line in chunk.text.split("\n"))
    assert header not in chunks[0].context
    assert all(header in chunk.context for chunk in chunks[1:])


def test_sentences_are_not_cut_at_abbreviations():
    text = "Dr. Rao met Acme Inc. on 3.5 acres, e.g. the farm. " * 20
    config = ChunkingConfig(strategy=ChunkingStrategy.SENTENCE, chunk_size=60, chunk_overlap=0)
    for chunk in chunk_blocks([paragraph(text.strip())], config):
        assert chunk.text.startswith("Dr. Rao")
        assert chunk.text.endswith("the farm.")


def test_line_numbers_follow_the_chunk():
    lines = [f"Line {i} ends here." for i in range(1, 101)]
    block = Block(type=BlockType.PARAGRAPH, text="\n".join(lines), line_start=11, line_end=110)
    for chunk in chunk_blocks([block], ChunkingConfig(chunk_size=60, chunk_overlap=10)):
        assert chunk.text.split("\n")[0] == lines[chunk.line_start - 11]
        assert chunk.text.split("\n")[-1] == lines[chunk.line_end - 11]


def test_token_counting():
    assert len(TokenIndex("Hello, world!").spans) == 4
    assert len(TokenIndex("internationalisation").spans) == 3
    assert len(TokenIndex("東京都").spans) == 3
    index = TokenIndex("one two three")
    assert index.count(4, 7) == 1
    assert index.count(3, 4) == 0


def test_no_blocks_give_no_chunks():
    assert chunk_blocks([], ChunkingConfig()) == []


def test_overlap_must_stay_below_half():
    with pytest.raises(ValidationError):
        ChunkingConfig(chunk_size=100, chunk_overlap=60)


def test_semantic_chunking_breaks_where_the_topic_changes():
    cats = " ".join(f"The cat number {i} purrs softly." for i in range(12))
    tax = " ".join(f"Revenue tax form {i} needs filing." for i in range(12))
    block = paragraph(f"{cats} {tax}")
    config = ChunkingConfig(strategy=ChunkingStrategy.SEMANTIC, chunk_size=300, chunk_overlap=0)
    chunks = chunk_blocks([block], config, embed=FakeEmbedder().embed_passages)
    assert any(chunk.text.startswith("Revenue tax form 0") for chunk in chunks)
    assert not any("purrs" in c.text and "Revenue" in c.text for c in chunks)
