"""Stand-ins for the models, so most tests need no download and no key."""

import re
import zlib

import numpy as np

from app.chunking.tokens import EstimateTokenizer
from app.embeddings.models import EmbeddingModel
from app.errors import ModelUnavailable
from app.llm.client import NotConfigured
from app.retrieval.reranker import RerankerModel


class FakeEmbedder:
    """Counts words into fixed positions. Texts that share words are similar."""

    def __init__(self, name: str = "fake", dimensions: int = 256, max_tokens: int = 512):
        self.model = EmbeddingModel(name, "1" * 40, dimensions, max_tokens)
        self.available = True
        self.embedded: list[str] = []
        self._tokenizer = EstimateTokenizer()
        self._tokenizer.name = self.model.key

    def load(self):
        if not self.available:
            raise ModelUnavailable("model_unavailable", "The embedding model is not there.")
        return self._tokenizer

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        self.load()
        self.embedded.extend(texts)
        vectors = np.zeros((len(texts), self.model.dimensions), dtype=np.float32)
        for row, text in zip(vectors, texts, strict=True):
            for word in re.findall(r"\w+", text.lower()):
                row[zlib.crc32(word.encode()) % len(row)] += 1
            row /= np.linalg.norm(row) or 1
        return vectors

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed_passages([text])[0]


class FakeLanguageModel:
    """Writes prepared replies and remembers what it was asked."""

    label = "Fake"
    name = "fake-model"

    def __init__(self):
        self.replies: list[str | Exception] = []
        self.asked: list[list[dict[str, str]]] = []
        self.configured = True

    def check(self) -> None:
        if not self.configured:
            raise NotConfigured("llm_not_configured", "No key is set.")

    def stream(self, messages, max_tokens=2048):
        self.asked.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        for start in range(0, len(reply), 7):  # cuts words and citations in the middle
            yield reply[start : start + 7]


class FakeReranker:
    """Prefers passages that contain the word "best"."""

    def __init__(self):
        self.model = RerankerModel("fake-reranker", "1" * 40)
        self.available = True
        self.seen: list[str] = []

    def score(self, query: str, passages: list[str]) -> list[float]:
        if not self.available:
            raise ModelUnavailable("reranker_unavailable", "The reranker is not there.")
        self.seen = passages
        return [0.9 if "best" in passage.lower() else 0.1 for passage in passages]
