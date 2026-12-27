"""What routes need from the application."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.ingestion.service import IngestionService, IngestionWorker


def get_service(request: Request) -> IngestionService:
    return request.app.state.service


def get_worker(request: Request) -> IngestionWorker:
    return request.app.state.worker


Service = Annotated[IngestionService, Depends(get_service)]
Worker = Annotated[IngestionWorker, Depends(get_worker)]


def get_session(service: Service):
    with service.sessions() as session:
        yield session


Db = Annotated[Session, Depends(get_session)]
