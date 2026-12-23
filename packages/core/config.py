"""Application settings.

Every provider (storage, index, queue, embeddings, reranker, OCR, LLM) is selected
through configuration so the same code runs fully offline (tests, laptop demo) or
against real infrastructure (Docker Compose / cloud) without code changes.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["local", "test", "staging", "production"] = "local"
    app_name: str = "enterprise-document-intelligence"
    data_dir: Path = REPO_ROOT / ".data"

    # --- metadata DB (source of truth) ---------------------------------
    database_url: str = ""  # empty -> sqlite file under data_dir
    db_echo: bool = False

    # --- auth -----------------------------------------------------------
    jwt_secret: str = "dev-only-change-me-dev-only-change-me"
    jwt_ttl_seconds: int = 8 * 3600
    dev_login_enabled: bool = True  # forced off outside local/test

    # --- object storage --------------------------------------------------
    storage_backend: Literal["local", "s3"] = "local"
    object_storage_endpoint: str = "http://minio:9000"
    object_storage_bucket: str = "documents"
    object_storage_access_key: str = ""
    object_storage_secret_key: str = ""
    object_storage_secure: bool = False
    object_storage_public_endpoint: str = ""  # host used in presigned URLs (browser-reachable)
    signed_url_ttl_seconds: int = 300
    # local-disk download links: empty = relative (/v1/files/...), so they work on whatever host and port
    # the UI was opened on; set it only when clients reach the API through another address
    public_base_url: str = ""

    # --- queue -----------------------------------------------------------
    queue_backend: Literal["inline", "memory", "redis"] = "inline"
    redis_url: str = "redis://redis:6379/0"
    max_job_retries: int = 3
    retry_base_delay_seconds: float = 2.0
    retry_max_delay_seconds: float = 60.0

    # --- search index ----------------------------------------------------
    index_backend: Literal["local", "qdrant"] = "local"
    qdrant_url: str = "http://qdrant:6333"
    qdrant_api_key: str = ""
    index_alias: str = "chunks"
    index_version: str = "v1"

    # --- providers ---------------------------------------------------------
    embedding_provider: Literal["hash", "fastembed"] = "hash"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    embedding_batch_size: int = 32
    reranker_provider: Literal["none", "lexical", "cross-encoder"] = "lexical"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    # run fastembed embeddings / cross-encoder on the GPU (needs onnxruntime-gpu; see docs/RUNPOD.md)
    onnx_cuda: bool = False
    ocr_provider: Literal["none", "rapidocr", "fake"] = "rapidocr"
    # extractive = offline, no LLM (tests); ollama = self-hosted Qwen 3.5 (project LLM)
    llm_provider: Literal["extractive", "ollama"] = "extractive"
    # 127.0.0.1, not localhost: another Ollama (e.g. a Docker container of another project) may also
    # publish port 11434 on IPv6, and "localhost" can resolve to ::1 and reach the wrong server
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3.5:4b"
    ollama_num_ctx: int = 8192
    ollama_think: bool = False
    llm_timeout_seconds: float = 180.0
    query_router: Literal["rules", "rules+llm"] = "rules"

    # --- ingestion ---------------------------------------------------------
    max_upload_bytes: int = 100 * 1024 * 1024
    chunker: Literal["fixed", "recursive", "structure", "parent_child"] = "structure"
    chunk_max_tokens: int = 220
    chunk_overlap_tokens: int = 40
    ocr_min_chars_per_page: int = 80
    # p2: charts drawn as vector graphics become figures; figures and OCR pages can be read by a
    # vision model (FIGURE_READER). p3: pages whose text is drawn as vector outlines go to OCR,
    # p4: the chart-reading prompt has no example values
    pipeline_version: str = "p4"
    # chart reading at ingestion: none | ollama (needs a model with the `vision` capability)
    figure_reader: Literal["none", "ollama"] = "none"
    figure_reader_model: str | None = None  # default: OLLAMA_MODEL

    # --- retrieval ----------------------------------------------------------
    retrieval_mode: Literal["dense", "sparse", "hybrid"] = "hybrid"
    dense_k: int = 60
    sparse_k: int = 60
    fusion_candidates: int = 40
    rrf_k: int = 60
    # preference for documents named in the question ("... for AMD", "the NETGEAR agreement"),
    # added to the rerank score in the final order; 0 disables (chosen on the validation splits)
    named_doc_boost: float = 0.2
    top_k: int = 8
    # passages given to the generator; larger models / contexts can take more (OLLAMA_NUM_CTX)
    evidence_max_items: int = 8
    query_cache_ttl_seconds: float = 120.0  # 0 disables the response cache (load tests)
    # abstention thresholds (calibrated by `scripts/calibrate_abstention.py`)
    abstain_min_rerank: float = 0.20
    abstain_min_coverage: float = 0.34
    # dense-similarity override, only applied with a semantic embedder (calibrated on validation)
    abstain_min_dense: float = 0.64
    citation_max_unsupported_rate: float = 0.5

    # --- observability ------------------------------------------------------
    otel_exporter_otlp_endpoint: str = ""
    otel_service_name: str = "edi-api"
    log_level: str = "INFO"

    @property
    def is_local(self) -> bool:
        return self.app_env in ("local", "test")

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(self.data_dir / 'edi.sqlite3').as_posix()}"

    @property
    def dev_login_allowed(self) -> bool:
        return self.dev_login_enabled and self.is_local

    @property
    def storage_root(self) -> Path:
        return self.data_dir / "objects"

    @property
    def index_root(self) -> Path:
        return self.data_dir / "index"


class _Holder:
    override: Settings | None = None


@lru_cache(maxsize=1)
def _load() -> Settings:
    return Settings()


def get_settings() -> Settings:
    return _Holder.override or _load()


def override_settings(settings: Settings | None) -> None:
    """Used by tests and scripts to inject a settings object."""
    _Holder.override = settings
    _load.cache_clear()


def settings_fields(**overrides: object) -> dict[str, object]:
    return {k: v for k, v in overrides.items() if v is not None}


__all__ = ["REPO_ROOT", "Field", "Settings", "get_settings", "override_settings"]
