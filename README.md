# DocuMind

A document intelligence platform. The goal is to answer questions across many documents, with
every statement backed by a citation that can be checked against the original page.

**Status: Phase 3 of 9, search.** You can upload documents, see exactly what was extracted from
them, group them in collections, and find passages by meaning and by words. Every result links to
its page and explains its place in the list. Answers written by a language model are the next
phase. See the [roadmap](docs/roadmap.md).

![Search results with their page, section and ranking](docs/images/search.png)

![A PDF beside its chunks, opened at the page a chunk came from](docs/images/document.png)

## What works today

- **Formats:** PDF, DOCX, TXT and Markdown.
- **Locations:** every block and chunk keeps its page (PDF) or line numbers (text, Markdown) and
  its section. Word files do not store page numbers, so none are shown for them.
- **PDF:** headings, tables, removal of running headers and footers, detection of scanned pages,
  optional OCR.
- **DOCX:** heading levels, lists, tables with merged cells, tracked insertions, content controls.
- **Five chunking methods** (by section, by topic, by sentence, recursive, fixed size) that you can
  preview on a document before saving.
- **Vector index:** Sentence Transformers embeddings, stored in SQLite and searched with FAISS.
  Only new or changed chunks are embedded, and vectors of different models are never mixed.
- **Hybrid search:** vector search for meaning, BM25 for exact words and codes, combined with
  reciprocal rank fusion. A cross-encoder then reads the best results and puts them in order.
- **Filters:** collection, document, file type, date added, section and pages.
- **Passages for an answer:** the results a language model would get within a token limit, without
  duplicates and with neighbouring chunks joined.
- **Measured:** the methods are compared on 72 questions with known answers. See the
  [results](docs/search-quality.md).
- **Private:** the models run on your computer. Documents are not sent anywhere.
- **Checks on uploads:** type, content, size, unpacked size, macros and duplicates.
- **Clear failures:** damaged, empty, scanned and password-protected files each say what is wrong.

## Run it on your computer

You need Python 3.11 or newer and Node.js 22 or newer. Use two terminals. The commands are for
**PowerShell**. On macOS or Linux, activate the environment with `source .venv/bin/activate`
instead.

**Terminal 1, the API**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
uvicorn app.main:app --reload --reload-dir app
```

If PowerShell refuses to run the activation script, run
`Set-ExecutionPolicy -Scope Process RemoteSigned` first. It only affects that window.

**Terminal 2, the web app**

```powershell
cd frontend
npm install
npm run dev
```

The first installation takes a while, because it includes PyTorch. The first document you add
downloads the embedding model (about 130 MB) from Hugging Face, and the first search downloads the
reranking model (about 90 MB). After that everything works offline.

Open <http://localhost:5173>. The API documentation is at <http://127.0.0.1:8000/docs>.

### Settings

Everything has a default. To change something, copy `backend/.env.example` to `backend/.env`.

The embedding model is set with `DOCUMIND_EMBEDDING_MODEL`. After a change, the API indexes every
document again in the background when it restarts. The reranking model is set with
`DOCUMIND_RERANKER_MODEL`. See the [measurements](docs/search-quality.md).

### OCR for scanned PDFs (optional)

1. Install [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html).
2. Set `DOCUMIND_OCR_ENABLED=true` in `backend/.env`. On Windows, also set
   `DOCUMIND_TESSDATA_DIR` to the `tessdata` folder of the installation.
3. Restart the API, open the scanned document and press "Reprocess".

## Tests

```powershell
# in backend, with the virtual environment active
pytest
ruff check .

# in frontend
npm test
npm run build
```

The OCR test is skipped when Tesseract is not installed. Most tests use a small stand-in for the
two models. To also test the real ones, run `$env:DOCUMIND_TEST_MODEL = "1"` before `pytest`.

To repeat the measurements, run `python -m evaluation.compare_search` in `backend`. Add `--help` to
see the options.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/documents/upload` | Store one file and queue it for processing |
| GET | `/api/documents` | List, search and filter documents |
| GET | `/api/documents/{id}` | One document with its status, warnings and timings |
| DELETE | `/api/documents/{id}` | Delete the document, its file and its text |
| POST | `/api/documents/{id}/reprocess` | Extract and chunk again, optionally with new settings |
| GET | `/api/documents/{id}/file` | The original file |
| GET | `/api/documents/{id}/blocks` | Extracted text with locations |
| GET | `/api/documents/{id}/chunks` | Saved chunks |
| POST | `/api/documents/{id}/chunks/preview` | Try chunking settings without saving |
| POST | `/api/search` | Find passages, with filters, scores, timings and passages for an answer |
| GET, POST | `/api/collections` | List collections, or create one |
| PATCH, DELETE | `/api/collections/{id}` | Rename or delete a collection. Its documents stay |
| PUT | `/api/collections/{id}/documents` | Set the documents in a collection |
| GET | `/api/index` | The models and how much of the library is indexed |
| POST | `/api/index/retry` | Index documents again that failed |
| GET | `/api/config`, `/api/health` | Limits for the web app, and a health check |

Errors always look like `{"error": {"code", "message", "details"}}`.

## Known limits

- There are no user accounts, so the API only accepts requests addressed to the local computer.
  Do not expose it to a network before Phase 9.
- PDF headings are inferred from font size and weight. Unusual layouts can be misread.
- PDF tables need ruling lines to be recognised. Rows without lines between them can be merged.
- Footnotes in Word files are reported but not extracted.
- The available models and the word endings in keyword search are made for English.
- Search always returns the best passages it has, even when none answers the question. A low
  relevance is a hint, not a calibrated probability.
- Search uses your question as typed. Rewriting it needs a language model, so it comes in Phase 4.

## More

- [Architecture and design decisions](docs/architecture.md)
- [Search quality measurements](docs/search-quality.md)
- [Roadmap](docs/roadmap.md)
