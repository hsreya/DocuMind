import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.ingestion.service import IngestionService
from app.main import create_app
from app.models import Document
from tests import samples


def code(response):
    return response.json()["error"]["code"]


def test_upload_process_and_inspect(client, upload, wait, tmp_path):
    content = samples.policy_pdf(tmp_path / "p.pdf").read_bytes()
    response = upload("Security Policy.pdf", content, "application/pdf")
    assert response.status_code == 202
    assert response.json()["status"] == "queued"

    document = wait(response.json()["id"])
    assert document["status"] == "ready", document["error_message"]
    assert (document["page_count"], document["title"]) == (4, "Security Policy")
    assert document["timings_ms"].keys() == {"extraction", "chunking", "embedding"}

    base = f"/api/documents/{document['id']}"
    chunks = client.get(f"{base}/chunks").json()
    assert chunks["total"] == document["chunk_count"] == 4
    incident = chunks["items"][2]
    assert incident["document_name"] == "Security Policy.pdf"
    assert (incident["page_start"], incident["section_title"]) == (3, "3 Incidents")
    assert "within 24 hours" in incident["text"]

    assert client.get(f"{base}/blocks", params={"page": 2}).json()["total"] == 2
    file = client.get(f"{base}/file")
    assert file.content == content
    assert file.headers["content-disposition"].startswith("inline")
    assert file.headers["x-content-type-options"] == "nosniff"


def test_docx_and_markdown_download_instead_of_opening(client, upload, wait, tmp_path):
    word = samples.contract_docx(tmp_path / "c.docx").read_bytes()
    for name, content in [("c.docx", word), ("g.md", samples.MARKDOWN.encode())]:
        document = wait(upload(name, content).json()["id"])
        assert document["status"] == "ready"
        file = client.get(f"/api/documents/{document['id']}/file")
        assert file.headers["content-disposition"].startswith("attachment")


@pytest.mark.parametrize(
    ("name", "content", "mime", "status", "expected"),
    [
        ("a.exe", b"MZ", "application/octet-stream", 415, "unsupported_type"),
        ("a.pdf", b"", "application/pdf", 422, "empty_file"),
        ("a.pdf", b"just text", "application/pdf", 415, "content_mismatch"),
        ("a.docx", b"PK\x03\x04 broken", "application/octet-stream", 415, "content_mismatch"),
        ("a.pdf", b"%PDF-1.7", "image/png", 415, "mime_mismatch"),
        ("a.txt", b"abc\x00\x01\x02", "text/plain", 422, "binary_content"),
        ("a.txt", b"a" * (1024 * 1024 + 1), "text/plain", 413, "file_too_large"),
        ("a.txt", b"a" * (3 * 1024 * 1024), "text/plain", 413, "file_too_large"),
    ],
)
def test_rejected_uploads(client, upload, settings, name, content, mime, status, expected):
    response = upload(name, content, mime)
    assert (response.status_code, code(response)) == (status, expected)
    assert client.get("/api/documents").json()["total"] == 0
    assert not any(path.is_file() for path in settings.data_dir.glob("*/*"))


def test_body_limit_applies_without_a_declared_length(client):
    def stream():
        yield b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\n'
        for _ in range(40):
            yield b"a" * 65536

    response = client.post(
        "/api/documents/upload",
        content=stream(),
        headers={"content-type": "multipart/form-data; boundary=x"},
    )
    assert (response.status_code, code(response)) == (413, "file_too_large")


def test_word_macros_and_zip_bombs_are_rejected(upload):
    macro = samples.docx_with_extra_entry("word/vbaProject.bin", b"x")
    assert code(upload("m.docx", macro)) == "macros_not_allowed"
    bomb = samples.docx_with_extra_entry("word/media/a.bin", b"\0" * (3 * 1024 * 1024))
    assert len(bomb) < 100_000
    assert code(upload("b.docx", bomb)) == "unpacked_too_large"


def test_corrupted_pdf_fails_with_a_clear_reason(upload, wait):
    document = wait(upload("bad.pdf", b"%PDF-1.7\n" + b"\x9f garbage" * 50).json()["id"])
    assert (document["status"], document["error_code"]) == ("failed", "corrupted_file")


def test_duplicate_upload_points_to_the_existing_document(client, upload):
    first = upload("a.txt", b"Same content").json()
    second = upload("renamed.txt", b"Same content")
    assert (second.status_code, code(second)) == (409, "duplicate_document")
    assert second.json()["error"]["details"]["document_id"] == first["id"]
    assert client.get("/api/documents").json()["total"] == 1


@pytest.mark.parametrize("name", ["../../evil.txt", "C:\\temp\\evil.txt", "ev\x00il.txt"])
def test_paths_in_file_names_are_dropped(client, settings, name):
    service: IngestionService = client.app.state.service
    document = service.accept(io.BytesIO(b"text"), name, "text/plain")
    assert document.filename == "evil.txt"
    assert [p.name for p in (settings.data_dir / "files").iterdir()] == [f"{document.id}.txt"]


