# Embedding model comparison

Measured on 27 December 2026 with `python -m evaluation.compare_models`, on a 4-core 2.3 GHz server
without a GPU.

- **Documents:** a 14-page computer science paper and a 15-page aviation safety proposal.
- **Questions:** 24, mostly worded differently from the text. A chunk is correct when it contains the
  passage that answers the question.
- **Chunks:** 181 for every model, by section, up to 250 tokens. The smallest model cannot read more.

| Model | Hit@1 | Hit@5 | MRR@10 | Indexing, ms per chunk | Query, ms |
| --- | --- | --- | --- | --- | --- |
| BAAI/bge-small-en-v1.5 (default) | 0.38 | 0.79 | 0.53 | 32 | 9 |
| BAAI/bge-base-en-v1.5 | 0.46 | 0.92 | 0.62 | 101 | 24 |
| sentence-transformers/all-MiniLM-L6-v2 | 0.42 | 0.88 | 0.61 | 14 | 4 |

Hit@5 is the share of questions with a correct chunk among the first five. MRR@10 rewards correct
chunks near the top.

## What this does and does not show

- With 24 questions, one question changes a hit rate by 0.04. The gap between the two small models is
  one or two questions, which is too little to call one better.
- `bge-base` found the most answers and was about three times slower than `bge-small` to index.
- Some questions were rewritten once because they had more than one right answer in the documents.
- Two questions were missed by all three models. Both ask for a specific fact in a paper whose chunks
  all cover the same subject. Phase 3 adds keyword search and reranking, which target such cases.

## Why bge-small is the default

It was not the best in this test. It is the default because it reads chunks of up to 510 tokens
instead of 254, and indexes about three times faster than `bge-base`. The choice will be checked again
in Phase 3 with reranking and more questions.
