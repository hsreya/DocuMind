import pytest
from sqlalchemy import text, update

from app.models import Document, DocumentChunk
from app.retrieval.context import assemble_context
from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.keyword import extract_terms
from app.retrieval.models import Hit
from tests import samples

GUIDE = """# Setup

Install version ZX-4410 of the driver before reporting problems.

# Limits

The best practice is to keep each queue below ninety items.
"""
MEMO = "Quarterly travel budgets are frozen.\n\nThe driver of the van is Señor Peña."


def code(response):
    return response.json()["error"]["code"]


@pytest.fixture
def library(client, upload, wait, tmp_path):
    files = {
        "guide.md": GUIDE.encode(),
        "memo.txt": MEMO.encode(),
        "policy.pdf": samples.policy_pdf(tmp_path / "p.pdf").read_bytes(),
    }
    return {name: wait(upload(name, content).json()["id"])["id"] for name, content in files.items()}


@pytest.fixture
def search(client):
    def _search(query, mode="hybrid", rerank=False, **options):
        body = {"query": query, "mode": mode, "rerank": rerank, **options}
        response = client.post("/api/search", json=body)
        assert response.status_code == 200, response.text
        return response.json()

    return _search


def names(result):
    return [hit["document_name"] for hit in result["items"]]


# --- parts ---


def test_terms_skip_common_words_and_keep_phrases():
    assert extract_terms("What is the retention of audit logs?") == ["retention", "audit", "logs"]
    assert extract_terms('the "due date" of Error ZX-4410') == ["due date", "error", "zx", "4410"]
    assert extract_terms("to be or not to be") == ["to", "be", "or", "not"]
    assert extract_terms('?! "" *') == []


def test_fusion_rewards_agreement():
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["c", "d"]])
    assert [key for key, _ in fused] == ["c", "a", "b", "d"]
    assert dict(fused)["c"] == pytest.approx(1 / 63 + 1 / 61)


# --- modes ---


def test_keyword_search_finds_exact_codes_and_word_forms(library, search):
    result = search("ZX-4410", mode="keyword")
    assert names(result) == ["guide.md"]
    hit = result["items"][0]
    assert (hit["keyword"]["rank"], hit["semantic"], hit["fused_score"]) == (1, None, None)
    assert hit["keyword"]["score"] > 0
    assert names(search("installing", mode="keyword")) == ["guide.md"]
    assert names(search("pena", mode="keyword")) == ["memo.txt"]
    assert search("nonexistentword", mode="keyword")["items"] == []


@pytest.mark.parametrize("query", ['"', "a AND (b", "NEAR(x y)", "text:foo*", "'; DROP TABLE x"])
def test_query_syntax_is_treated_as_plain_text(library, search, query):
    search(query, mode="keyword")


def test_hybrid_shows_where_each_result_came_from(library, search):
    result = search("driver version")
    best = result["items"][0]
    assert best["document_name"] == "guide.md"
    expected = 1 / (60 + best["semantic"]["rank"]) + 1 / (60 + best["keyword"]["rank"])
    assert best["fused_score"] == pytest.approx(expected)
    diagnostics = result["diagnostics"]
    assert diagnostics["keywords"] == ["driver", "version"]
    assert diagnostics["timings_ms"].keys() == {"semantic", "keyword"}
    assert diagnostics["keyword_candidates"] == 2


def test_keyword_search_works_without_the_embedding_model(library, search, embedder):
    embedder.available = False
    assert names(search("travel budgets", mode="keyword")) == ["memo.txt"]


# --- reranking ---


def test_reranker_reorders_candidates(library, search, reranker):
    before = search("queue driver items")
    after = search("queue driver items", rerank=True)
    assert "best practice" in after["items"][0]["text"]
    assert after["items"][0]["relevance"] == 0.9
    assert after["diagnostics"]["reranked"] is True
    assert {h["chunk_id"] for h in before["items"]} == {h["chunk_id"] for h in after["items"]}
    assert any(passage.startswith("Limits\n") for passage in reranker.seen)


def test_results_beyond_the_reranked_ones_stay_below(client, library, search):
    client.app.state.search.rerank_candidates = 2
    items = search("driver", mode="semantic", rerank=True)["items"]
    assert [item["relevance"] is None for item in items] == [False, False] + [True] * (
        len(items) - 2
    )


def test_missing_reranker_is_reported(client, library, reranker):
    reranker.available = False
    response = client.post("/api/search", json={"query": "driver"})
    assert (response.status_code, code(response)) == (503, "reranker_unavailable")
    fine = client.post("/api/search", json={"query": "driver", "rerank": False})
    assert fine.status_code == 200


# --- filters ---


@pytest.mark.parametrize("mode", ["semantic", "keyword", "hybrid"])
def test_filters_apply_in_every_mode(client, library, search, mode):
    query = "driver audit logs passwords budgets queue items"

    def found(**filters):
        return search(query, mode=mode, filters=filters, limit=50)["items"]

    everything = found()
    assert {hit["document_name"] for hit in everything} == set(library)
    assert {h["document_id"] for h in found(document_ids=[library["memo.txt"]])} == {
        library["memo.txt"]
    }
    assert {h["document_name"] for h in found(file_types=["md", "txt"])} == {"guide.md", "memo.txt"}
    assert {h["section_title"] for h in found(section="limit")} == {"Limits"}
    pages = found(page_from=2, page_to=3)
    assert pages
    assert {h["page_start"] for h in pages} <= {2, 3}
    assert found(document_ids=[]) == []
    assert found(section="100%") == []

    with client.app.state.service.sessions.begin() as session:
        session.execute(
            update(Document)
            .where(Document.id == library["memo.txt"])
            .values(created_at=text("'2020-05-10 23:59:00'"))
        )
    # 23:59 UTC on 10 May is already 11 May in India.
    midnight = "2020-05-11T00:00:00+05:30"
    assert found(added_before=midnight) == []
    assert "memo.txt" in {h["document_name"] for h in found(added_from=midnight)}
    later = "2020-05-12T00:00:00+05:30"
    assert {h["document_name"] for h in found(added_before=later)} == {"memo.txt"}


