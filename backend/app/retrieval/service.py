"""The search pipeline: two searches, fusion, reranking."""

import time
from collections.abc import Iterator
from contextlib import contextmanager

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.indexing.service import IndexingService
from app.models import ChunkEmbedding, Document, DocumentChunk
from app.retrieval.filters import conditions
from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.keyword import extract_terms, keyword_search
from app.retrieval.models import Hit, Ranked, SearchFilters, SearchMode, SearchResult
from app.retrieval.reranker import Reranker


class SearchService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        indexing: IndexingService,
        reranker: Reranker,
        candidates: int = 50,
        rerank_candidates: int = 20,
    ):
        self.sessions = sessions
        self.indexing = indexing
        self.reranker = reranker
        self.candidates = candidates
        self.rerank_candidates = rerank_candidates

    def search(
        self,
        query: str,
        limit: int = 10,
        mode: SearchMode = SearchMode.HYBRID,
        rerank: bool = True,
        filters: SearchFilters | None = None,
        variants: list[str] | None = None,
    ) -> SearchResult:
        """`variants` are other wordings that are searched too. Ranking uses the query itself."""
        timings: dict[str, float] = {}

        @contextmanager
        def timed(stage: str) -> Iterator[None]:
            clock = time.perf_counter()
            yield
            timings[stage] = round((time.perf_counter() - clock) * 1000, 1)

        where = conditions(filters or SearchFilters())
        depth = max(self.candidates, limit)
        semantic: list[tuple[str, float]] = []
        keyword: list[tuple[str, float]] = []
        terms: list[str] = []

        with self.sessions(expire_on_commit=False) as session:
            if mode is not SearchMode.KEYWORD:
                with timed("semantic"):
                    semantic = self._semantic(session, query, depth, where)
            if mode is not SearchMode.SEMANTIC:
                with timed("keyword"):
                    terms = extract_terms(query)
                    keyword = keyword_search(session, terms, depth, where)

            rankings = [[key for key, _ in ranking] for ranking in (semantic, keyword)]
            if variants:
                with timed("variants"):
                    for variant in variants:
                        rankings += self._variant(session, variant, mode, depth, where)
            fused = reciprocal_rank_fusion(rankings)
            wanted = max(limit, self.rerank_candidates) if rerank else limit
            hits = self._load(session, [key for key, _ in fused[:wanted]])

        by_id = {hit.chunk.id: hit for hit in hits}
        for ranking, field in ((semantic, "semantic"), (keyword, "keyword")):
            for rank, (key, score) in enumerate(ranking, start=1):
                if key in by_id:
                    setattr(by_id[key], field, Ranked(rank, score))
        if mode is SearchMode.HYBRID:
            for key, score in fused[:wanted]:
                if key in by_id:
                    by_id[key].fused_score = score

        if rerank and hits:
            with timed("rerank"):
                self._rerank(query, hits[: self.rerank_candidates])
            # Hits beyond the reranked ones keep their order and stay below them.
            hits.sort(
                key=lambda hit: -1.0 if hit.relevance is None else hit.relevance, reverse=True
            )

        return SearchResult(
            hits=hits[:limit],
            mode=mode,
            reranked=rerank,
            keywords=terms,
            semantic_candidates=len(semantic),
            keyword_candidates=len(keyword),
            timings_ms=timings,
        )

    def _variant(
        self, session: Session, query: str, mode: SearchMode, depth: int, where: list
    ) -> list[list[str]]:
        rankings = []
        if mode is not SearchMode.KEYWORD:
            rankings.append(self._semantic(session, query, depth, where))
        if mode is not SearchMode.SEMANTIC:
            rankings.append(keyword_search(session, extract_terms(query), depth, where))
        return [[key for key, _ in ranking] for ranking in rankings]

    def _semantic(
        self, session: Session, query: str, limit: int, where: list
    ) -> list[tuple[str, float]]:
        allowed = None
        if where:
            allowed = np.array(
                session.scalars(
                    select(ChunkEmbedding.id)
                    .join(DocumentChunk, DocumentChunk.id == ChunkEmbedding.chunk_id)
                    .join(Document, Document.id == DocumentChunk.document_id)
                    .where(ChunkEmbedding.model_key == self.indexing.model.key, *where)
                ).all(),
                dtype=np.int64,
            )
            if not len(allowed):
                return []
        vector = self.indexing.embedder.embed_query(query)
        found = self.indexing.vectors.search(vector, limit, allowed)
        # The join drops anything deleted since the vectors were searched.
        chunk_ids = {
            key: chunk_id
            for key, chunk_id in session.execute(
                select(ChunkEmbedding.id, DocumentChunk.id)
                .join(DocumentChunk, DocumentChunk.id == ChunkEmbedding.chunk_id)
                .where(ChunkEmbedding.id.in_([key for key, _ in found]))
            )
        }
        return [(chunk_ids[key], score) for key, score in found if key in chunk_ids]

    @staticmethod
    def _load(session: Session, chunk_ids: list[str]) -> list[Hit]:
        rows = session.execute(
            select(DocumentChunk, Document.filename)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(DocumentChunk.id.in_(chunk_ids))
        ).all()
        hits = {chunk.id: Hit(chunk, filename) for chunk, filename in rows}
        return [hits[key] for key in chunk_ids if key in hits]

    def _rerank(self, query: str, hits: list[Hit]) -> None:
        passages = [
            f"{hit.chunk.context}\n{hit.chunk.text}" if hit.chunk.context else hit.chunk.text
            for hit in hits
        ]
        for hit, relevance in zip(hits, self.reranker.score(query, passages), strict=True):
            hit.relevance = relevance
