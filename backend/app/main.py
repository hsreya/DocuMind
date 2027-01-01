"""Application factory. Run with `uvicorn app.main:app`."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import sessionmaker
from starlette.exceptions import HTTPException

from app import __version__
from app.answering.service import AnswerService
from app.api import answers, collections, documents, index, search
from app.chunking.models import ChunkingStrategy
from app.config import Settings, get_settings
from app.db import make_engine, migrate
from app.embeddings.embedder import Embedder, SentenceTransformerEmbedder
from app.embeddings.models import EMBEDDING_MODELS
from app.errors import DocuMindError
from app.indexing.service import IndexingService
from app.ingestion.service import IngestionService, IngestionWorker
from app.ingestion.validation import EXTENSIONS
from app.llm.client import ChatModel, LanguageModel, NotConfigured
from app.llm.providers import PROVIDERS
from app.middleware import BodyLimitMiddleware, OriginMiddleware
from app.retrieval.reranker import RERANKERS, CrossEncoderReranker, Reranker
from app.retrieval.service import SearchService
from app.schemas import ConfigOut, HealthOut, LanguageModelOut
from app.storage import FileStorage

logger = logging.getLogger(__name__)


def _error(status: int, code: str, message: str, details: dict | None = None) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message": message, "details": details or {}}}, status
    )


def create_app(
    settings: Settings | None = None,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    llm: LanguageModel | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    embedder = embedder or SentenceTransformerEmbedder(
        EMBEDDING_MODELS[settings.embedding_model], settings.embedding_batch_size
    )
    provider = PROVIDERS[settings.llm_provider]
    llm = llm or ChatModel(
        provider,
        settings.llm_key(),
        f"DOCUMIND_{settings.llm_provider.value.upper()}_API_KEY",
        settings.llm_model,
    )
    reranker = reranker or CrossEncoderReranker(RERANKERS[settings.reranker_model])

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        engine = make_engine(settings.database_url)
        migrate(engine)
        sessions = sessionmaker(engine)
        service = IngestionService(
            settings,
            sessions,
            FileStorage(settings.data_dir),
            IndexingService(sessions, embedder),
        )
        app.state.search = SearchService(
            sessions,
            service.indexing,
            reranker,
            rerank_candidates=settings.rerank_candidates,
        )
        app.state.answers = AnswerService(
            sessions, app.state.search, llm, settings.answer_context_tokens
        )
        worker = IngestionWorker(service)
        app.state.service = service
        app.state.worker = worker
        worker.start()
        yield
        worker.stop()
        engine.dispose()

    app = FastAPI(title="DocuMind API", version=__version__, lifespan=lifespan)

    app.add_middleware(
        BodyLimitMiddleware,
        max_bytes=settings.max_upload_bytes + 64 * 1024,  # room for the multipart envelope
        message=f"The file is larger than {settings.max_upload_mb} MB.",
    )
    app.add_middleware(OriginMiddleware, allowed_origins=settings.allowed_origins)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

    @app.middleware("http")
    async def no_sniffing(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(DocuMindError)
    async def known_error(request: Request, exc: DocuMindError) -> JSONResponse:
        return _error(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [
            {"field": ".".join(str(part) for part in error["loc"]), "problem": error["msg"]}
            for error in exc.errors()
        ]
        return _error(
            422,
            "invalid_request",
            "The request is not valid.",
            jsonable_encoder({"fields": fields}),
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return _error(exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled error on %s", request.url.path, exc_info=exc)
        return _error(500, "internal_error", "Something went wrong on the server.")

    app.include_router(documents.router)
    app.include_router(index.router)
    app.include_router(search.router)
    app.include_router(answers.router)
    app.include_router(collections.router)

    @app.get("/api/health", tags=["system"])
    def health() -> HealthOut:
        return HealthOut(status="ok", version=__version__)

    @app.get("/api/config", tags=["system"])
    def config() -> ConfigOut:
        """What the frontend needs to know. Contains no secrets."""
        try:
            llm.check()
            configured = True
        except NotConfigured:
            configured = False
        return ConfigOut(
            max_upload_mb=settings.max_upload_mb,
            extensions=list(EXTENSIONS),
            ocr_enabled=settings.ocr_enabled,
            chunking=settings.default_chunking(),
            max_chunk_tokens=embedder.model.max_chunk_tokens,
            chunking_strategies=list(ChunkingStrategy),
            language_model=LanguageModelOut(
                service=llm.label,
                model=llm.name,
                configured=configured,
                privacy=provider.privacy,
            ),
        )

    return app


app = create_app()
