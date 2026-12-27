"""Original files on disk, named by document id and never by the uploaded name."""

import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from app.errors import TooLarge
from app.ingestion.models import FileType

_CHUNK = 1024 * 1024


@dataclass
class ReceivedFile:
    path: Path
    size: int
    sha256: str


class FileStorage:
    def __init__(self, root: Path):
        self._files = root / "files"
        self._incoming = root / "incoming"
        self._files.mkdir(parents=True, exist_ok=True)
        self._incoming.mkdir(parents=True, exist_ok=True)
        for leftover in self._incoming.iterdir():  # from an upload cut off by a shutdown
            leftover.unlink(missing_ok=True)

    def receive(self, source: BinaryIO, max_bytes: int) -> ReceivedFile:
        """Copy an upload to a temporary file while hashing it and enforcing the limit."""
        digest = hashlib.sha256()
        size = 0
        handle, name = tempfile.mkstemp(dir=self._incoming)
        path = Path(name)
        try:
            with os.fdopen(handle, "wb") as target:
                while data := source.read(_CHUNK):
                    size += len(data)
                    if size > max_bytes:
                        raise TooLarge(
                            "file_too_large",
                            f"The file is larger than {max_bytes // (1024 * 1024)} MB.",
                        )
                    digest.update(data)
                    target.write(data)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return ReceivedFile(path, size, digest.hexdigest())

    def path_for(self, document_id: str, file_type: FileType) -> Path:
        return self._files / f"{document_id}.{file_type.value}"

    def keep(self, received: ReceivedFile, document_id: str, file_type: FileType) -> Path:
        target = self.path_for(document_id, file_type)
        os.replace(received.path, target)
        return target

    def delete(self, document_id: str, file_type: FileType) -> None:
        self.path_for(document_id, file_type).unlink(missing_ok=True)
