"""Composition root: builds every adapter from Settings. The only place that knows which
concrete provider is used; everything else depends on the protocols."""

from __future__ import annotations

from functools import cached_property

from packages.core.config import Settings, get_settings
from packages.db.session import Database


class Container:
    def __init__(self, settings: Settings | None = None, **overrides):
        self.settings = settings or get_settings()
        self._overrides = overrides

    def _o(self, name: str):
        return self._overrides.get(name)

    @cached_property
    def db(self) -> Database:
        return self._o("db") or Database(self.settings.resolved_database_url, echo=self.settings.db_echo)

    @cached_property
    def storage(self):
        if self._o("storage"):
            return self._o("storage")
        s = self.settings
        if s.storage_backend == "s3":
            from packages.storage.s3 import S3ObjectStorage

            st = S3ObjectStorage(
                s.object_storage_endpoint,
                s.object_storage_bucket,
                s.object_storage_access_key,
                s.object_storage_secret_key,
                s.object_storage_secure,
                s.object_storage_public_endpoint,
            )
            st.ensure_bucket()
            return st
        from packages.storage.local import LocalObjectStorage

        return LocalObjectStorage(s.storage_root, s.jwt_secret, s.public_base_url)

    @cached_property
    def index(self):
        if self._o("index"):
            return self._o("index")
        if self.settings.index_backend == "qdrant":
            from packages.indexing.qdrant_index import QdrantIndex

            return QdrantIndex(self.settings.qdrant_url, self.settings.qdrant_api_key)
        from packages.indexing.local_index import LocalIndex

        return LocalIndex(self.settings.index_root)

    @cached_property
    def embedder(self):
        if self._o("embedder"):
            return self._o("embedder")
        s = self.settings
        if s.embedding_provider == "fastembed":
            from packages.embeddings.providers import FastEmbedEmbedder

            return FastEmbedEmbedder(s.embedding_model, s.embedding_dim, cuda=s.onnx_cuda)
        from packages.embeddings.providers import HashEmbedder

        return HashEmbedder(s.embedding_dim)

    @cached_property
    def index_manager(self):
        from packages.indexing.service import IndexManager

        return IndexManager(self.index, self.settings.index_alias, self.embedder.dim)

    @cached_property
    def reranker(self):
        if self._o("reranker"):
            return self._o("reranker")
        from packages.reranking import rerankers

        p = self.settings.reranker_provider
        if p == "cross-encoder":
            return rerankers.CrossEncoderReranker(self.settings.reranker_model, cuda=self.settings.onnx_cuda)
        if p == "none":
            return rerankers.NoReranker()
        return rerankers.LexicalReranker()

    @cached_property
    def ocr(self):
        if self._o("ocr"):
            return self._o("ocr")
        p = self.settings.ocr_provider
        if p == "rapidocr":
            from packages.ocr.providers import RapidOCRProvider

            return RapidOCRProvider()
        if p == "fake":
            from packages.ocr.providers import FakeOCRProvider

            return FakeOCRProvider()
        from packages.ocr.base import NoOCR

        return NoOCR()

    @cached_property
    def figure_reader(self):
        """Vision model that reads charts at ingestion (FIGURE_READER), or None."""
        if self._o("figure_reader"):
            return self._o("figure_reader")
        if self.settings.figure_reader == "ollama":
            from packages.figures.reader import OllamaFigureReader

            return OllamaFigureReader(self.settings)
        return None

    @cached_property
    def generator(self):
        if self._o("generator"):
            return self._o("generator")
        if self.settings.llm_provider == "ollama":
            from packages.generation.ollama_generator import OllamaGenerator

            return OllamaGenerator(self.settings)
        from packages.generation.extractive import ExtractiveGenerator

        # with a semantic embedder, sentence selection also uses meaning, not only shared words
        return ExtractiveGenerator(embedder=self.embedder if self.semantic_embedder else None)

    @property
    def semantic_embedder(self) -> bool:
        return getattr(self.embedder, "name", "hash") != "hash"

    @cached_property
    def queue(self):
        if self._o("queue"):
            return self._o("queue")
        from packages.ingestion.queue import build_queue

        return build_queue(self)

    @cached_property
    def retrieval(self):
        from packages.retrieval.service import RetrievalService

        return RetrievalService(self)

    @cached_property
    def query_service(self):
        from packages.answering.service import QueryService

        return QueryService(self)

    def init_infra(self) -> None:
        """Create the active index collection (alias) if missing and refuse to serve an index that
        was built with a different embedding model (vectors would be silently incomparable)."""
        from sqlalchemy import select

        from packages.db.models import IndexVersion, utcnow

        name = self.index_manager.ensure_active(self.settings.index_version)
        current = self.embedder.model_version
        with self.db.session_scope() as s:
            iv = s.scalars(select(IndexVersion).where(IndexVersion.name == name)).first()
            if iv is None:
                s.add(
                    IndexVersion(
                        name=name,
                        alias=self.settings.index_alias,
                        status="active",
                        embedding_model=current,
                        chunker=self.settings.chunker,
                        activated_at=utcnow(),
                    )
                )
            elif iv.embedding_model != current:
                raise RuntimeError(
                    f"active index '{name}' was built with {iv.embedding_model} but EMBEDDING_PROVIDER gives {current}; "
                    "rebuild it first: python -m scripts.rebuild_index --version <new>"
                )
