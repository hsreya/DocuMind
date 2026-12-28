import io
import time

import numpy as np
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select, text

from app.chunking.tokens import ESTIMATE
from app.config import Settings
from app.db import make_engine, migrate
from app.embeddings.embedder import passage_input
from app.indexing.vectors import VectorIndex
from app.main import create_app
from app.models import ChunkEmbedding, DocumentChunk
from tests import samples
from tests.fakes import FakeEmbedder

PETS = b"Cats purr when they are content.\n\n" + b"Dogs bark at strangers. " * 60
TAXES = b"Tax returns are due in April every year."


def nearest(client, text, **filters):
    body = {"query": text, "mode": "semantic", "rerank": False, "filters": filters}
    response = client.post("/api/search", json=body)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def code(response):
    return response.json()["error"]["code"]


def count(client, table):
    with client.app.state.service.sessions() as session:
        return session.scalar(select(func.count()).select_from(table))


def wait_until(condition, timeout=30):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


# --- vector index ---


def unit(*values):
    vector = np.array(values, dtype=np.float32)
    return vector / np.linalg.norm(vector)


def test_vector_index_orders_filters_replaces_and_removes():
    index = VectorIndex(2)
    index.replace("a", [1, 2], np.stack([unit(1, 0), unit(1, 1)]))
    index.replace("b", [3], np.stack([unit(0, 1)]))
    found = index.search(unit(1, 0), 10)
    assert [key for key, _ in found] == [1, 2, 3]
    assert found[1][1] == pytest.approx(2**-0.5)
    assert [key for key, _ in index.search(unit(1, 0), 10, np.array([3, 99]))] == [3]
    assert index.search(unit(1, 0), 10, np.array([])) == []

    index.replace("a", [4], np.stack([unit(1, 0)]))
    assert [key for key, _ in index.search(unit(1, 0), 10)] == [4, 3]
    index.remove("a")
    index.remove("a")
    assert len(index) == 1


def test_vector_index_refuses_wrong_dimensions():
    with pytest.raises(ValueError, match="Expected"):
        VectorIndex(3).replace("a", [1], np.zeros((1, 2)))


# --- what the model reads ---


def test_context_is_shortened_before_text_is_lost():
    text, context = "one two three", "alpha beta gamma delta"
    assert passage_input(text, "", ESTIMATE, 10) == text
    assert passage_input(text, context, ESTIMATE, 10) == f"{context}\n{text}"
    assert passage_input(text, context, ESTIMATE, 5) == f"alpha beta\n{text}"
    assert passage_input(text, context, ESTIMATE, 3) == text


def test_settings_refuse_chunks_the_model_cannot_read():
    small = "sentence-transformers/all-MiniLM-L6-v2"
    with pytest.raises(ValidationError, match="at most 254"):
        Settings(_env_file=None, embedding_model=small)
    Settings(_env_file=None, embedding_model=small, chunk_size=200)
    with pytest.raises(ValidationError, match="must be one of"):
        Settings(_env_file=None, embedding_model="unknown/model")


# --- the life of a document in the index ---


def test_documents_are_indexed_and_found(client, upload, wait):
    pets = wait(upload("pets.txt", PETS).json()["id"])
    taxes = wait(upload("taxes.txt", TAXES).json()["id"])
    assert pets["index_status"] == "indexed"
    assert pets["embedding_model"] == pets["token_counter"] == "fake@111111111111"
    assert pets["embedded_count"] == pets["chunk_count"]

    best = nearest(client, "When are tax returns due?")[0]
    assert (best["document_name"], best["line_start"]) == ("taxes.txt", 1)
    assert 0 < best["semantic"]["score"] <= 1
    only = nearest(client, "tax returns", document_ids=[pets["id"]])
    assert {hit["document_id"] for hit in only} == {pets["id"]}

    index = client.get("/api/index").json()
    assert index["vectors"] == pets["chunk_count"] + taxes["chunk_count"]
    assert index["documents"] == {"pending": 0, "indexing": 0, "indexed": 2, "failed": 0}


def test_section_names_are_part_of_what_is_embedded(upload, wait, embedder):
    wait(upload("a.md", b"# Holidays\n\nTen days per year.").json()["id"])
    assert embedder.embedded == ["Holidays\nHolidays\n\nTen days per year."]


def test_delete_removes_vectors(client, upload, wait):
    document = wait(upload("pets.txt", PETS).json()["id"])
    client.delete(f"/api/documents/{document['id']}")
    assert nearest(client, "cats") == []
    assert count(client, ChunkEmbedding) == 0
    assert client.get("/api/index").json()["vectors"] == 0


def test_reprocessing_embeds_only_new_chunks(client, upload, wait, embedder):
    document = wait(upload("pets.txt", PETS).json()["id"])
    url = f"/api/documents/{document['id']}/reprocess"

    embedder.embedded.clear()
    client.post(url)
    same = wait(document["id"])
    assert (same["embedded_count"], embedder.embedded) == (0, [])
    assert nearest(client, "cats purr")[0]["index"] == 0

    chunking = {"strategy": "sentence", "chunk_size": 60, "chunk_overlap": 0}
    client.post(url, json={"chunking": chunking})
    changed = wait(document["id"])
    assert changed["embedded_count"] > 0
    assert count(client, ChunkEmbedding) == count(client, DocumentChunk) == changed["chunk_count"]
    assert client.get("/api/index").json()["vectors"] == changed["chunk_count"]


def test_index_survives_a_restart_without_embedding_again(settings, client, upload, wait):
    wait(upload("taxes.txt", TAXES).json()["id"])
    fresh = FakeEmbedder()
    with TestClient(create_app(settings, fresh)) as restarted:
        assert nearest(restarted, "tax returns")[0]["document_name"] == "taxes.txt"
        assert fresh.embedded == ["tax returns"]


