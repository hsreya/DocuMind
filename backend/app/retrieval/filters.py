"""Turns search filters into database conditions."""

from datetime import UTC, datetime, time, timedelta

from sqlalchemy import ColumnElement, func, select

from app.models import CollectionDocument, Document, DocumentChunk, DocumentStatus
from app.retrieval.models import SearchFilters


def conditions(filters: SearchFilters) -> list[ColumnElement[bool]]:
    """Conditions on `Document` and `DocumentChunk`. Empty when nothing is filtered."""
    result: list[ColumnElement[bool]] = []
    if filters.document_ids is not None:
        result.append(Document.id.in_(filters.document_ids))
    if filters.collection_ids is not None:
        members = select(CollectionDocument.document_id).where(
            CollectionDocument.collection_id.in_(filters.collection_ids)
        )
        result.append(Document.id.in_(members))
    if filters.file_types is not None:
        result.append(Document.file_type.in_([file_type.value for file_type in filters.file_types]))
    if filters.added_from:
        result.append(Document.created_at >= datetime.combine(filters.added_from, time.min, UTC))
    if filters.added_to:
        end = datetime.combine(filters.added_to, time.min, UTC) + timedelta(days=1)
        result.append(Document.created_at < end)
    if filters.section and filters.section.strip():
        heading = func.json_each(DocumentChunk.section_path).table_valued("value")
        result.append(
            select(1)
            .select_from(heading)
            .where(heading.c.value.icontains(filters.section.strip(), autoescape=True))
            .exists()
        )
    # Formats without pages never match a page filter.
    if filters.page_from:
        result.append(DocumentChunk.page_end >= filters.page_from)
    if filters.page_to:
        result.append(DocumentChunk.page_start <= filters.page_to)
    if result:
        result.append(Document.status == DocumentStatus.READY)
    return result
