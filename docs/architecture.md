# Architecture

## Overview

Solid boxes exist. Dashed boxes are planned, with the phase that adds them.

```mermaid
flowchart LR
    UI[React web app] --> API[FastAPI]
    API --> V[Validation] --> F[(Original files)]
    V --> Q[Background worker]
    Q --> X[Extraction in its own process]
    X --> C[Chunking]
    C --> DB[(SQLite)]
    C -.-> E[Embeddings, phase 2]:::planned
    E -.-> I[(Vector index, phase 2)]:::planned
    I -.-> R[Hybrid retrieval and reranking, phase 3]:::planned
    DB -.-> R
    R -.-> G[Grounded answers and citation checks, phase 4]:::planned
    G -.-> UI
    classDef planned stroke-dasharray: 5 5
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
- User accounts, ownership and rate limits come in Phase 9.

## Licensing note

PyMuPDF is licensed under the AGPL (or a commercial licence). A public, open-source project can use
it. A closed-source product would need the commercial licence or another PDF library, which would
only affect `extractors/pdf.py`.
