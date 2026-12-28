"""In-memory vector search with FAISS.

The database is the source of truth for vectors, and this index is rebuilt from it when the
server starts. There is no index file that could disagree with the database.
"""

import threading

import faiss
import numpy as np


class VectorIndex:
    """Exact nearest-neighbour search by cosine similarity.

    Vectors are normalised, so the inner product is the cosine similarity.
    """

    def __init__(self, dimensions: int):
        self.dimensions = dimensions
        self._index = faiss.IndexIDMap2(faiss.IndexFlatIP(dimensions))
        self._documents: dict[str, np.ndarray] = {}
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return self._index.ntotal

    def replace(self, document_id: str, ids: list[int], vectors: np.ndarray) -> None:
        """Set the vectors of one document."""
        vectors = np.ascontiguousarray(vectors, dtype=np.float32)
        if vectors.shape != (len(ids), self.dimensions):
            raise ValueError(f"Expected {len(ids)} vectors of {self.dimensions}: {vectors.shape}")
        keys = np.asarray(ids, dtype=np.int64)
        with self._lock:
            self._remove(document_id)
            if len(keys):
                self._index.add_with_ids(vectors, keys)
                self._documents[document_id] = keys

    def remove(self, document_id: str) -> None:
        with self._lock:
            self._remove(document_id)

    def _remove(self, document_id: str) -> None:
        keys = self._documents.pop(document_id, None)
        if keys is not None:
            self._index.remove_ids(keys)

    def search(
        self, vector: np.ndarray, limit: int, allowed: np.ndarray | None = None
    ) -> list[tuple[int, float]]:
        """The ids of the closest vectors with their similarity, best first.

        `allowed` limits the search to these ids. The filter applies during the search, so a
        narrow filter still returns as many results as exist.
        """
        query = np.ascontiguousarray(vector, dtype=np.float32).reshape(1, self.dimensions)
        with self._lock:
            parameters = None
            if allowed is not None:
                if not len(allowed):
                    return []
                selector = faiss.IDSelectorBatch(np.asarray(allowed, dtype=np.int64))
                parameters = faiss.SearchParameters(sel=selector)
            scores, ids = self._index.search(query, limit, params=parameters)
        return [
            (int(key), float(score))
            for key, score in zip(ids[0], scores[0], strict=True)
            if key != -1  # FAISS pads short results
        ]
