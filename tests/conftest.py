from __future__ import annotations

import io
import uuid
import warnings
from pathlib import Path

import pytest

warnings.filterwarnings("ignore", category=DeprecationWarning)

from packages.core.config import Settings  # noqa: E402
from packages.runtime.container import Container  # noqa: E402


def make_settings(root: Path, **kw) -> Settings:
    base = dict(
        app_env="test",
        data_dir=root,
        queue_backend="inline",
        ocr_provider="fake",
        embedding_provider="hash",
        index_backend="local",
        storage_backend="local",
        llm_provider="extractive",
        database_url="",
        retry_base_delay_seconds=0.0,
        retry_max_delay_seconds=0.0,
    )
    base.update(kw)
    return Settings(**base)


def make_container(root: Path, **kw) -> Container:
    overrides = {
        k: kw.pop(k)
        for k in list(kw)
        if k in ("ocr", "queue", "embedder", "reranker", "generator", "index", "storage", "figure_reader")
    }
    c = Container(make_settings(root, **kw), **overrides)
    c.db.create_all()
    c.init_infra()
    return c


@pytest.fixture
def container(tmp_path) -> Container:
    return make_container(tmp_path)


USERS = {
    "acme": [
        ("admin@acme.test", "Admin", ["admin", "editor"], []),
        ("viewer@acme.test", "Viewer", ["viewer"], ["engineering"]),
        ("fin@acme.test", "Finance", ["finance", "editor"], []),
        ("auditor@acme.test", "Auditor", ["auditor"], []),
    ],
    "globex": [("admin@globex.test", "Globex admin", ["admin", "editor"], [])],
}


@pytest.fixture
def users(container):
    from packages.evaluation.seed import seed_users

    return seed_users(container, USERS)


def simple_pdf(pages: list[list[tuple[str, str]]], title: str = "Doc") -> bytes:
    """pages = [[("h1"|"h2"|"p", text), ...], ...] -> native PDF bytes."""
    from packages.evaluation.corpus import PdfWriter

    w = PdfWriter(title, f"Test | {title}")
    for blocks in pages:
        w.new_page()
        for kind, text in blocks:
            getattr(w, kind)(text)
    return w.finish()


def upload(c, user, data: bytes, filename: str, **kw):
    from packages.ingestion.service import upload_document

    return upload_document(c, user, io.BytesIO(data), filename=filename, content_type=None, **kw)


@pytest.fixture(scope="session")
def demo_env(tmp_path_factory):
    """Full demo corpus ingested once through the real pipeline (real OCR). ~30-60s."""
    from packages.evaluation.runner import prepare_env

    root = tmp_path_factory.mktemp("demo")
    return prepare_env(root, embedder="hash", ocr="rapidocr")


def ctx(env, email: str):
    from packages.security.auth import load_user_context

    u = env.seed_map["users"][email]
    with env.c.db.session_scope() as s:
        return load_user_context(s, uuid.UUID(u["user_id"]), uuid.UUID(u["tenant_id"]))
