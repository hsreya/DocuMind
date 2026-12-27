"""The embedding models DocuMind knows how to use."""

from dataclasses import dataclass


@dataclass(frozen=True)
class EmbeddingModel:
    name: str
    # A fixed commit of the model repository. Vectors from different weights cannot be
    # compared, so the weights must never change without the key below changing too.
    revision: str
    dimensions: int
    max_tokens: int
    query_prefix: str = ""  # some models expect an instruction before a question

    @property
    def key(self) -> str:
        """Stored with every vector. Vectors are only used with the model that made them."""
        return f"{self.name}@{self.revision[:12]}"

    @property
    def max_chunk_tokens(self) -> int:
        return self.max_tokens - 2  # the model adds a start and an end token


_BGE_QUERY = "Represent this sentence for searching relevant passages: "

EMBEDDING_MODELS: dict[str, EmbeddingModel] = {
    model.name: model
    for model in (
        EmbeddingModel(
            "BAAI/bge-small-en-v1.5",
            "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",
            384,
            512,
            _BGE_QUERY,
        ),
        EmbeddingModel(
            "BAAI/bge-base-en-v1.5",
            "a5beb1e3e68b9ab74eb54cfd186867f64f240e1a",
            768,
            512,
            _BGE_QUERY,
        ),
        EmbeddingModel(
            "sentence-transformers/all-MiniLM-L6-v2",
            "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
            384,
            256,
        ),
    )
}
