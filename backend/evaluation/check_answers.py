"""Check the answers of the language model on questions with known answers.

Run from the backend folder:  python -m evaluation.check_answers

This uses your key in backend/.env, one request for each question (two with --rewrite), and waits
between requests to stay within the limits of a free key. Only the public test documents are sent.

  Answered            a question with an answer got one, and a quote in it was verified
  Right source        a verified quote comes from a chunk that holds the known answer
  Verified quotes     the share of all quotes that really stand in the documents
  Sourced sentences   the share of answers without a single sentence that lacks a source
  Admitted            a question without an answer got "not enough evidence"

It cannot tell whether an answer is right in every detail. Read a few of them: --show prints them.
"""

import argparse
import random
import re
import time

from app.answering.service import AnswerService
from app.config import Settings
from evaluation.library import open_library


def ask(service: AnswerService, question: str, rewrite: bool) -> dict:
    prepared = service.prepare(question, rewrite=rewrite)
    events = list(service.write(prepared))
    last = events[-1]
    if last["type"] == "error":
        raise SystemExit(f"Stopped: {last['message']}")
    citations = [event for event in events if event["type"] == "citation"]
    sources = set()
    for citation in citations:
        if citation["verified"]:
            chunks = prepared.passages[citation["passage"] - 1].chunks
            sources |= {chunk.id for chunk in chunks if chunk.index == citation["chunk_index"]}
    return {
        "text": "".join(event.get("text", "") for event in events).strip(),
        "sources": sources,
        "not_found": [c["quote"] for c in citations if not c["verified"]],
        "found": {chunk.id for passage in prepared.passages for chunk in passage.chunks},
        **last,
    }


def share(values: list[bool]) -> str:
    return f"{sum(values)} of {len(values)} ({sum(values) / len(values):.0%})" if values else "-"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--answerable", type=int, default=30, help="how many, chosen evenly")
    parser.add_argument("--unanswerable", type=int, default=20)
    parser.add_argument("--rewrite", action="store_true", help="also search with other wordings")
    parser.add_argument("--wait", type=float, default=5, help="seconds between two requests")
    parser.add_argument("--show", action="store_true", help="print every answer")
    options = parser.parse_args()

    # Unlike the search comparison, this reads .env, because it needs the key. The settings that
    # change results are the defaults, so that two computers can be compared.
    fields = Settings.model_fields
    fixed = {
        name: fields[name].default
        for name in (
            "embedding_model", "reranker_model", "rerank_candidates", "chunk_strategy",
            "chunk_size", "chunk_overlap", "answer_context_tokens",
        )
    }  # fmt: skip
    with open_library(**fixed) as library:
        service: AnswerService = library.client.app.state.answers
        service.llm.check()
        known = list(zip(library.questions, library.answers, strict=True))
        random.Random(1).shuffle(known)  # noqa: S311 (the same questions every time)
        known = known[: options.answerable]
        unknown = library.unanswerable[: options.unanswerable]
        pause = options.wait * (2 if options.rewrite else 1)

        rows, admitted = [], []
        for place, (item, correct) in enumerate(known):
            if place:
                time.sleep(pause)
            result = ask(service, item["question"], options.rewrite)
            result["correct"] = correct
            rows.append(result)
            report(options.show, item["question"], result)
        for question in unknown:
            time.sleep(pause)
            result = ask(service, question, options.rewrite)
            admitted.append(result["status"] == "not_enough_evidence")
            report(options.show, question, result)

        answered = [row for row in rows if row["status"] == "answered"]
        quotes = sum(row["checks"]["citations"] for row in rows)
        verified = sum(row["checks"]["verified"] for row in rows)
        print(f"\n{service.llm.label}, {service.llm.name}, rewriting: {options.rewrite}\n")
        print("| Measure | Result |\n| --- | --- |")
        found = [bool(row["found"] & row["correct"]) for row in rows]
        print(f"| Answer was in the passages | {share(found)} |")
        print(f"| Answered | {share([row['status'] == 'answered' for row in rows])} |")
        print(f"| Right source | {share([bool(r['sources'] & r['correct']) for r in rows])} |")
        print(f"| Verified quotes | {verified} of {quotes} |")
        print(
            "| Sourced sentences | "
            f"{share([not row['checks']['uncited_sentences'] for row in answered])} |"
        )
        print(f"| Admitted | {share(admitted)} |")


def report(show: bool, question: str, result: dict) -> None:
    if show:
        text = re.sub(r"\s+", " ", result["text"])
        print(f"- {question}\n    {result['status']}: {text}", flush=True)
        for quote in result["not_found"]:
            print(f"    quote not found: {quote}")


if __name__ == "__main__":
    main()
