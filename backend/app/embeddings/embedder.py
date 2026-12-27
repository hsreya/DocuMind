"""Runs an embedding model."""

import logging
import threading
from typing import Protocol

import numpy as np

from app.chunking.tokens import Span, Tokenizer
from app.embeddings.models import EmbeddingModel
from app.errors import ModelUnavailable

logger = logging.getLogger(__name__)


class Embedder(Protocol):
    model: EmbeddingModel

    def load(self) -> Tokenizer:
        """Make the model ready and return its tokenizer. Raises `ModelUnavailable`."""
        ...

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        """One normalised float32 row per text."""
        ...

    def embed_query(self, text: str) -> np.ndarray: ...


class ModelTokenizer:
    def __init__(self, name: str, tokenizer):
        self.name = name
        self._tokenizer = tokenizer
        self._lock = threading.Lock()

    def spans(self, text: str) -> list[Span]:
        with self._lock:  # the underlying tokenizer may not be shared between threads
            encoded = self._tokenizer(
                text,
                add_special_tokens=False,
                return_offsets_mapping=True,
                truncation=False,
                verbose=False,
            )
        return [(start, end) for start, end in encoded["offset_mapping"] if end > start]


class SentenceTransformerEmbedder:
    """Loads the model on first use, so the server starts at once.

    The first load downloads the model from Hugging Face. Later loads use the local copy and
    work offline.
    """

    def __init__(self, model: EmbeddingModel, batch_size: int = 32):
        self.model = model
        self._batch_size = batch_size
        self._lock = threading.Lock()
        self._network = None
        self._tokenizer: ModelTokenizer | None = None

    def load(self) -> ModelTokenizer:
        with self._lock:
            if self._tokenizer is None:
                self._load()
            return self._tokenizer

    def _load(self) -> None:
        try:
            from sentence_transformers import SentenceTransformer  # slow to import

            network = SentenceTransformer(
                self.model.name,
                revision=self.model.revision,
                trust_remote_code=False,
                model_kwargs={"use_safetensors": True},  # the other format can run code
            )
        except Exception as exc:
            logger.warning("Could not load %s", self.model.name, exc_info=True)
            raise ModelUnavailable(
                "model_unavailable",
                f"The embedding model {self.model.name} could not be loaded. The first use "
                "needs an internet connection to download it.",
            ) from exc
        network.max_seq_length = self.model.max_tokens
        self._network = network
        self._tokenizer = ModelTokenizer(self.model.key, network.tokenizer)

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        self.load()
        with self._lock:
            vectors = self._network.encode(
                texts,
                batch_size=self._batch_size,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
        return np.asarray(vectors, dtype=np.float32).reshape(len(texts), self.model.dimensions)

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed_passages([self.model.query_prefix + text])[0]


def passage_input(text: str, context: str, tokenizer: Tokenizer, max_tokens: int) -> str:
    """What the model reads for one chunk: its context, then its text.

    When both do not fit, the context is shortened. The model would otherwise drop the end of
    the text without saying so.
    """
    if not context:
        return text
    room = max_tokens - len(tokenizer.spans(text))
    spans = tokenizer.spans(context)
    if room <= 0:
        return text
    if len(spans) > room:
        context = context[: spans[room - 1][1]]
    return f"{context}\n{text}"
