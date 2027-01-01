# Architecture

## Overview

```mermaid
flowchart LR
    UI[React web app] --> API[FastAPI]
    API --> V[Validation] --> F[(Original files)]
    V --> Q[Background worker]
    Q --> X[Extraction in its own process]
    X --> C[Chunking]
    C --> E[Embedding model]
    E --> DB[(SQLite: text and vectors)]
    DB --> I[FAISS index in memory]
    DB --> K[BM25 index in SQLite]
    I --> R[Rank fusion]
    K --> R
    R --> RR[Reranking model]
    RR --> UI
    RR --> G[Language model: Gemini or Groq]
    G --> CC[Citation check]
    DB --> CC
    CC --> UI
```

## How a document is processed

1. **Accept.** The upload is copied to a temporary file while its size is limited and its SHA-256
   is computed. The content must match the file extension. A unique hash in the database stops
   duplicates.
2. **Queue.** The API answers at once with status `queued`. A background thread takes one document
   at a time. The database holds the state, so work interrupted by a restart resumes.
3. **Extract.** A separate process turns the file into *blocks*: headings, paragraphs, lists,
   tables and code, each with its page or lines and its section.
4. **Check.** Invisible characters are removed and reported. Files with no readable text fail with
   a reason.
5. **Chunk.** Blocks are grouped into passages for retrieval.
6. **Save.** Blocks, chunks and status change in one transaction. The document ends as `ready` or
   `failed`.
7. **Index.** Chunks without a vector are embedded in batches, and each batch is saved. Then the
   vectors of the document are added to the search index. This has its own status, so a document
   stays readable when the model is not available.

## How a search runs

1. **Filter.** Collection, file type, dates, section and pages become database conditions. Both
   searches only look at chunks that match, so a filter never leaves fewer results than exist.
2. **Two searches.** FAISS finds the 50 chunks closest in meaning. BM25 finds the 50 that share the
   most telling words.
3. **Fuse.** Reciprocal rank fusion adds `1 / (60 + place)` from both lists. It uses places, because
   a cosine similarity and a BM25 score cannot be compared.
4. **Rerank.** A cross-encoder reads the question together with each of the best 20 results and
   orders them again. This can be turned off for each search.
5. **Select.** When asked, results are chosen for a token limit: near-duplicates are dropped, one
   document gets at most 60% while others still have something to add, and neighbouring chunks of a
   section are joined.

Every result carries its place in both searches and its relevance, and the response carries the
time of each step.

## How an answer is made

1. **Search.** The question goes through the search above. On request, the language model first
   writes three other wordings, which are searched too. The reranker still judges every passage by
   the original question.
2. **Choose.** Up to 3,000 tokens of passages are kept. When there are none, the app answers "not
   enough evidence" without asking the model.
3. **Write.** The model is told to use only the passages and to end every sentence with a passage
   number and an exact quote. If the passages hold no answer, it replies with one fixed word.
4. **Check.** The app reads each citation as it arrives and looks for its quote in the passage, and then
   in the other passages. The words must be the same and in the same order. Only spacing, case and
   punctuation may differ, but not the signs inside numbers. A found quote gets its exact page. A
   passage number that does not exist is removed and counted.
5. **Report.** Sentences without a verified source are listed. If not one quote was found, the
   answer is marked as unreliable.

**Text in documents cannot give orders.** A document can contain "ignore your instructions". Each
passage is wrapped in tags with a random name that changes with every question, so a document cannot
close its own passage. The model is told that passages are data. Its output is shown as plain text,
without links or images, and it has no tools, so the worst a successful attack can do is a wrong
answer, which then lacks verified quotes or rests on a quote the reader can see. No prompt can rule
out such an attack completely.

## Code map

| Path | Responsibility |
| --- | --- |
| `backend/app/main.py` | Builds the application, middleware and error responses |
| `backend/app/api/` | HTTP routes, with no business logic |
| `backend/app/ingestion/validation.py` | Checks on uploads before parsing |
| `backend/app/ingestion/extractors/` | One module per format |
| `backend/app/ingestion/runner.py` | Runs an extractor in a child process with a timeout |
| `backend/app/ingestion/service.py` | Document life cycle and the background worker |
| `backend/app/chunking/` | Chunking methods and token counting |
| `backend/app/embeddings/` | The known embedding models and the code that runs them |
| `backend/app/indexing/` | Keeps chunks, vectors and the search index in step |
| `backend/app/retrieval/` | Filters, both searches, fusion, reranking, context selection |
| `backend/app/llm/` | The language model services and one client for both |
| `backend/app/answering/` | The prompt, reading and checking citations, the steps of an answer |
| `backend/evaluation/` | Scripts that measure quality on known questions |
| `backend/app/models.py`, `migrations/` | Database tables and their history |
| `frontend/src/pages/`, `components/` | Library page, document page and their parts |

