from fastapi import APIRouter, Response
from sqlalchemy import delete, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import Db
from app.errors import Conflict, NotFound
from app.models import Collection, CollectionDocument, Document
from app.schemas import (
    CollectionDocuments,
    CollectionIn,
    CollectionList,
    CollectionOut,
    ErrorResponse,
)

router = APIRouter(
    prefix="/api/collections",
    tags=["collections"],
    responses={"4XX": {"model": ErrorResponse}},
)


def _find(session: Session, collection_id: str) -> Collection:
    collection = session.get(Collection, collection_id)
    if collection is None:
        raise NotFound("collection_not_found", "This collection does not exist.")
    return collection


def _out(session: Session, collections: list[Collection]) -> list[CollectionOut]:
    members: dict[str, list[str]] = {collection.id: [] for collection in collections}
    for collection_id, document_id in session.execute(
        select(CollectionDocument.collection_id, CollectionDocument.document_id)
        .where(CollectionDocument.collection_id.in_(members))
        .order_by(CollectionDocument.document_id)
    ):
        members[collection_id].append(document_id)
    return [
        CollectionOut(id=c.id, name=c.name, document_ids=members[c.id], created_at=c.created_at)
        for c in collections
    ]


def _save(session: Session) -> None:
    try:
        session.commit()
    except IntegrityError as exc:
        raise Conflict("name_taken", "Another collection already has this name.") from exc


@router.get("")
def list_collections(session: Db) -> CollectionList:
    collections = session.scalars(select(Collection).order_by(Collection.name)).all()
    return CollectionList(items=_out(session, list(collections)))


@router.post("", status_code=201)
def create_collection(body: CollectionIn, session: Db) -> CollectionOut:
    collection = Collection(name=body.name)
    session.add(collection)
    _save(session)
    return _out(session, [collection])[0]


@router.patch("/{collection_id}")
def rename_collection(collection_id: str, body: CollectionIn, session: Db) -> CollectionOut:
    collection = _find(session, collection_id)
    collection.name = body.name
    _save(session)
    return _out(session, [collection])[0]


@router.delete("/{collection_id}", status_code=204)
def delete_collection(collection_id: str, session: Db) -> Response:
    """Delete the group. Its documents stay in the library."""
    session.delete(_find(session, collection_id))
    session.commit()
    return Response(status_code=204)


@router.put("/{collection_id}/documents")
def set_documents(collection_id: str, body: CollectionDocuments, session: Db) -> CollectionOut:
    """Replace the documents in a collection."""
    collection = _find(session, collection_id)
    wanted = set(body.document_ids)
    known = set(session.scalars(select(Document.id).where(Document.id.in_(wanted))))
    if missing := wanted - known:
        raise NotFound(
            "document_not_found",
            "Some documents do not exist.",
            {"document_ids": sorted(missing)},
        )
    session.execute(
        delete(CollectionDocument).where(CollectionDocument.collection_id == collection_id)
    )
    if wanted:
        session.execute(
            insert(CollectionDocument),
            [{"collection_id": collection_id, "document_id": d} for d in sorted(wanted)],
        )
    session.commit()
    return _out(session, [collection])[0]
