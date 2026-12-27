"""Text clean-up shared by all extractors."""

import re
import unicodedata

_KEEP = {"\n", "\t"}
# Joiners are needed by several scripts and by emoji, so they are not treated as hidden.
_JOINERS = {"\u200c", "\u200d"}


def clean_text(text: str) -> tuple[str, int]:
    """Remove characters a reader cannot see, and return how many were removed.

    Control characters break storage and search. Zero-width, bidirectional-override and
    tag characters can hide instructions from a person while a language model still reads
    them, so they never reach the index.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    kept: list[str] = []
    removed = 0
    for char in text:
        if char in _KEEP or char in _JOINERS:
            kept.append(char)
            continue
        category = unicodedata.category(char)
        if char in {"\x0b", "\x0c", "\u2028", "\u2029"}:
            kept.append("\n")
        elif char == "\xad":  # soft hyphen: a layout hint, not content
            continue
        elif category in {"Cc", "Cf"}:
            removed += 1
        else:
            kept.append(char)
    return "".join(kept), removed


def collapse_spaces(text: str) -> str:
    return re.sub(r"[ \t\u00a0]+", " ", text).strip()


def join_wrapped_lines(lines: list[str]) -> str:
    """Join the visual lines of one paragraph, undoing end-of-line hyphenation."""
    result = ""
    for raw in lines:
        line = collapse_spaces(raw)
        if not line:
            continue
        if re.search(r"[^\W\d_]-$", result) and line[0].islower():
            result = result[:-1] + line
        else:
            result = f"{result} {line}" if result else line
    return result


def table_to_markdown(rows: list[list[str]]) -> tuple[str, str]:
    """Render rows as a Markdown table. Returns (table, header lines)."""
    width = max(len(row) for row in rows)

    def render(row: list[str]) -> str:
        cells = [re.sub(r"\s+", " ", cell).strip().replace("|", "\\|") for cell in row]
        cells += [""] * (width - len(cells))
        return "| " + " | ".join(cells) + " |"

    header = render(rows[0]) + "\n|" + " --- |" * width
    return "\n".join([header, *(render(row) for row in rows[1:])]), header


class SectionTracker:
    """Tracks which headings enclose the current position."""

    def __init__(self) -> None:
        self._stack: list[tuple[int, str]] = []

    def enter(self, level: int, title: str) -> list[str]:
        while self._stack and self._stack[-1][0] >= level:
            self._stack.pop()
        self._stack.append((level, title))
        return self.path

    @property
    def path(self) -> list[str]:
        return [title for _, title in self._stack]
