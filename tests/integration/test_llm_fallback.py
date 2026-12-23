"""If the local LLM (Ollama/Qwen) is down, queries still get a cited answer from the offline
generator, and the response says that a fallback happened."""

from __future__ import annotations

import pytest

from packages.answering.schemas import QueryRequest
from packages.core.errors import PermanentError, TransientError
from packages.evaluation.seed import seed_users
from tests.conftest import USERS, make_container, simple_pdf, upload

pytestmark = pytest.mark.integration


class DownLLM:
    name = "ollama"
    supports_images = True

    def __init__(self, error: Exception):
        self.error = error

    def generate(self, *a, **kw):
        raise self.error

    def ping(self):
        raise TransientError("down")


@pytest.mark.parametrize(
    "error,reason",
    [
        (TransientError("local LLM unreachable at http://127.0.0.1:11434"), "unreachable"),
        (
            PermanentError("model qwen3.5:4b not found on the Ollama server at http://127.0.0.1:11434"),
            "not found",
        ),
    ],
)
def test_query_falls_back_to_extractive_when_llm_is_down(tmp_path, error, reason):
    c = make_container(tmp_path, generator=DownLLM(error))
    admin = seed_users(c, USERS)["admin@acme.test"]
    upload(
        c,
        admin,
        simple_pdf(
            [
                [
                    ("h2", "4.1 Reporting"),
                    ("p", "Security incidents must be reported within 4 hours of discovery."),
                ]
            ]
        ),
        "p.pdf",
    )
    r = c.query_service.query(
        admin,
        QueryRequest(question="Within how many hours must security incidents be reported?", persist=False),
    )
    assert not r.abstained and "4 hours" in r.answer
    assert r.model.startswith("extractive (fallback: ollama unavailable)")
    assert reason in r.citation_report["generator_fallback"]
