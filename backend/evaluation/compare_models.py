"""Compare embedding models on questions with known answers.

Run from the backend folder:  python -m evaluation.compare_models

A chunk counts as correct when it contains one of the evidence passages of the question. All
models search the same chunks of both documents. This measures vector search alone.
"""

import argparse
import hashlib
import json
import re
import time
import urllib.request
from pathlib import Path

import numpy as np

from app.chunking.chunker import chunk_blocks
from app.chunking.models import ChunkingConfig
from app.embeddings.embedder import SentenceTransformerEmbedder, passage_input
from app.embeddings.models import EMBEDDING_MODELS
from app.ingestion.models import ExtractionOptions, FileType
from app.ingestion.runner import extract_document

HERE = Path(__file__).parent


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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--chunk-size", type=int, default=250)
    parser.add_argument("--chunk-overlap", type=int, default=40)
    parser.add_argument("--show-misses", action="store_true")
    options = parser.parse_args()
    config = ChunkingConfig(chunk_size=options.chunk_size, chunk_overlap=options.chunk_overlap)

    data = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    questions = data["questions"]
    extracted = {
        name: extract_document(fetch(source), FileType.PDF, ExtractionOptions()).blocks
        for name, source in data["documents"].items()
    }

    print(f"{len(questions)} questions, chunks of up to {config.chunk_size} tokens\n")
    print("| Model | Chunks | Hit@1 | Hit@5 | MRR@10 | Indexing, ms per chunk | Query, ms |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for model in EMBEDDING_MODELS.values():
        if config.chunk_size > model.max_chunk_tokens:
            print(f"| {model.name} | chunks too large for this model | | | | | |")
            continue
        embedder = SentenceTransformerEmbedder(model)
        tokenizer = embedder.load()
        chunks = [
            (name, chunk)
            for name, blocks in extracted.items()
            for chunk in chunk_blocks(blocks, config, tokenizer)
        ]
        inputs = [
            passage_input(chunk.text, chunk.context, tokenizer, model.max_chunk_tokens)
            for _, chunk in chunks
        ]
        embedder.embed_passages(inputs[:4])  # warm up, so the timing is fair
        clock = time.perf_counter()
        passages = embedder.embed_passages(inputs)
        indexing = (time.perf_counter() - clock) * 1000 / len(chunks)

        ranks, query_ms, misses = [], [], []
        for item in questions:
            correct = np.array(
                [
                    name == item["document"]
                    and any(proof in normalise(chunk.text) for proof in item["evidence"])
                    for name, chunk in chunks
                ]
            )
            if not correct.any():
                raise SystemExit(f"No chunk contains the evidence for: {item['question']}")
            clock = time.perf_counter()
            query = embedder.embed_query(item["question"])
            query_ms.append((time.perf_counter() - clock) * 1000)
            order = np.argsort(-(passages @ query), kind="stable")
            rank = int(np.argmax(correct[order])) + 1
            ranks.append(rank)
            if rank > 5:
                misses.append(f"  rank {rank}: {item['question']}")

        found = np.array(ranks)
        mrr = np.where(found <= 10, 1 / found, 0).mean()
        print(
            f"| {model.name} | {len(chunks)} | {(found == 1).mean():.2f} | "
            f"{(found <= 5).mean():.2f} | {mrr:.2f} | {indexing:.0f} | {np.median(query_ms):.0f} |"
        )
        if options.show_misses:
            print("\n".join(misses))


if __name__ == "__main__":
    main()
