"""Checks on an uploaded file before anything tries to parse it.

The file name and the MIME type sent by the browser are both chosen by the uploader, so
the content decides what the file is and the other two only have to agree with it.
"""

import re
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath

from app.errors import TooLarge, UnsupportedType, ValidationFailed
from app.ingestion.extractors.plain import decode_text
from app.ingestion.models import FileType

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

EXTENSIONS: dict[str, FileType] = {
    ".pdf": FileType.PDF,
    ".docx": FileType.DOCX,
    ".txt": FileType.TXT,
    ".md": FileType.MARKDOWN,
    ".markdown": FileType.MARKDOWN,
}

CANONICAL_MIME: dict[FileType, str] = {
    FileType.PDF: "application/pdf",
    FileType.DOCX: DOCX_MIME,
    FileType.TXT: "text/plain",
    FileType.MARKDOWN: "text/markdown",
}

_GENERIC_MIMES = {"", "application/octet-stream", "binary/octet-stream"}
_ACCEPTED_MIMES: dict[FileType, set[str]] = {
    FileType.PDF: {"application/pdf", "application/x-pdf"},
    FileType.DOCX: {DOCX_MIME, "application/zip", "application/x-zip-compressed"},
    FileType.TXT: {"text/plain"},
    FileType.MARKDOWN: {"text/markdown", "text/x-markdown", "text/plain"},
}

_MAX_ZIP_ENTRIES = 10_000


def safe_filename(raw: str | None) -> str:
    """A display name with no path and no control characters. Never used as a disk path."""
    name = PurePosixPath((raw or "").replace("\\", "/")).name
    name = "".join(c for c in name if unicodedata.category(c)[0] != "C")
    name = re.sub(r"\s+", " ", name).strip()
    if len(name) > 200:
        suffix = PurePosixPath(name).suffix[:20]
        name = name[: 200 - len(suffix)] + suffix
    if not name or name in {".", ".."}:
        raise ValidationFailed("invalid_filename", "The file has no usable name.")
    return name


def file_type_for(filename: str, declared_mime: str | None) -> FileType:
    file_type = EXTENSIONS.get(PurePosixPath(filename).suffix.lower())
    if file_type is None:
        raise UnsupportedType(
            "unsupported_type",
            f"This file type is not supported. Use one of: {', '.join(EXTENSIONS)}.",
        )
    mime = (declared_mime or "").split(";")[0].strip().lower()
    if mime not in _GENERIC_MIMES and mime not in _ACCEPTED_MIMES[file_type]:
        raise UnsupportedType(
            "mime_mismatch", f"The file is named {file_type.value} but was sent as {mime}."
        )
    return file_type


def validate_content(path: Path, file_type: FileType, max_unpacked_bytes: int) -> None:
    if path.stat().st_size == 0:
        raise ValidationFailed("empty_file", "The file is empty.")
    if file_type is FileType.PDF:
        with path.open("rb") as handle:
            if b"%PDF-" not in handle.read(1024):
                raise _mismatch("PDF")
    elif file_type is FileType.DOCX:
        _validate_docx(path, max_unpacked_bytes)
    else:
        decode_text(path.read_bytes())


def _mismatch(kind: str) -> UnsupportedType:
    return UnsupportedType("content_mismatch", f"The file content is not a valid {kind} file.")


def _validate_docx(path: Path, max_unpacked_bytes: int) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
    except (zipfile.BadZipFile, ValueError, NotImplementedError) as exc:
        raise _mismatch("DOCX") from exc
    names = {entry.filename for entry in entries}
    if "[Content_Types].xml" not in names or "word/document.xml" not in names:
        raise _mismatch("DOCX")
    if any(name.lower().endswith("vbaproject.bin") for name in names):
        raise UnsupportedType("macros_not_allowed", "Word files with macros are not accepted.")
    # zipfile never reads past the declared size, so the declared total is a real limit.
    unpacked = sum(entry.file_size for entry in entries)
    if len(entries) > _MAX_ZIP_ENTRIES or unpacked > max_unpacked_bytes:
        raise TooLarge("unpacked_too_large", "The document is too large once unpacked.")
