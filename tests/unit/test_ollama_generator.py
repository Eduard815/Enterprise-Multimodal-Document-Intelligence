"""Local Qwen adapter (Ollama) against a mocked HTTP server: request shape, schema-constrained
output, id normalization, vision gating, error taxonomy, zero cost. No model needed."""

from __future__ import annotations

import base64
import json

import httpx
import pytest

from packages.core.config import Settings
from packages.core.errors import PermanentError, ProviderTimeout, TransientError
from packages.evidence.engine import EvidenceItem, EvidencePack
from packages.generation.ollama_generator import OllamaGenerator
from packages.generation.prompts import ANSWER_SCHEMA
from packages.query_intelligence.router import route


def pack():
    return EvidencePack(
        question="Within how many hours must incidents be reported?",
        query_type="semantic_fact",
        evidence=[
            EvidenceItem(
                evidence_id="S1",
                chunk_id="c1",
                document="MSA",
                document_id="d",
                version_id="v",
                version_no=1,
                filename="m.pdf",
                page=2,
                section="8.2",
                text="Notify within 24 hours.",
            ),
            EvidenceItem(
                evidence_id="S2",
                chunk_id="c2",
                document="SOC",
                document_id="d2",
                version_id="v2",
                version_no=1,
                filename="s.pdf",
                page=2,
                section="",
                text="Figure 1: incidents",
                support_type="figure",
            ),
        ],
    )


def server(chat_payload: dict | None = None, status: int = 200, caps=("completion", "vision")):
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": list(caps)})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3.5:4b"}]})
        seen.append(json.loads(request.content))
        if status != 200:
            return httpx.Response(status, text="boom")
        return httpx.Response(
            200,
            json={
                "message": {"role": "assistant", "content": json.dumps(chat_payload)},
                "prompt_eval_count": 900,
                "eval_count": 40,
                "done": True,
            },
        )

    return httpx.Client(base_url="http://ollama", transport=httpx.MockTransport(handler)), seen


def test_request_shape_and_claim_normalization():
    payload = {
        "abstain": False,
        "claims": [
            {"text": "Incidents must be notified within 24 hours [S1].", "evidence_ids": ["[s1]"]},
            {"text": "Also see S2 for the chart.", "evidence_ids": []},
        ],
    }
    client, seen = server(payload)
    gen = OllamaGenerator(Settings(ollama_model="qwen3.5:4b", ollama_num_ctx=4096), client=client)
    ans = gen.generate(pack(), route("Within how many hours must incidents be reported?"))
    body = seen[0]
    assert body["model"] == "qwen3.5:4b" and body["stream"] is False and body["think"] is False
    assert body["format"] == ANSWER_SCHEMA and body["options"] == {"temperature": 0, "num_ctx": 4096}
    assert body["messages"][0]["role"] == "system" and 'id="S1"' in body["messages"][1]["content"]
    assert [c.evidence_ids for c in ans.claims] == [["S1"], ["S2"]]  # '[s1]' -> S1, inline id recovered
    assert ans.claims[0].text == "Incidents must be notified within 24 hours."  # inline marker removed
    assert ans.input_tokens == 900 and ans.output_tokens == 40 and gen.cost(900, 40) == 0.0
    assert gen.ping()


def test_images_sent_only_with_vision_and_abstain_passthrough():
    client, seen = server({"abstain": True, "claims": []})
    gen = OllamaGenerator(Settings(), client=client)
    assert gen.supports_images
    ans = gen.generate(pack(), route("What does the chart show?"), images={"S2": b"\x89PNG..."})
    assert ans.abstained and ans.abstain_reason == "model_abstained"
    assert seen[0]["messages"][1]["images"] == [base64.standard_b64encode(b"\x89PNG...").decode()]
    no_vision, _ = server({"abstain": True, "claims": []}, caps=("completion",))
    assert not OllamaGenerator(Settings(), client=no_vision).supports_images


def test_unparseable_output_becomes_abstention():
    client, _ = server(None)
    gen = OllamaGenerator(Settings(), client=client)
    gen.client = httpx.Client(
        base_url="http://ollama",
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json={"message": {"content": "not json"}})
        ),
    )
    assert gen.generate(pack(), route("q")).abstain_reason == "unparseable_output"


@pytest.mark.parametrize(
    "status,error", [(404, PermanentError), (500, TransientError), (400, PermanentError)]
)
def test_http_errors_map_to_retry_taxonomy(status, error):
    client, _ = server({}, status=status)
    with pytest.raises(error):
        OllamaGenerator(Settings(), client=client).generate(pack(), route("q"))


def test_timeout_and_unreachable_are_transient():
    def timeout(_):
        raise httpx.ReadTimeout("slow")

    def down(_):
        raise httpx.ConnectError("refused")

    for handler, error in ((timeout, ProviderTimeout), (down, TransientError)):
        gen = OllamaGenerator(
            Settings(), client=httpx.Client(base_url="http://x", transport=httpx.MockTransport(handler))
        )
        with pytest.raises(error):
            gen.generate(pack(), route("q"))


def test_visual_claims_are_marked_not_lexically_verified():
    from packages.citations.verifier import verify
    from packages.generation.base import Claim, GeneratedAnswer

    ans = GeneratedAnswer(
        claims=[
            Claim(text="Incidents rose from 14 to 47.", evidence_ids=["S2"]),
            Claim(text="Notify within 48 hours.", evidence_ids=["S1"]),
        ]
    )
    rep = verify(ans, pack(), visual_ids={"S2"})
    assert rep.claims[0].supported and rep.claims[0].verification == "visual"
    assert not rep.claims[1].supported  # text claims stay strictly verified (48 not in evidence)
    assert not verify(ans, pack()).claims[0].supported  # without the image the figure claim is unverifiable


def test_prompt_contract_decides_after_reading_and_names_document_ids():
    from packages.generation.prompts import format_evidence

    assert list(ANSWER_SCHEMA["properties"]) == ["claims", "abstain"]  # decision after content
    p = pack()
    p.evidence[0].locator = {"context_header": "Nimbus SLA [SLA-NIM-2025-07] > 2. Availability"}
    assert 'context="Nimbus SLA [SLA-NIM-2025-07] > 2. Availability"' in format_evidence(p)


def test_verifier_accepts_metadata_the_model_was_given():
    from packages.citations.verifier import verify
    from packages.generation.base import Claim, GeneratedAnswer

    p = pack()
    p.evidence[0].version_no, p.evidence[0].effective_from = 2, "2025-01-01"
    ans = GeneratedAnswer(
        claims=[
            Claim(text="In version 2 (2025) incidents are notified within 24 hours.", evidence_ids=["S1"])
        ]
    )
    assert verify(ans, p).claims[0].supported
    bad = GeneratedAnswer(
        claims=[Claim(text="In 2027 incidents are notified within 24 hours.", evidence_ids=["S1"])]
    )
    assert not verify(bad, p).claims[0].supported
