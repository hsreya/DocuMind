import time

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.fakes import FakeEmbedder, FakeLanguageModel, FakeReranker


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        allowed_hosts=["testserver"],
        max_upload_mb=1,
        max_unpacked_mb=2,
    )


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def reranker() -> FakeReranker:
    return FakeReranker()


@pytest.fixture
def llm() -> FakeLanguageModel:
    return FakeLanguageModel()


@pytest.fixture
def client(settings, embedder, reranker, llm):
    with TestClient(create_app(settings, embedder, reranker, llm)) as client:
        yield client


@pytest.fixture
def upload(client):
    def _upload(name: str, content: bytes, mime: str = "application/octet-stream"):
        return client.post("/api/documents/upload", files={"file": (name, content, mime)})

    return _upload


@pytest.fixture
def wait(client):
    def _wait(document_id: str, timeout: float = 60) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            document = client.get(f"/api/documents/{document_id}").json()
            if document["status"] == "failed" or (
                document["status"] == "ready" and document["index_status"] in {"indexed", "failed"}
            ):
                return document
            time.sleep(0.05)
        raise AssertionError("The document was not processed in time.")

    return _wait
