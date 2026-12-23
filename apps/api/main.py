"""FastAPI gateway. Validates, authorizes, stores metadata and creates jobs; heavy
document processing never runs in the request path unless QUEUE_BACKEND=inline (demo)."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

import packages.observability.metrics  # noqa: F401  (register Prometheus metrics at startup)
from apps.api.middleware import errors
from apps.api.routes import admin, documents, query, system
from packages.core.config import REPO_ROOT, Settings, get_settings
from packages.observability.tracing import setup_tracing
from packages.runtime.container import Container


def create_app(
    settings: Settings | None = None, container: Container | None = None, migrate: bool | None = None
) -> FastAPI:
    settings = settings or get_settings()
    if not settings.is_local and (
        settings.jwt_secret.startswith("dev-only") or len(settings.jwt_secret) < 32
    ):
        raise RuntimeError("JWT_SECRET must be set to a strong secret outside local/test environments")
    c = container or Container(settings)
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        setup_tracing(settings.otel_service_name, settings.otel_exporter_otlp_endpoint)
        should_migrate = migrate if migrate is not None else settings.is_local
        if should_migrate:
            from packages.db.migrate import upgrade_head

            upgrade_head(settings.resolved_database_url)
        c.init_infra()
        c.embedder.embed_query("warm-up")  # load ONNX models before the first user query
        yield

    app = FastAPI(
        title="Enterprise Multimodal Document Intelligence",
        version="0.1.0",
        description="Evidence-first RAG: multimodal ingestion, hybrid retrieval, cited answers, ACL-aware, versioned.",
        lifespan=lifespan,
    )
    app.state.container = c
    errors.install(app)
    app.include_router(system.router)
    app.include_router(documents.router)
    app.include_router(query.router)
    app.include_router(admin.router)
    web = REPO_ROOT / "apps" / "web"
    if web.exists():
        app.mount("/ui", StaticFiles(directory=web, html=True), name="ui")

        @app.get("/", include_in_schema=False)
        def root():
            return RedirectResponse("/ui/")

    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("apps.api.main:create_app", factory=True, host="0.0.0.0", port=8000)
