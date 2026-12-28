"""Reranking with a cross-encoder.

An embedding model reads the question and the passage separately. A cross-encoder reads them
together, which is more accurate and much slower, so it only sees the best candidates.
"""

import logging
import threading
from dataclasses import dataclass
from typing import Protocol

from app.errors import ModelUnavailable

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RerankerModel:
    name: str
    revision: str
    max_tokens: int = 512


RERANKERS: dict[str, RerankerModel] = {
    model.name: model
    for model in (
        RerankerModel(
            "cross-encoder/ms-marco-MiniLM-L6-v2", "233902d25c440f23af6f7d6e94d2946bac0bee0a"
        ),
        RerankerModel("BAAI/bge-reranker-base", "2cfc18c9415c912f9d8155881c133215df768a70"),
    )
}


class Reranker(Protocol):
    model: RerankerModel

    def score(self, query: str, passages: list[str]) -> list[float]:
        """How well each passage answers the query, from 0 to 1."""
        ...


class CrossEncoderReranker:
    """Loads the model on first use, like the embedding model."""

    def __init__(self, model: RerankerModel, batch_size: int = 16):
        self.model = model
        self._batch_size = batch_size
        self._lock = threading.Lock()
        self._network = None

    def _load(self):
        try:
            from sentence_transformers import CrossEncoder  # slow to import

            return CrossEncoder(
                self.model.name,
                revision=self.model.revision,
                max_length=self.model.max_tokens,
                trust_remote_code=False,
                model_kwargs={"use_safetensors": True},  # the other format can run code
            )
        except Exception as exc:
            logger.warning("Could not load %s", self.model.name, exc_info=True)
            raise ModelUnavailable(
                "reranker_unavailable",
                f"The reranking model {self.model.name} could not be loaded. The first use needs "
                "an internet connection to download it. You can also turn reranking off.",
            ) from exc

    def score(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        from torch.nn import Sigmoid

        with self._lock:
            if self._network is None:
                self._network = self._load()
            scores = self._network.predict(
                [(query, passage) for passage in passages],
                batch_size=self._batch_size,
                activation_fn=Sigmoid(),
                show_progress_bar=False,
            )
        return [float(score) for score in scores]