## Decisions

**Blocks are stored, not only chunks.** Extraction is slow and chunking is fast. With the blocks
saved, chunking methods can be compared without reading the file again. Phase 8 depends on this.

**A chunk is always an exact slice of the extracted text.** Every chunking method returns character
ranges, and pages and sections are looked up from the blocks in that range. No method can lose or
invent a location. Section names and repeated table headers help retrieval, but they are kept in a
separate `context` field, so they are never quoted as if they were in the source.

**Extraction runs in its own process.** Uploaded files are untrusted, and a damaged PDF can crash or
hang a parser. A process can be stopped, a thread cannot. PyMuPDF is also not thread-safe. The cost
is a short start-up delay for each document.

**SQLite for metadata.** One user on one computer does not need a database server. SQLAlchemy and
Alembic keep a later move to PostgreSQL small.

**A worker thread instead of a task queue.** Celery or Redis would add a service to install and run
without a benefit at this size.

**Vectors live in SQLite, FAISS only searches.** A separate index file could disagree with the
database after a crash. Here, a chunk and its vector are deleted in the same transaction, and the
FAISS index is rebuilt from the database at start. For 100,000 vectors, building it took about 0.1
seconds and one exact search about 5 ms on a 4-core server, so an approximate index would only add
error.

**Every vector is stored with its model and the exact version of the weights.** Only vectors of the
configured model are loaded. When the model changes, documents are indexed again and the old vectors
are removed, one document at a time.

**A chunk's id is a hash of its position, context and text.** After reprocessing, unchanged chunks
keep their id and therefore their vector.

**Chunks are measured with the model's own tokenizer.** A model silently ignores text beyond its
limit. Chunk sizes above that limit are refused, and the section name is shortened before any of
the text would be lost.

**The model is not replaced when it cannot be loaded.** The document is marked as not indexed, with
the reason and a way to try again.

**BM25 comes from SQLite.** Its full-text index is updated by database triggers in the same
transaction as the chunks, so it cannot disagree with them. A separate search server or an index in
memory would have to be kept in step.

**A failed model stops the search.** When the reranker cannot be loaded, the search returns an error
that offers to turn reranking off. Silently skipping it would show worse results as if they were
normal.

**Quotes instead of bare numbers.** A model can put `[2]` behind any sentence. Asking for the words
of the source makes a citation something a program can check, and it leads the reader to the exact
line. It costs some extra output.

**One client for two services.** Gemini and Groq both offer the "chat completions" interface, so one
small client on top of `httpx` serves both. Their own libraries would add two dependencies and two
code paths.

**JSON lines instead of server-sent events.** The browser interface for server-sent events cannot
send a question in a request body. One JSON object per line is easier to read and test.

**No agent framework.** The planned steps run in a fixed order. This will be reconsidered in Phase 5
if a feature needs to decide its own next step.

## Security

- The content of a file decides its type. The name and MIME type only have to agree with it.
- Files are stored under generated ids. An uploaded name is only ever displayed.
- Limits apply to upload size, unpacked DOCX size, page count and processing time.
- Word files with macros are refused. Nothing in a document is ever executed.
- Zero-width, direction-changing and tag characters are removed, because they can hide instructions
  from a reader while a language model still sees them.
- Requests must be addressed to an allowed host, and changes must come from an allowed origin. This
  protects a local API from other websites open in the same browser.
- Only PDFs open in the browser. Other files download.
- Model weights are pinned to one version and loaded only in the `safetensors` format, which cannot
  run code.
- User accounts, ownership and rate limits come in Phase 9.

## Licensing note

PyMuPDF is licensed under the AGPL (or a commercial licence). A public, open-source project can use
it. A closed-source product would need the commercial licence or another PDF library, which would
only affect `extractors/pdf.py`.
