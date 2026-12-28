"""Keyword search with BM25, using the full-text index built into SQLite."""

import re

from sqlalchemy import column, func, literal_column, select, table
from sqlalchemy.orm import Session

from app.models import Document, DocumentChunk

_INDEX = table("chunk_search", column("rowid"))

# Words that appear in almost every passage. BM25 gives them little weight, but searching for
# them would still make nearly every passage a candidate.
_STOP_WORDS_TEXT = """
a about all also am an and any are as at be because been but by can could did do does for from had
has have how i if in into is it its may me might much must my no not of on or our shall should so
some such than that the their them then there these they this those to under us was we were what
when where which who whom whose why will with would you your
"""
_STOP_WORDS = frozenset(_STOP_WORDS_TEXT.split())


def extract_terms(query: str) -> list[str]:
    """The words worth searching for. Text in double quotes is kept together as a phrase."""
    terms: list[str] = []
    for phrase, word in re.findall(r'"([^"]+)"|(\w+)', query.lower()):
        words = re.findall(r"\w+", phrase or word)
        if len(words) > 1 or (words and phrase):
            terms.append(" ".join(words))
        elif words and words[0] not in _STOP_WORDS:
            terms.append(words[0])
    if not terms:  # such as "To be or not to be"
        terms = re.findall(r"\w+", query.lower())
    return list(dict.fromkeys(terms))[:64]


def keyword_search(
    session: Session, terms: list[str], limit: int, conditions: list
) -> list[tuple[str, float]]:
    """Chunk ids with their BM25 score, best first. Any term may match, more is better."""
    if not terms:
        return []
    # Terms hold only word characters and spaces, and quoting makes FTS5 read them as text.
    expression = " OR ".join(f'"{term}"' for term in terms)
    # SQLite returns BM25 as a negative number, so that ascending order is best first.
    score = func.bm25(literal_column("chunk_search"), 1.0, 0.5)
    rows = session.execute(
        select(DocumentChunk.id, score.label("score"))
        .select_from(_INDEX)
        .join(DocumentChunk, DocumentChunk.key == _INDEX.c.rowid)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(literal_column("chunk_search").op("MATCH")(expression), *conditions)
        .order_by("score", DocumentChunk.key)
        .limit(limit)
    )
    return [(row.id, -row.score) for row in rows]
