"""The test library: real documents with questions whose answers are known."""

import hashlib
import json
import re
import tempfile
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.main import create_app
from app.models import Document, DocumentChunk

HERE = Path(__file__).parent


@dataclass
class Library:
    client: TestClient
    questions: list[dict]
    answers: list[set[str]]  # the ids of the correct chunks for every question
    unanswerable: list[str]
    documents: int
    embedding_ms: float


@contextmanager
def open_library(**options) -> Iterator[Library]:
    """A temporary library with the test documents. `options` are settings of the app."""
    data = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    files = {name: source["file"] for name, source in data["documents"].items()}
    paths = [fetch(source) for source in data["documents"].values()]
    # On Windows, SQLite may release its files a moment after the app has stopped.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        settings = Settings(data_dir=Path(folder), allowed_hosts=["testserver"], **options)
        with TestClient(create_app(settings)) as client:
            embedding_ms = add_documents(client, paths)
            answers = find_answers(client, data["questions"], files)
            yield Library(
                client, data["questions"], answers, data["unanswerable"], len(paths), embedding_ms
            )


def fetch(source: dict) -> Path:
    path = HERE / "documents" / source["file"]
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        with urllib.request.urlopen(source["url"], timeout=60) as response:  # noqa: S310
            path.write_bytes(response.read())
    if hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
        raise SystemExit(f"{path} is not the expected file. The results would not be comparable.")
    return path


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def add_documents(client: TestClient, paths: list[Path]) -> int:
    """Uploads the files, waits until they are indexed and returns the time spent embedding."""
    for path in paths:
        response = client.post(
            "/api/documents/upload", files={"file": (path.name, path.read_bytes())}
        )
        response.raise_for_status()
    while True:
        documents = client.get("/api/documents").json()["items"]
        for document in documents:
            if document["error_message"] or document["index_error"]:
                raise SystemExit(document["error_message"] or document["index_error"])
        if all(document["index_status"] == "indexed" for document in documents):
            return sum(document["timings_ms"]["embedding"] for document in documents)
        time.sleep(0.2)


def find_answers(client: TestClient, questions: list[dict], files: dict[str, str]) -> list[set]:
    """The ids of the correct chunks for every question."""
    with client.app.state.search.sessions() as session:
        chunks = [
            (filename, chunk_id, normalise(text))
            for filename, chunk_id, text in session.execute(
                select(Document.filename, DocumentChunk.id, DocumentChunk.text).join(
                    DocumentChunk, DocumentChunk.document_id == Document.id
                )
            )
        ]
    answers = [
        {
            chunk_id
            for filename, chunk_id, text in chunks
            if filename == files[item["document"]]
            and any(proof in text for proof in item["evidence"])
        }
        for item in questions
    ]
    missing = [q["question"] for q, found in zip(questions, answers, strict=True) if not found]
    if missing:
        raise SystemExit("No chunk contains the evidence for:\n  " + "\n  ".join(missing))
    return answers
