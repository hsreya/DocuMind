# Roadmap

Each phase ends with tests and a review before the next one starts.

| Phase | Result | Status |
| --- | --- | --- |
| 1. Ingestion | Upload, extraction, validation, chunking, library and document pages | Done |
| 2. Embeddings and index | Sentence Transformers, a persistent vector index, incremental updates, model versions, semantic chunking | Done |
| 3. Retrieval | Semantic search, BM25, rank fusion, reranking, query rewriting, filters, collections, diagnostics | Next |
| 4. Grounded answers | Streaming answers from Gemini or Groq, validated citations, a clear "not enough evidence" answer | Planned |
| 5. Multi-document | Comparison, contradictions, structured extraction, summaries, research reports | Planned |
| 6. Conversations | Sessions, history, follow-up questions | Planned |
| 7. Document understanding | Classification, entities, knowledge graph, version comparison | Planned |
| 8. Evaluation | Retrieval and answer metrics on a test set, method comparisons, latency, dashboard | Planned |
| 9. Production | Accounts, access control, rate limits, deployment | Planned |

Two parts of later phases start early, because they are hard to add at the end:

- **Evaluation:** a small set of questions with their expected passages exists since Phase 2. Phase 3
  extends it, so that hybrid search and reranking are chosen from measurements.
- **Prompt injection defence:** it is designed together with the first prompt in Phase 4.
