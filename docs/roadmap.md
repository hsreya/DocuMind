# Roadmap

Each phase ends with tests and a review before the next one starts.

| Phase | Result | Status |
| --- | --- | --- |
| 1. Ingestion | Upload, extraction, validation, chunking, library and document pages | Done |
| 2. Embeddings and index | Sentence Transformers, a persistent vector index, incremental updates, model versions, semantic chunking | Done |
| 3. Retrieval | Semantic search, BM25, rank fusion, reranking, filters, collections, context selection, diagnostics | Done |
| 4. Grounded answers | Searching with other wordings, streaming answers from Gemini or Groq, validated citations, a clear "not enough evidence" answer | Built, answers still to be measured with a real key |
| 5. Multi-document | Comparison, contradictions, structured extraction, summaries, research reports | Planned |
| 6. Conversations | Sessions, history, follow-up questions | Planned |
| 7. Document understanding | Classification, entities, knowledge graph, version comparison | Planned |
| 8. Evaluation | Retrieval and answer metrics on a test set, method comparisons, latency, dashboard | Planned |
| 9. Production | Accounts, access control, rate limits, deployment | Planned |

Query rewriting moved from Phase 3 to Phase 4, because it needs the language model that Phase 4
adds. It is off by default until it is measured. Resolving follow-up questions such as
"and for contractors?" needs a conversation, so it belongs to Phase 6.

Two parts of later phases start early, because they are hard to add at the end:

- **Evaluation:** a set of questions with their expected passages decides which search methods are
  used. See [search quality](search-quality.md).
- **Prompt injection defence:** it was designed together with the first prompt. See the
  [architecture](architecture.md#how-an-answer-is-made).