def test_delete_removes_everything(client, upload, wait, settings):
    document_id = wait(upload("a.txt", b"Some text").json()["id"])["id"]
    assert client.delete(f"/api/documents/{document_id}").status_code == 204
    assert list((settings.data_dir / "files").iterdir()) == []
    for suffix in ("", "/file", "/blocks", "/chunks"):
        assert client.get(f"/api/documents/{document_id}{suffix}").status_code == 404
    assert upload("a.txt", b"Some text").status_code == 202


def test_reprocess_with_other_settings(client, upload, wait):
    text = "\n\n".join(f"Paragraph {i} has some words in it." for i in range(60)).encode()
    before = wait(upload("a.txt", text).json()["id"])
    base = f"/api/documents/{before['id']}"
    old_ids = [chunk["chunk_id"] for chunk in client.get(f"{base}/chunks").json()["items"]]

    wait_same = client.post(f"{base}/reprocess")
    assert wait_same.status_code == 202
    wait(before["id"])
    same_ids = [chunk["chunk_id"] for chunk in client.get(f"{base}/chunks").json()["items"]]
    assert same_ids == old_ids, "unchanged chunks keep their ids"

    chunking = {"strategy": "sentence", "chunk_size": 60, "chunk_overlap": 0}
    assert client.post(f"{base}/reprocess", json={"chunking": chunking}).status_code == 202
    after = wait(before["id"])
    assert after["chunking"] == chunking
    assert after["chunk_count"] > before["chunk_count"]


def test_reprocess_is_refused_while_active(client, upload, wait):
    document_id = wait(upload("a.txt", b"Some text").json()["id"])["id"]
    with client.app.state.service.sessions.begin() as session:
        session.execute(update(Document).values(status="processing"))
    assert code(client.post(f"/api/documents/{document_id}/reprocess")) == "already_processing"


def test_preview_changes_nothing(client, upload, wait):
    document = wait(upload("a.txt", b"One two three. " * 100).json()["id"])
    base = f"/api/documents/{document['id']}"
    config = {"strategy": "fixed", "chunk_size": 50, "chunk_overlap": 0}
    preview = client.post(f"{base}/chunks/preview", json=config).json()
    assert preview["stats"]["max_tokens"] <= 50
    assert preview["total"] > document["chunk_count"]
    assert client.get(base).json() == document


def test_list_filters_and_literal_wildcards(client, upload, wait):
    for name in ("alpha.txt", "beta.txt", "100%.md"):
        wait(upload(name, f"# {name}".encode()).json()["id"])
    assert client.get("/api/documents", params={"q": "ALPHA"}).json()["total"] == 1
    assert (
        client.get("/api/documents", params={"q": "%"}).json()["items"][0]["filename"] == "100%.md"
    )
    assert client.get("/api/documents", params={"file_type": "txt"}).json()["total"] == 2
    assert client.get("/api/documents", params={"status": "failed"}).json()["total"] == 0
    page = client.get("/api/documents", params={"limit": 1, "offset": 1}).json()
    assert (len(page["items"]), page["total"]) == (1, 3)


def test_interrupted_documents_resume_after_a_restart(settings, embedder):
    app = create_app(settings, embedder)
    with TestClient(app) as client:
        app.state.worker.stop()  # the server "dies" before the work is done
        app.state.service.accept(io.BytesIO(b"Some text"), "a.txt", "text/plain")
        with app.state.service.sessions.begin() as session:
            session.execute(update(Document).values(status="processing"))
    with TestClient(create_app(settings, embedder)) as client:
        import time

        for _ in range(600):
            (document,) = client.get("/api/documents").json()["items"]
            if document["status"] == "ready":
                return
            time.sleep(0.05)
    pytest.fail("The document was not picked up again.")


def test_other_websites_cannot_change_anything(client):
    files = {"file": ("a.txt", b"text", "text/plain")}
    evil = {"origin": "https://evil.example"}
    response = client.post("/api/documents/upload", files=files, headers=evil)
    assert (response.status_code, code(response)) == (403, "origin_not_allowed")
    allowed = {"origin": "http://localhost:5173"}
    assert client.post("/api/documents/upload", files=files, headers=allowed).status_code == 202


def test_unknown_hosts_are_refused(client):
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400


def test_errors_share_one_shape(client):
    assert code(client.get("/api/documents/nope")) == "document_not_found"
    assert code(client.get("/api/documents", params={"limit": 0})) == "invalid_request"
    assert code(client.get("/api/unknown")) == "http_error"


def test_health_and_config(client):
    assert client.get("/api/health").json()["status"] == "ok"
    config = client.get("/api/config").json()
    assert config["max_upload_mb"] == 1
    assert ".docx" in config["extensions"]


def test_models_and_migrations_agree(client):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.models import Base

    def in_models(name, type_, parents):
        return type_ != "table" or not name.startswith("chunk_search")

    engine = client.app.state.service.sessions.kw["bind"]
    with engine.connect() as connection:
        options = {
            "include_name": lambda name, type_, _: not (name or "").startswith("chunk_search")
        }
        context = MigrationContext.configure(connection, opts=options)
        assert compare_metadata(context, Base.metadata) == []
