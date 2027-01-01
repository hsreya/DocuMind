# DocuMind

A document intelligence platform. The goal is to answer questions across many documents, with
every statement backed by a citation that can be checked against the original page.

**Status: Phase 4 of 9, answers with citations.** You can upload documents, search them by meaning
and by words, and ask questions. Every source of an answer is a quote that the app looks up in the
original text, and a click opens its page. See the [roadmap](docs/roadmap.md).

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
- **Answers with checked sources:** Gemini or Groq writes an answer from the found passages only.
  Each quote is looked up in the document. A quote that is not there is marked, and so is every
  sentence without a source.
- **"Not enough evidence":** when the passages do not hold the answer, the app says so.
- **Measured:** the search methods are compared on 72 questions with known answers. See the
  [results](docs/search-quality.md).
- **Private by default:** reading, indexing and search run on your computer. Only when you ask a
  question, the question and the passages found for it are sent to the service you chose.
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

### Add a key for answers

Everything except the Ask page works without a key. For answers you need a free key of one service:

| Service | Key | Default model | What happens to the text you send |
| --- | --- | --- | --- |
| Google Gemini | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | `gemini-3.5-flash-lite` | With a free key, Google may use it to improve its products, and people may read it |
| Groq | [console.groq.com/keys](https://console.groq.com/keys) | `openai/gpt-oss-120b` | Not kept by default, except for up to 30 days to investigate faults or abuse |

**Do not ask about confidential documents with a free Gemini key.** The limits of free keys change
often, so check them on the page of the service.

1. Copy `backend/.env.example` to `backend/.env`. Git ignores this file, so the key is not uploaded.
2. Put your key after `DOCUMIND_GEMINI_API_KEY=` or `DOCUMIND_GROQ_API_KEY=`. For Groq, also set
   `DOCUMIND_LLM_PROVIDER=groq`.
3. Restart the API.

The key stays in the API on your computer. The web app never receives it. If the service fails, you
see its error. The app never switches to another service or model by itself.

### Settings

Everything has a default. To change something, edit `backend/.env`.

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

To check the answers of the language model, run `python -m evaluation.check_answers`. It uses your key
for about 50 requests and only sends public test documents.

To repeat the search measurements, run `python -m evaluation.compare_search` in `backend`. Add `--help` to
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
| POST | `/api/answers` | Answer a question with checked sources, as a stream of JSON lines |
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
- A verified quote proves that the words stand in the document. It does not prove that the sentence
  in front of it draws the right conclusion, so check what matters.
- Every question stands alone. Follow-up questions come in Phase 6.
- In the first [test of the answers](docs/answer-quality.md), one of 30 was wrong although its quote
  was verified.

## More

- [Architecture and design decisions](docs/architecture.md)
- [Search quality measurements](docs/search-quality.md)
- [Answer quality measurements](docs/answer-quality.md)
- [Roadmap](docs/roadmap.md)