def test_bad_requests(client):
    def post(**body):
        return code(client.post("/api/search", json=body))

    assert post(query="  ") == "invalid_request"
    assert post(query="x", filters={"page_from": 3, "page_to": 2}) == "invalid_request"
    assert post(query="x", mode="magic") == "invalid_request"


# --- the keyword index follows the library ---


def index_is_sound(client):
    with client.app.state.service.sessions() as session:
        # Compares every row of the index with the chunks and raises on a difference.
        session.execute(
            text("INSERT INTO chunk_search(chunk_search, rank) VALUES ('integrity-check', 1)")
        )
    return True


def test_keyword_index_follows_reprocessing_and_deletion(client, library, search, wait):
    chunking = {"strategy": "fixed", "chunk_size": 50, "chunk_overlap": 0}
    url = f"/api/documents/{library['guide.md']}"
    client.post(f"{url}/reprocess", json={"chunking": chunking})
    wait(library["guide.md"])
    assert names(search("ZX-4410", mode="keyword")) == ["guide.md"]
    assert index_is_sound(client)
    client.delete(url)
    assert search("ZX-4410", mode="keyword")["items"] == []
    assert index_is_sound(client)


# --- context for answers ---


def chunk(document, index, words, start, section="S"):
    return DocumentChunk(
        id=f"{document}{index}",
        document_id=document,
        index=index,
        text=words,
        context=section,
        char_start=start,
        char_end=start + len(words),
        section_path=[section],
        page_start=index + 1,
        page_end=index + 1,
        token_count=len(words.split()),
    )


def test_context_joins_neighbours_without_repeating_the_overlap():
    full = "one two three four five six"
    first, second = chunk("a", 0, full[:18], 0), chunk("a", 1, full[8:], 8)
    other = chunk("a", 2, "another section", 29, section="T")
    context = assemble_context([Hit(c, "a.txt") for c in (second, other, first)], 100)
    assert [p.text for p in context.passages] == [full, "another section"]
    assert [c.index for c in context.passages[0].chunks] == [0, 1]


def test_context_respects_the_budget_and_drops_copies():
    hits = [
        Hit(chunk("a", 0, "alpha beta gamma delta", 0), "a"),
        Hit(chunk("b", 0, "Alpha, beta gamma delta.", 0), "b"),
        Hit(chunk("c", 0, "completely different words here", 0), "c"),
        Hit(chunk("d", 0, "short one", 0), "d"),
    ]
    context = assemble_context(hits, 6)
    assert [p.document_id for p in context.passages] == ["a", "d"]
    assert (context.duplicates, context.over_budget, context.token_count) == (1, 1, 6)


def test_context_leaves_room_for_other_documents():
    long = [chunk("a", i * 2, f"w{i}a w{i}b w{i}c w{i}d", i * 100) for i in range(5)]
    hits = [Hit(c, "a") for c in long] + [Hit(chunk("b", 0, "x1 x2 x3 x4", 0), "b")]
    assert {p.document_id for p in assemble_context(hits, 12).passages} == {"a", "b"}
    alone = assemble_context(hits[:-1], 12)
    assert len(alone.passages) == 3


def test_search_can_return_the_context(library, search):
    result = search("audit logs retention", context_tokens=100)
    passages = result["context"]["passages"]
    assert passages[0]["number"] == 1
    assert passages[0]["page_start"] == 4
    assert result["context"]["token_count"] <= 100
    assert search("audit logs")["context"] is None


# --- collections ---


def test_collections(client, library, search):
    created = client.post("/api/collections", json={"name": "  Work   papers "})
    assert created.status_code == 201
    collection = created.json()
    assert (collection["name"], collection["document_ids"]) == ("Work papers", [])
    assert code(client.post("/api/collections", json={"name": "Work papers"})) == "name_taken"
    assert code(client.post("/api/collections", json={"name": " "})) == "invalid_request"

    url = f"/api/collections/{collection['id']}"
    members = [library["memo.txt"], library["guide.md"]]
    updated = client.put(f"{url}/documents", json={"document_ids": members}).json()
    assert set(updated["document_ids"]) == set(members)
    assert code(client.put(f"{url}/documents", json={"document_ids": ["x"]})) == (
        "document_not_found"
    )
    assert client.get("/api/collections").json()["items"] == [updated]

    found = search("audit driver", filters={"collection_ids": [collection["id"]]}, limit=50)
    assert set(names(found)) == {"memo.txt", "guide.md"}
    listed = client.get("/api/documents", params={"collection_id": collection["id"]}).json()
    assert listed["total"] == 2

    client.delete(f"/api/documents/{library['memo.txt']}")
    (left,) = client.get("/api/collections").json()["items"]
    assert left["document_ids"] == [library["guide.md"]]
    assert client.patch(url, json={"name": "Archive"}).json()["name"] == "Archive"
    assert client.delete(url).status_code == 204
    assert client.get(f"/api/documents/{library['guide.md']}").status_code == 200
    assert code(client.patch(url, json={"name": "x"})) == "collection_not_found"
