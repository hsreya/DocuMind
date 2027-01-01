# Search quality

Measured on 28 December 2026 with `python -m evaluation.compare_search`, on a 4-core server without
a GPU. The script adds the documents and searches them with the same code as the app.

- **Documents:** a computer science paper (PDF, 14 pages), an aviation safety proposal (PDF, 15
  pages) and the GitHub Terms of Service (Markdown). Together 215 chunks of up to 350 tokens.
- **Questions:** 72. In 52 of them the wording mostly differs from the text ("meaning"). The other
  20 contain a name, code or term from the text ("terms"), such as `P12.1.2`.
- **Correct:** a chunk that contains the passage which answers the question.

| Measure | What it says |
| --- | --- |
| Hit@k | Share of questions with a correct chunk among the first k |
| Precision@5 | Share of the first five results that is correct. Most questions have one correct chunk, so about 0.2 is the most that is possible |
| Recall@5 | Share of all correct chunks that is among the first five |
| MRR@10 | 1 divided by the place of the first correct chunk |
| NDCG@10 | How close the order is to the best possible order |

## Search methods

With the default models, `bge-small-en-v1.5` and `ms-marco-MiniLM-L6-v2` reading 20 results:

| Method | Hit@1 | Hit@5 | Precision@5 | Recall@5 | MRR@10 | NDCG@10 | Hit@5, meaning | Hit@5, terms | Median ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Keyword | 0.49 | 0.71 | 0.15 | 0.68 | 0.58 | 0.62 | 0.60 | 1.00 | 1 |
| Semantic | 0.49 | 0.76 | 0.17 | 0.76 | 0.61 | 0.66 | 0.75 | 0.80 | 20 |
| Hybrid | 0.50 | 0.79 | 0.17 | 0.77 | 0.62 | 0.68 | 0.75 | 0.90 | 21 |
| Keyword + reranking | 0.61 | 0.83 | 0.18 | 0.82 | 0.70 | 0.74 | 0.79 | 0.95 | 447 |
| Semantic + reranking | 0.67 | 0.89 | 0.19 | 0.87 | 0.75 | 0.78 | 0.88 | 0.90 | 505 |
| **Hybrid + reranking (default)** | 0.64 | 0.88 | 0.19 | 0.85 | 0.73 | 0.77 | 0.85 | 0.95 | 497 |

- **Reranking helps most.** For hybrid search it raised Hit@1 from 0.50 to 0.64 and Hit@5 from 0.79
  to 0.88. It costs about half a second for each search.
- **Keyword search found every question with an exact term**, and semantic search missed a fifth of
  them. For questions in other words it is the other way round.
- **Hybrid search was not better than semantic search once both were reranked.** The difference is
  one or two questions. Hybrid stays the default because it adds about 1 ms and protects searches
  for names and codes, which the vector search is worst at.

## How many results to rerank

| Hybrid, reranked results | Hit@1 | Hit@5 | MRR@10 | Median ms |
| --- | --- | --- | --- | --- |
| 10 | 0.61 | 0.86 | 0.71 | 269 |
| 20 (default) | 0.64 | 0.88 | 0.73 | 497 |
| 30 | 0.65 | 0.89 | 0.74 | 842 |
| 50 | 0.67 | 0.90 | 0.76 | 1219 |

Each step finds about one more question. 20 keeps a search at about half a second.

## Reranking model

| Hybrid + reranking with | Hit@1 | Hit@5 | MRR@10 | Hit@5, terms | Median ms |
| --- | --- | --- | --- | --- | --- |
| ms-marco-MiniLM-L6-v2 (default) | 0.64 | 0.88 | 0.73 | 0.95 | 497 |
| bge-reranker-base | 0.65 | 0.90 | 0.75 | 1.00 | 3044 |

`bge-reranker-base` found two more questions in the first five and was six times slower.

## Embedding model

`all-MiniLM-L6-v2` reads at most 254 tokens, so it is compared in chunks of 250 tokens.

| Model | Chunk size | Semantic, Hit@5 | Semantic, MRR@10 | Hybrid + reranking, Hit@5 | Hybrid + reranking, MRR@10 |
| --- | --- | --- | --- | --- | --- |
| bge-small-en-v1.5 (default) | 350 | 0.76 | 0.61 | 0.88 | 0.73 |
| bge-base-en-v1.5 | 350 | 0.82 | 0.66 | 0.86 | 0.73 |
| bge-small-en-v1.5 | 250 | 0.75 | 0.56 | 0.89 | 0.74 |
| all-MiniLM-L6-v2 | 250 | 0.85 | 0.65 | 0.88 | 0.73 |

On its own, `bge-small` was the weakest of the three. After hybrid search and reranking the three
were equal within the error of this test. It stays the default because it reads longer chunks than
`all-MiniLM-L6-v2`, and `bge-base` takes about three times longer to index a document.

## What a language model gets to read

Measured on 1 January 2027, with the default settings. For one question, the app selects up to 3,000
tokens from the best 15 results. **For 65 of the 72 questions (90%), the passage with the answer was
among them.** The other 7 cannot be answered correctly, however good the language model is.

**The relevance score cannot tell whether the documents hold an answer.** For the 72 questions with an
answer, the best score was between 0.00 and 1.00, and below 0.01 for 17 of them. For 20 questions
without an answer it was between 0.00 and 0.98, and above 0.5 for 9 of them. Any limit would refuse
good questions or let bad ones through. So the language model decides whether the passages hold an
answer, and its quotes are checked.

## Limits of this test

- One question changes a rate by 0.014, and by 0.05 in the "terms" column. Differences of one to
  three questions are not evidence that one method is better.
- Three English documents are not a sample of all documents. Real libraries are larger, which makes
  search harder.
- The questions were written by the same author as the software, and two of them were reworded once
  because they had several right answers.
- Every question here has an answer in the documents. For questions without one, see above.
- Other programs were running during some of the tests with 30 and 50 reranked results, so those two
  times may be too high.
- Seven of the 72 questions were missed in the first five results even with the larger reranking
  model. Most ask for one fact inside a long passage about something else.
