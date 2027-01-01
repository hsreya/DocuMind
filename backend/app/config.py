"""Application settings, read from environment variables or a local .env file."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.chunking.models import ChunkingConfig, ChunkingStrategy
from app.embeddings.models import EMBEDDING_MODELS
from app.llm.providers import ProviderName
from app.retrieval.reranker import RERANKERS

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DOCUMIND_",
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8-sig",  # Windows editors may add a byte order mark
        extra="ignore",
    )

    data_dir: Path = BACKEND_DIR / "data"

    # There are no user accounts yet, so the API only answers to local hosts by default.
    allowed_hosts: list[str] = ["localhost", "127.0.0.1"]
    allowed_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    max_upload_mb: int = Field(default=50, ge=1, le=1024)
    max_pages: int = Field(default=2000, ge=1)
    # Upper bound on the unpacked size of a .docx, which is a zip archive.
    max_unpacked_mb: int = Field(default=300, ge=1)
    extraction_timeout_seconds: int = Field(default=300, ge=5)

    ocr_enabled: bool = False
    ocr_language: str = "eng"
    ocr_dpi: int = Field(default=300, ge=72, le=600)
    tessdata_dir: Path | None = None

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_batch_size: int = Field(default=32, ge=1, le=512)

    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L6-v2"
    # How many results of the first search the slower reranker reads.
    rerank_candidates: int = Field(default=20, ge=1, le=100)

    # The language model that writes answers. Only the chosen service is ever contacted.
    llm_provider: ProviderName = ProviderName.GEMINI
    llm_model: str | None = None  # the default of the provider when empty
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    answer_context_tokens: int = Field(default=3000, ge=500, le=32_000)

    chunk_strategy: ChunkingStrategy = ChunkingStrategy.STRUCTURE
    chunk_size: int = 350
    chunk_overlap: int = 50

    @model_validator(mode="after")
    def _check_models(self) -> "Settings":
        if self.embedding_model not in EMBEDDING_MODELS:
            raise ValueError(f"embedding_model must be one of {', '.join(EMBEDDING_MODELS)}")
        if self.reranker_model not in RERANKERS:
            raise ValueError(f"reranker_model must be one of {', '.join(RERANKERS)}")
        limit = EMBEDDING_MODELS[self.embedding_model].max_chunk_tokens
        if self.default_chunking().chunk_size > limit:
            raise ValueError(f"chunk_size must be at most {limit} for {self.embedding_model}")
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def database_url(self) -> str:
        return f"sqlite:///{(self.data_dir / 'documind.db').as_posix()}"

    def llm_key(self) -> str | None:
        key = getattr(self, f"{self.llm_provider.value}_api_key")
        return key.get_secret_value().strip() if key else None

    def default_chunking(self) -> ChunkingConfig:
        return ChunkingConfig(
            strategy=self.chunk_strategy,
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
