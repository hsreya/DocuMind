"""Token counting for chunk sizes.

This is an estimate. Phase 2 replaces it with the tokenizer of the embedding model that is
chosen there. The name is stored with each document, so counts from different counters are
never confused.
"""

import re
from bisect import bisect_left, bisect_right

TOKEN_COUNTER = "estimate-v1"  # noqa: S105 (a counter name, not a secret)

_CJK = "\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uac00-\ud7af"
# Long words count as several tokens, and each Chinese, Japanese or Korean character as one.
_TOKEN = re.compile(rf"[{_CJK}]|(?:(?![{_CJK}])\w){{1,8}}|[^\w\s]")


class TokenIndex:
    """Token positions of one text. Counts any range without scanning the text again."""

    def __init__(self, text: str):
        self.spans = [match.span() for match in _TOKEN.finditer(text)]
        self._starts = [start for start, _ in self.spans]
        self._ends = [end for _, end in self.spans]

    def count(self, start: int, end: int) -> int:
        """Tokens that overlap the range [start, end)."""
        return max(0, bisect_left(self._starts, end) - bisect_right(self._ends, start))


def count_tokens(text: str) -> int:
    return len(TokenIndex(text).spans)
