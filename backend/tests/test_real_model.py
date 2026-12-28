"""Checks against the real models. Downloads about 220 MB on first use.

Run with the environment variable DOCUMIND_TEST_MODEL=1.
"""

import os

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.embeddings.embedder import SentenceTransformerEmbedder
from app.embeddings.models import EMBEDDING_MODELS
from app.main import create_app

pytestmark = pytest.mark.skipif(
    os.environ.get("DOCUMIND_TEST_MODEL") != "1", reason="DOCUMIND_TEST_MODEL is not set"
)


@pytest.fixture(scope="module")
def embedder():
    return SentenceTransformerEmbedder(EMBEDDING_MODELS[Settings(_env_file=None).embedding_model])


def test_tokens_and_vectors(embedder):
    tokenizer = embedder.load()
    text = "Café prices rose 3%."
    pieces = [text[start:end] for start, end in tokenizer.spans(text)]
    assert "".join(pieces) == text.replace(" ", "")

    vectors = embedder.embed_passages(["Cats purr.", "Taxes are due in April."])
    assert vectors.shape == (2, embedder.model.dimensions)
    assert np.linalg.norm(vectors, axis=1) == pytest.approx(1, abs=1e-4)
    scores = vectors @ embedder.embed_query("What sound does a kitten make?")
    assert scores[0] > scores[1]


def test_text_at_the_limit_is_read_to_the_end(embedder):
    """Two texts of the maximum length that differ only in the last word."""
    start = "word " * (embedder.model.max_chunk_tokens - 1)
    assert len(embedder.load().spans(start + "cat")) == embedder.model.max_chunk_tokens
    first, second = embedder.embed_passages([start + "cat", start + "tax"])
    assert not np.allclose(first, second, atol=1e-6)


def test_meaning_is_found_without_shared_words(settings, embedder, tmp_path):
    with TestClient(create_app(settings, embedder)) as client:
        service = client.app.state.service
        for name in ("pets", "money"):
            text = {"pets": "The kitten slept all day.", "money": "Invoices are paid monthly."}
            path = tmp_path / f"{name}.txt"
            path.write_text(text[name])
            with path.open("rb") as handle:
                document = service.accept(handle, path.name, "text/plain")
            service.process(document.id)
            service.indexing.index(document.id)
        response = client.post("/api/search", json={"query": "When do suppliers get money?"})
        best = response.json()["items"][0]
        assert best["document_name"] == "money.txt"
        assert 0 <= best["relevance"] <= 1
