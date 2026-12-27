"""Token positions, used to measure chunks.

Chunks are measured with the tokenizer of the embedding model, because that model cuts off
anything beyond its limit. The estimate below is only used while the model is unavailable, and
such documents are chunked again as soon as it is there.
"""

import re
from bisect import bisect_left, bisect_right
from typing import Protocol

Span = tuple[int, int]


class Tokenizer(Protocol):
    name: str  # stored with each document, so different counts are never confused

    def spans(self, text: str) -> list[Span]:
        """The character range of every token, in order."""
        ...


_CJK = "\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uac00-\ud7af"
# Long words count as several tokens, and each Chinese, Japanese or Korean character as one.
_TOKEN = re.compile(rf"[{_CJK}]|(?:(?![{_CJK}])\w){{1,8}}|[^\w\s]")


class EstimateTokenizer:
    name = "estimate-v1"

    def spans(self, text: str) -> list[Span]:
        return [match.span() for match in _TOKEN.finditer(text)]


ESTIMATE = EstimateTokenizer()


class TokenIndex:
    """Token positions of one text. Counts any range without scanning the text again."""

    def __init__(self, text: str, tokenizer: Tokenizer = ESTIMATE):
        self.spans = tokenizer.spans(text)
        self._starts = [start for start, _ in self.spans]
        self._ends = [end for _, end in self.spans]

    def count(self, start: int, end: int) -> int:
        """Tokens that overlap the range [start, end)."""
        return max(0, bisect_left(self._starts, end) - bisect_right(self._ends, start))
