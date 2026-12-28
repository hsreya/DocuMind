"""keyword index and collections"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

_COLUMNS = (
    'id, document_id, "index", text, context, char_start, char_end, block_start, block_end,'
    " page_start, page_end, line_start, line_end, section_path, token_count, created_at"
)


def _chunk_columns() -> list[sa.Column]:
    return [
        sa.Column("document_id", sa.String(length=32), nullable=False),
        sa.Column("index", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("context", sa.Text(), nullable=False),
        sa.Column("char_start", sa.Integer(), nullable=False),
        sa.Column("char_end", sa.Integer(), nullable=False),
        sa.Column("block_start", sa.Integer(), nullable=False),
        sa.Column("block_end", sa.Integer(), nullable=False),
        sa.Column("page_start", sa.Integer(), nullable=True),
        sa.Column("page_end", sa.Integer(), nullable=True),
        sa.Column("line_start", sa.Integer(), nullable=True),
        sa.Column("line_end", sa.Integer(), nullable=True),
        sa.Column("section_path", sa.JSON(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("document_id", "index"),
    ]


def _replace_chunks_with(new_table: str) -> None:
    op.execute(f"INSERT INTO {new_table} ({_COLUMNS}) SELECT {_COLUMNS} FROM document_chunks")  # noqa: S608
    op.drop_table("document_chunks")
    op.rename_table(new_table, "document_chunks")
    op.create_index("ix_document_chunks_pages", "document_chunks", ["document_id", "page_start"])


def upgrade() -> None:
    op.create_table(
        "collections",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "collection_documents",
        sa.Column("collection_id", sa.String(length=32), nullable=False),
        sa.Column("document_id", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(["collection_id"], ["collections.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("collection_id", "document_id"),
    )
    op.create_index("ix_collection_documents_document", "collection_documents", ["document_id"])

    # The keyword index refers to chunks by a number, so chunks get a stable one.
    op.create_table(
        "new_chunks",
        sa.Column("key", sa.Integer(), nullable=False),
        sa.Column("id", sa.String(length=32), nullable=False),
        *_chunk_columns(),
        sa.PrimaryKeyConstraint("key"),
        sa.UniqueConstraint("id"),
        sqlite_autoincrement=True,
    )
    _replace_chunks_with("new_chunks")

    # The index stores no copy of the text. "porter" matches "report" with "reporting".
    op.execute(
        "CREATE VIRTUAL TABLE chunk_search USING fts5(text, context, content='document_chunks',"
        " content_rowid='key', tokenize='porter unicode61 remove_diacritics 2')"
    )
    op.execute("INSERT INTO chunk_search(chunk_search) VALUES ('rebuild')")
    # Triggers also run for cascading deletes, so the index cannot fall behind.
    op.execute(
        "CREATE TRIGGER chunk_search_insert AFTER INSERT ON document_chunks BEGIN"
        " INSERT INTO chunk_search(rowid, text, context)"
        " VALUES (new.key, new.text, new.context); END"
    )
    op.execute(
        "CREATE TRIGGER chunk_search_delete AFTER DELETE ON document_chunks BEGIN"
        " INSERT INTO chunk_search(chunk_search, rowid, text, context)"
        " VALUES ('delete', old.key, old.text, old.context); END"
    )
    op.execute(
        "CREATE TRIGGER chunk_search_update AFTER UPDATE OF text, context ON document_chunks BEGIN"
        " INSERT INTO chunk_search(chunk_search, rowid, text, context)"
        " VALUES ('delete', old.key, old.text, old.context);"
        " INSERT INTO chunk_search(rowid, text, context)"
        " VALUES (new.key, new.text, new.context); END"
    )


def downgrade() -> None:
    for event in ("insert", "delete", "update"):
        op.execute(f"DROP TRIGGER chunk_search_{event}")
    op.execute("DROP TABLE chunk_search")
    op.create_table(
        "old_chunks",
        sa.Column("id", sa.String(length=32), nullable=False),
        *_chunk_columns(),
        sa.PrimaryKeyConstraint("id"),
    )
    _replace_chunks_with("old_chunks")
    op.drop_table("collection_documents")
    op.drop_table("collections")