def test_changing_the_model_reindexes_and_never_mixes(settings, client, upload, wait):
    document = wait(upload("pets.txt", PETS).json()["id"])
    other = FakeEmbedder("other", dimensions=64, max_tokens=102)
    with TestClient(create_app(settings, other)) as restarted:
        url = f"/api/documents/{document['id']}"
        wait_until(lambda: restarted.get(url).json()["index_status"] == "indexed")
        after = restarted.get(url).json()
        assert after["embedding_model"] == "other@111111111111"
        assert after["chunking"]["chunk_size"] == 100, "chunks shrink to what the model reads"
        with restarted.app.state.service.sessions() as session:
            assert set(session.scalars(select(ChunkEmbedding.model_key))) == {other.model.key}
        assert nearest(restarted, "cats purr")[0]["index"] == 0


def test_without_the_model_text_stays_readable_and_retry_works(client, upload, wait, embedder):
    embedder.available = False
    document = wait(upload("pets.txt", PETS).json()["id"])
    assert (document["status"], document["index_status"]) == ("ready", "failed")
    assert document["index_error"] == "The embedding model is not there."
    assert document["token_counter"] == "estimate-v1"
    assert client.get(f"/api/documents/{document['id']}/chunks").json()["total"] > 0
    failed = client.post("/api/search", json={"query": "cats", "mode": "semantic"})
    assert (failed.status_code, code(failed)) == (503, "model_unavailable")

    embedder.available = True
    assert client.post("/api/index/retry").json() == {"queued": 1}
    document = wait(document["id"])
    assert document["index_status"] == "indexed"
    assert document["token_counter"] == embedder.model.key
    assert client.post("/api/index/retry").json() == {"queued": 0}


def test_semantic_chunking_needs_the_model(client, upload, wait, embedder):
    document = wait(upload("pets.txt", PETS).json()["id"])
    embedder.available = False
    config = {"strategy": "semantic", "chunk_size": 100, "chunk_overlap": 0}
    preview = client.post(f"/api/documents/{document['id']}/chunks/preview", json=config)
    assert code(preview) == "model_unavailable"
    client.post(f"/api/documents/{document['id']}/reprocess", json={"chunking": config})
    assert wait(document["id"])["error_code"] == "model_unavailable"


def test_chunks_longer_than_the_model_reads_are_refused(client, upload, wait):
    document = wait(upload("taxes.txt", TAXES).json()["id"])
    config = {"strategy": "fixed", "chunk_size": 511, "chunk_overlap": 0}
    base = f"/api/documents/{document['id']}"
    assert code(client.post(f"{base}/chunks/preview", json=config)) == "chunk_too_large"
    refused = client.post(f"{base}/reprocess", json={"chunking": config})
    assert code(refused) == "chunk_too_large"
    assert client.get("/api/config").json()["max_chunk_tokens"] == 510


def test_phase_one_library_is_kept_and_indexed(settings, embedder):
    """Upgrading must not lose documents that were added before the index existed."""
    settings.data_dir.mkdir(parents=True)
    engine = make_engine(settings.database_url)
    migrate(engine, "0001")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO documents (id, filename, file_type, mime_type, size_bytes, sha256,"
                " status, char_count, block_count, chunk_count, chunking, token_counter,"
                " extraction, warnings, timings_ms, created_at) VALUES ('d1', 'old.txt', 'txt',"
                " 'text/plain', 9, 'x', 'ready', 9, 1, 0, '{}', 'estimate-v1', '{}', '[]', '{}',"
                " '2026-01-01 00:00:00.000000')"
            )
        )
        connection.execute(
            text(
                'INSERT INTO document_blocks (document_id, "index", type, text, line_start,'
                " line_end, section_path, ocr) VALUES ('d1', 0, 'paragraph', 'Old words', 1, 1,"
                " '[]', 0)"
            )
        )
    engine.dispose()
    with TestClient(create_app(settings, embedder)) as client:
        url = "/api/documents/d1"
        wait_until(lambda: client.get(url).json()["index_status"] == "indexed")
        assert nearest(client, "old words")[0]["text"] == "Old words"


def test_policy_answers_come_from_the_right_page(client, upload, wait, tmp_path):
    content = samples.policy_pdf(tmp_path / "p.pdf").read_bytes()
    wait(upload("p.pdf", content).json()["id"])
    assert nearest(client, "how long are audit logs kept")[0]["page_start"] == 4


def test_phase_two_chunks_become_searchable_by_keyword(settings, embedder, reranker):
    """The upgrade rebuilds the chunk table, so every row has to arrive in the new one."""
    with TestClient(create_app(settings, embedder, reranker)) as client:
        service = client.app.state.service
        document = service.accept(io.BytesIO(PETS), "pets.txt", "text/plain")
        service.process(document.id)
        service.indexing.index(document.id)
        url = f"/api/documents/{document.id}/chunks"
        before = client.get(url).json()
    engine = make_engine(settings.database_url)
    migrate_down(engine, "0002")
    engine.dispose()
    with TestClient(create_app(settings, embedder, reranker)) as client:
        assert client.get(url).json() == before
        body = {"query": "purr", "mode": "keyword", "rerank": False}
        found = client.post("/api/search", json=body).json()["items"]
        assert found[0]["chunk_id"] == before["items"][0]["chunk_id"]


def migrate_down(engine, revision):
    config = Config()
    config.set_main_option("script_location", "app/migrations")
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.commit()
        with connection.begin():
            config.attributes["connection"] = connection
            command.downgrade(config, revision)
