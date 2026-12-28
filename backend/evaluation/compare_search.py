"""Compare search methods on questions with known answers.

Run from the backend folder:  python -m evaluation.compare_search

The documents go through the same code as an upload, into a temporary library, and every
question goes through the same search as in the app. A chunk counts as correct when it contains
one of the evidence passages of the question. The measures are averages over all questions:

  Hit@k        a correct chunk is among the first k
  Precision@5  the share of the first five that is correct
  Recall@5     the share of all correct chunks that is among the first five
  MRR@10       1 / the place of the first correct chunk
  NDCG@10      how close the order is to the best possible one
"""

import argparse
import hashlib
import json
import math
import re
import statistics
import tempfile
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.embeddings.models import EMBEDDING_MODELS
from app.main import create_app
from app.models import Document, DocumentChunk
from app.retrieval.models import SearchMode
from app.retrieval.reranker import RERANKERS

HERE = Path(__file__).parent
DEPTH = 10


@dataclass
class Method:
    name: str
    mode: SearchMode
    rerank: bool


METHODS = [
    Method("Keyword", SearchMode.KEYWORD, False),
    Method("Semantic", SearchMode.SEMANTIC, False),
    Method("Hybrid", SearchMode.HYBRID, False),
    Method("Keyword + reranking", SearchMode.KEYWORD, True),
    Method("Semantic + reranking", SearchMode.SEMANTIC, True),
    Method("Hybrid + reranking", SearchMode.HYBRID, True),
]


def fetch(source: dict) -> Path:
    path = HERE / "documents" / source["file"]
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        with urllib.request.urlopen(source["url"], timeout=60) as response:  # noqa: S310
            path.write_bytes(response.read())
    if hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
        raise SystemExit(f"{path} is not the expected file. The results would not be comparable.")
    return path


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def add_documents(client: TestClient, paths: list[Path]) -> int:
    """Uploads the files, waits until they are indexed and returns the time spent embedding."""
    for path in paths:
        response = client.post(
            "/api/documents/upload", files={"file": (path.name, path.read_bytes())}
        )
        response.raise_for_status()
    while True:
        documents = client.get("/api/documents").json()["items"]
        for document in documents:
            if document["error_message"] or document["index_error"]:
                raise SystemExit(document["error_message"] or document["index_error"])
        if all(document["index_status"] == "indexed" for document in documents):
            return sum(document["timings_ms"]["embedding"] for document in documents)
        time.sleep(0.2)


def find_answers(client: TestClient, questions: list[dict], files: dict[str, str]) -> list[set]:
    """The ids of the correct chunks for every question."""
    with client.app.state.search.sessions() as session:
        chunks = [
            (filename, chunk_id, normalise(text))
            for filename, chunk_id, text in session.execute(
                select(Document.filename, DocumentChunk.id, DocumentChunk.text).join(
                    DocumentChunk, DocumentChunk.document_id == Document.id
                )
            )
        ]
    answers = [
        {
            chunk_id
            for filename, chunk_id, text in chunks
            if filename == files[item["document"]]
            and any(proof in text for proof in item["evidence"])
        }
        for item in questions
    ]
    missing = [q["question"] for q, found in zip(questions, answers, strict=True) if not found]
    if missing:
        raise SystemExit("No chunk contains the evidence for:\n  " + "\n  ".join(missing))
    return answers


def measure(ranked: list[str], correct: set[str]) -> dict[str, float]:
    hits = [chunk_id in correct for chunk_id in ranked[:DEPTH]]
    first = hits.index(True) + 1 if any(hits) else None
    gain = sum(1 / math.log2(place + 1) for place, hit in enumerate(hits, start=1) if hit)
    best = sum(1 / math.log2(place + 1) for place in range(1, min(len(correct), DEPTH) + 1))
    return {
        "Hit@1": float(first == 1),
        "Hit@5": float(any(hits[:5])),
        "Precision@5": sum(hits[:5]) / 5,
        "Recall@5": sum(hits[:5]) / len(correct),
        "MRR@10": 1 / first if first else 0.0,
        "NDCG@10": gain / best,
    }


def average(rows: list[dict[str, float]], name: str) -> float:
    return statistics.mean(row[name] for row in rows)


def main() -> None:
    defaults = Settings(_env_file=None)
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--embedding", default=defaults.embedding_model, choices=EMBEDDING_MODELS)
    parser.add_argument("--reranker", default=defaults.reranker_model, choices=RERANKERS)
    parser.add_argument("--candidates", type=int, default=defaults.rerank_candidates)
    parser.add_argument("--chunk-size", type=int, default=defaults.chunk_size)
    parser.add_argument("--chunk-overlap", type=int, default=defaults.chunk_overlap)
    parser.add_argument("--only", help="run only the methods whose name contains this text")
    parser.add_argument("--show-misses", action="store_true")
    options = parser.parse_args()

    data = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    questions = data["questions"]
    kinds = list(dict.fromkeys(item["kind"] for item in questions))
    files = {name: source["file"] for name, source in data["documents"].items()}
    paths = [fetch(source) for source in data["documents"].values()]

    # On Windows, SQLite may release its files a moment after the app has stopped.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        settings = Settings(
            _env_file=None,
            data_dir=Path(folder),
            allowed_hosts=["testserver"],
            embedding_model=options.embedding,
            reranker_model=options.reranker,
            rerank_candidates=options.candidates,
            chunk_size=options.chunk_size,
            chunk_overlap=options.chunk_overlap,
        )
        with TestClient(create_app(settings)) as client:
            search = client.app.state.search
            embedding_ms = add_documents(client, paths)
            answers = find_answers(client, questions, files)
            search.search("warm up")  # loads the reranker, so that the timing is fair
            chunk_count = len(search.indexing.vectors)

            print(f"{len(questions)} questions, {len(paths)} documents, {chunk_count} chunks")
            per_chunk = embedding_ms / chunk_count
            print(f"Embedding model: {options.embedding}, {per_chunk:.0f} ms per chunk")
            print(f"Reranker: {options.reranker}, reads {options.candidates} results\n")
            names = list(measure([], {"x"}))
            columns = ["Method", *names, *(f"Hit@5, {kind}" for kind in kinds), "Median ms"]
            print(f"| {' | '.join(columns)} |\n|{' --- |' * len(columns)}")

            for method in METHODS:
                if options.only and options.only.lower() not in method.name.lower():
                    continue
                rows, times, misses = [], [], []
                for item, correct in zip(questions, answers, strict=True):
                    clock = time.perf_counter()
                    result = search.search(
                        item["question"], DEPTH, mode=method.mode, rerank=method.rerank
                    )
                    times.append((time.perf_counter() - clock) * 1000)
                    row = measure([hit.chunk.id for hit in result.hits], correct)
                    rows.append(row)
                    if not row["Hit@5"]:
                        misses.append(f"  not in the first five: {item['question']}")
                cells = [method.name, *(f"{average(rows, name):.2f}" for name in names)]
                for kind in kinds:
                    chosen = [
                        row
                        for row, item in zip(rows, questions, strict=True)
                        if item["kind"] == kind
                    ]
                    cells.append(f"{average(chosen, 'Hit@5'):.2f}")
                print(f"| {' | '.join(cells)} | {statistics.median(times):.0f} |", flush=True)
                if options.show_misses:
                    print("\n".join(misses))


if __name__ == "__main__":
    main()
