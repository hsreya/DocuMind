# DocuMind

A document intelligence platform. The goal is to answer questions across many documents, with
every statement backed by a citation that can be checked against the original page.

**Status: Phase 2 of 9, embeddings and vector index.** You can upload documents, see exactly what
was extracted from them, inspect how the text is split, and test which passages are closest in
meaning to a sentence. Full search and question answering are not built yet. See the
[roadmap](docs/roadmap.md).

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
- **Private:** the embedding model runs on your computer. Documents are not sent anywhere.
- **Checks on uploads:** type, content, size, unpacked size, macros and duplicates.
- **Clear failures:** damaged, empty, scanned and password-protected files each say what is wrong.

![The index page, with the chunks closest to a question](docs/images/index.png)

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

The first installation takes a while, because it includes PyTorch. The first document you add also
downloads the embedding model (about 130 MB) from Hugging Face. After that it works offline.

Open <http://localhost:5173>. The API documentation is at <http://127.0.0.1:8000/docs>.

### Settings

Everything has a default. To change something, copy `backend/.env.example` to `backend/.env`.

The embedding model is set with `DOCUMIND_EMBEDDING_MODEL`. After a change, the API indexes every
document again in the background when it restarts. See the
[model comparison](docs/embedding-models.md).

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
embedding model. To also test the real one, run `$env:DOCUMIND_TEST_MODEL = "1"` before `pytest`.

To repeat the model comparison, run `python -m evaluation.compare_models` in `backend`.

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
| GET | `/api/index` | The embedding model and how much of the library is indexed |
| POST | `/api/index/nearest` | The chunks closest in meaning to a text, for testing the index |
| POST | `/api/index/retry` | Index documents again that failed |
| GET | `/api/config`, `/api/health` | Limits for the web app, and a health check |

Errors always look like `{"error": {"code", "message", "details"}}`.

## Known limits

- There are no user accounts, so the API only accepts requests addressed to the local computer.
  Do not expose it to a network before Phase 9.
- PDF headings are inferred from font size and weight. Unusual layouts can be misread.
- PDF tables need ruling lines to be recognised. Rows without lines between them can be merged.
- Footnotes in Word files are reported but not extracted.
- The available embedding models are made for English.
- `/api/index/nearest` always returns the closest chunks, even when none is relevant.

## More

- [Architecture and design decisions](docs/architecture.md)
- [Embedding model comparison](docs/embedding-models.md)
- [Roadmap](docs/roadmap.md)
