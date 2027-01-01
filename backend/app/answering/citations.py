"""Reads citations out of an answer while it is being written, and checks their quotes."""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

_QUOTE = '"“”„'
_NUMBER = re.compile(r"[\s,;]*(\d{1,3})(?!\d)\s*:?\s*")
_QUOTE_END = re.compile(rf"[{_QUOTE}](?=\s*(?:\]|[,;]\s*\d|\d{{1,3}}\s*:?\s*[{_QUOTE}]))")
_POSSIBLE_START = re.compile(r"\[\s*(?:\d|$)")
_LONGEST = 1200


@dataclass(frozen=True)
class Marker:
    """A citation as the model wrote it."""

    number: int
    quote: str | None


def parse(pieces: Iterable[str]) -> Iterator[str | Marker]:
    """Splits streamed text into text and citations. Holds back what may become a citation."""
    held = ""
    for piece in pieces:
        text = ""
        for char in piece:
            if not held:
                if char == "[":
                    held = char
                else:
                    text += char
                continue
            held += char
            markers = _read(held) if char == "]" else None
            if markers:
                if text:
                    yield text
                    text = ""
                yield from markers
                held = ""
            elif (
                not _POSSIBLE_START.match(held)
                or len(held) > _LONGEST
                or (char == "]" and not any(quote in held for quote in _QUOTE))
            ):
                text += held
                held = ""
        if text:
            yield text
    if held:
        # A citation that was never closed. Its number still says which passage was meant.
        found = _NUMBER.match(held, 1)
        yield Marker(int(found[1]), None) if found else held


def _read(text: str) -> list[Marker] | None:
    """The citations in a complete pair of brackets, or nothing when it is something else."""
    markers: list[Marker] = []
    place = 1
    while found := _NUMBER.match(text, place):
        place = found.end()
        quote = None
        if text[place] in _QUOTE:
            end = _QUOTE_END.search(text, place + 1)
            if not end:
                return None
            quote = text[place + 1 : end.start()].strip() or None
            place = end.end()
        markers.append(Marker(int(found[1]), quote))
    return markers if text[place:].strip() == "]" else None


def find_quote(quote: str, text: str) -> tuple[int, int] | None:
    """Where the quote stands in the text. The words must be the same, in the same order.

    Spacing, case and punctuation may differ, because models tidy them up, and because PDF text
    has stray hyphens such as "Trace- Monkey". Signs that change a number still count.
    """
    words = re.findall(r"\w+", quote)
    if len(words) < 2 and not (len("".join(words)) >= 4 and re.search(r"\d", quote)):
        return None  # A single word proves nothing, unless it is a code or a number.
    wanted, _ = _essence(quote)
    essence, places = _essence(text)
    start = essence.find(wanted)
    while start >= 0:
        first, last = places[start], places[start + len(wanted) - 1]
        # Whole words only, so that "5 days" is not found in "15 days" or "2.5 days".
        if not _joined(text, first - 1, first) and not _joined(text, last, last + 1):
            return first, last + 1
        start = essence.find(wanted, start + 1)
    return None


def _joined(text: str, left: int, right: int) -> bool:
    """Whether two neighbouring places belong to one word or one number."""
    if left < 0 or right >= len(text):
        return False
    if text[left].isalnum() and text[right].isalnum():
        return True
    return bool(
        re.match(r"\d[.,]\d", text[left - 1 : left + 2] if left else "")
        or re.match(r"\d[.,]\d", text[left : left + 3])
    )


_DASHES = "‐‑‒–—−-"
# The point in "2.5", the dash in "1-2" and the minus in "-5"
_IN_NUMBER = re.compile(
    rf"(?<=\d)[.,:/](?=\d)|(?<=\d)[{_DASHES}](?=\s?\d)|(?<![\w{_DASHES}])[{_DASHES}](?=\d)"
)


def _essence(text: str) -> tuple[str, list[int]]:
    """The letters, digits and signs that carry meaning, with the original place of each."""
    kept = {found.start() for found in _IN_NUMBER.finditer(text)}
    chars: list[str] = []
    places: list[int] = []
    for place, char in enumerate(text):
        if char.isalnum() or char in "%$€£₹<>=+" or place in kept:
            for lower in ("-" if char in _DASHES else char).lower():
                chars.append(lower)
                places.append(place)
    return "".join(chars), places
