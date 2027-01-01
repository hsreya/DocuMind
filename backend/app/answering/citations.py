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
    """Where the quote stands in the text. Only spacing, case and typography may differ."""
    wanted, _ = _simplify(quote.strip().strip(".…,;:").strip())
    words = re.findall(r"\w+", wanted)
    if len(words) < 2 and not (len(wanted) >= 4 and re.search(r"\d", wanted)):
        return None  # A single word proves nothing, unless it is a code or a number.
    simple, places = _simplify(text)
    # Whole words only, so that "5 days" is not found in "15 days".
    found = re.search(rf"(?<!\w){re.escape(wanted)}(?!\w)", simple)
    if not found:
        return None
    return places[found.start()], places[found.end() - 1] + 1


_SAME = str.maketrans(
    {**dict.fromkeys("‘’‚‛′`´", "'"), **dict.fromkeys("“”„‟″", '"'), **dict.fromkeys("‐‑‒–—−", "-")}
)


def _simplify(text: str) -> tuple[str, list[int]]:
    """Lower case, plain quotes and dashes, no spaces beside dashes, single spaces elsewhere.

    Also returns the original place of every character that is left.
    """
    chars: list[str] = []
    places: list[int] = []
    for place, original in enumerate(text):
        char = original.translate(_SAME)
        if char.isspace():
            if chars and chars[-1] not in " -":
                chars.append(" ")
                places.append(place)
            continue
        if char == "-" and chars and chars[-1] == " ":
            chars.pop()
            places.pop()
        for lower in char.lower():
            chars.append(lower)
            places.append(place)
    if chars and chars[-1] == " ":
        chars.pop()
        places.pop()
    return "".join(chars), places
