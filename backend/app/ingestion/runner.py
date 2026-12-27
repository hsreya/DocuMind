"""Runs extraction in a separate process.

Parsers work on untrusted files. In a child process, a crash or an endless loop costs one
document instead of the API, and a timeout can stop it for real, which a thread cannot do.
"""

import json
import multiprocessing
from multiprocessing.connection import Connection
from pathlib import Path

from app.errors import DocuMindError, ExtractionFailed
from app.ingestion.models import ExtractedDocument, ExtractionOptions, FileType


def extract_document(
    path: Path, file_type: FileType, options: ExtractionOptions
) -> ExtractedDocument:
    """Extract in the current process. Use `extract_isolated` for uploaded files."""
    from app.ingestion.extractors import docx, pdf, plain
    from app.ingestion.quality import finalise

    extractors = {
        FileType.PDF: pdf.extract,
        FileType.DOCX: docx.extract,
        FileType.TXT: plain.extract_text,
        FileType.MARKDOWN: plain.extract_markdown,
    }
    return finalise(extractors[file_type](path, options))


def _child(connection: Connection, path: str, file_type: str, options: str) -> None:
    try:
        document = extract_document(
            Path(path), FileType(file_type), ExtractionOptions.model_validate_json(options)
        )
        connection.send_bytes(b"D" + document.model_dump_json().encode("utf-8", "replace"))
    except DocuMindError as exc:
        connection.send_bytes(b"E" + json.dumps([exc.code, exc.message]).encode())
    finally:
        connection.close()


def extract_isolated(
    path: Path, file_type: FileType, options: ExtractionOptions, timeout: float
) -> ExtractedDocument:
    # "spawn" behaves the same on Windows, macOS and Linux and shares no state.
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=_child,
        args=(sender, str(path), file_type.value, options.model_dump_json()),
        daemon=True,
    )
    try:
        process.start()
        sender.close()
        if not receiver.poll(timeout):
            raise ExtractionFailed(
                "extraction_timeout", f"Reading the file took longer than {timeout:g} seconds."
            )
        payload = receiver.recv_bytes()
    except EOFError as exc:  # the child died without sending a result
        raise ExtractionFailed(
            "extraction_crashed", "The file could not be read. It may be damaged."
        ) from exc
    finally:
        receiver.close()
        if process.pid is not None:
            process.join(1)
            if process.is_alive():
                process.kill()
                process.join()

    if payload[:1] == b"E":
        code, message = json.loads(payload[1:])
        raise ExtractionFailed(code, message)
    return ExtractedDocument.model_validate_json(payload[1:])
