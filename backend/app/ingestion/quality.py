"""Checks on extracted text, so that bad extraction is reported and not indexed silently."""

import unicodedata

from app.errors import ExtractionFailed
from app.ingestion.models import ExtractedDocument, ExtractionWarning
from app.ingestion.text import clean_text

_GARBLED_WARN = 0.05
_GARBLED_FAIL = 0.5


def finalise(document: ExtractedDocument) -> ExtractedDocument:
    """Clean every block, drop empty ones, then assess what is left."""
    removed = 0
    blocks = []
    for block in document.blocks:
        block.text, count = clean_text(block.text)
        removed += count
        block.section_path = [clean_text(title)[0] for title in block.section_path]
        if block.table_header:
            block.table_header = clean_text(block.table_header)[0]
        if block.text.strip():
            blocks.append(block)
    document.blocks = blocks
    if document.title:
        document.title = clean_text(document.title)[0][:500]
    if document.author:
        document.author = clean_text(document.author)[0][:500]

    text = "".join(block.text for block in blocks)
    if not any(char.isalnum() for char in text):
        raise ExtractionFailed("no_text", "No readable text was found in this document.")

    garbled = _garbled_ratio(text)
    document.metadata["garbled_ratio"] = round(garbled, 4)
    if garbled >= _GARBLED_FAIL:
        raise ExtractionFailed(
            "garbled_text", "The text in this file is encoded in a way that cannot be read."
        )
    if garbled >= _GARBLED_WARN:
        document.warnings.append(
            ExtractionWarning(
                code="garbled_text",
                message=f"About {garbled:.0%} of the characters could not be decoded.",
            )
        )
    if removed:
        document.metadata["hidden_characters_removed"] = removed
        document.warnings.append(
            ExtractionWarning(
                code="hidden_characters_removed",
                message=f"{removed} invisible characters were removed. They are sometimes "
                "used to hide instructions from readers.",
            )
        )
    return document


def _garbled_ratio(text: str) -> float:
    visible = [char for char in text if not char.isspace()]
    bad = sum(char == "\ufffd" or unicodedata.category(char) in {"Co", "Cn"} for char in visible)
    return bad / len(visible)
