"""Local LLM generator: Qwen 3.5 4B served by Ollama (LLM_PROVIDER=ollama).

* Runs on the local GPU/CPU - no paid API, no document text leaves the machine.
* Structured output: Ollama constrains decoding to the answer JSON schema (claims bound to
  evidence ids, or abstain); the citation verifier then checks every claim like for any provider.
* Multimodal: if the model reports the `vision` capability, the retrieved figure crops are sent
  with the question; otherwise only caption and surrounding text are used.
* Thinking mode is off by default (`OLLAMA_THINK=false`): answers are short extractions from given
  evidence, and a 4B model on a laptop GPU should spend its budget on the answer.
"""

from __future__ import annotations

import base64
import json
import logging

import httpx

from packages.core.config import Settings
from packages.core.errors import PermanentError, ProviderTimeout, TransientError
from packages.evidence.engine import EvidencePack
from packages.generation.base import SYSTEM_PROMPT, GeneratedAnswer
from packages.generation.prompts import ANSWER_SCHEMA, parse_claims, user_prompt
from packages.observability.metrics import LLM_TOKENS
from packages.query_intelligence.plan import QueryPlan

log = logging.getLogger("edi.llm")


class OllamaGenerator:
    name = "ollama"

    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        self.settings = settings
        self.model = settings.ollama_model
        self.client = client or httpx.Client(
            base_url=settings.ollama_url, timeout=settings.llm_timeout_seconds
        )
        self._caps: set[str] | None = None

    # ------------------------------------------------------------------ capabilities
    def capabilities(self) -> set[str]:
        if self._caps is None:
            try:
                r = self.client.post("/api/show", json={"model": self.model})
                r.raise_for_status()
                self._caps = set(r.json().get("capabilities") or [])
            except httpx.HTTPError as exc:
                log.warning("cannot read capabilities of %s: %s", self.model, exc)
                return set()
        return self._caps

    @property
    def supports_images(self) -> bool:
        return "vision" in self.capabilities()

    def ping(self) -> bool:
        r = self.client.get("/api/tags")
        r.raise_for_status()
        names = {m.get("name") for m in r.json().get("models", [])}
        if self.model not in names:
            raise PermanentError(
                f"model {self.model} not found on the Ollama server at {self.settings.ollama_url}"
            )
        return True

    # ------------------------------------------------------------------ core call
    def _chat(
        self, system: str, user: str, schema: dict, images: list[bytes] | None = None
    ) -> tuple[dict | None, int, int]:
        msg: dict = {"role": "user", "content": user}
        if images:
            msg["images"] = [base64.standard_b64encode(png).decode() for png in images]
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, msg],
            "stream": False,
            "format": schema,
            "think": self.settings.ollama_think,
            "keep_alive": "30m",
            "options": {"temperature": 0, "num_ctx": self.settings.ollama_num_ctx},
        }
        try:
            r = self.client.post("/api/chat", json=body)
        except httpx.TimeoutException as exc:
            raise ProviderTimeout(f"local LLM timeout ({self.model})") from exc
        except httpx.TransportError as exc:
            raise TransientError(f"local LLM unreachable at {self.settings.ollama_url}: {exc}") from exc
        if r.status_code == 404:
            raise PermanentError(
                f"model {self.model} not found on the Ollama server at {self.settings.ollama_url} - run "
                f"`ollama pull {self.model}`, or check that this URL reaches the right Ollama "
                "(another server, e.g. a Docker container, may also use port 11434)"
            )
        if r.status_code >= 500:
            raise TransientError(f"local LLM error {r.status_code}: {r.text[:200]}")
        if r.status_code >= 400:
            raise PermanentError(f"local LLM rejected the request ({r.status_code}): {r.text[:200]}")
        data = r.json()
        in_tok, out_tok = int(data.get("prompt_eval_count") or 0), int(data.get("eval_count") or 0)
        LLM_TOKENS.labels(direction="input", model=self.model).inc(in_tok)
        LLM_TOKENS.labels(direction="output", model=self.model).inc(out_tok)
        content = (data.get("message") or {}).get("content") or ""
        try:
            return json.loads(content), in_tok, out_tok
        except json.JSONDecodeError:
            log.warning("unparseable JSON from %s: %s", self.model, content[:200])
            return None, in_tok, out_tok

    def structured(
        self, system: str, user: str, schema: dict, images: list[bytes] | None = None
    ) -> dict | None:
        """Schema-constrained JSON call (LLM query router; chart reading at ingestion, with images)."""
        data, _, _ = self._chat(system, user, schema, images=images)
        return data

    # ------------------------------------------------------------------ answers
    def generate(
        self,
        pack: EvidencePack,
        plan: QueryPlan,
        *,
        strict: bool = False,
        images: dict[str, bytes] | None = None,
    ) -> GeneratedAnswer:
        prompt = user_prompt(pack, plan, strict)
        if images:
            prompt = (
                "Images are attached for evidence "
                + ", ".join(images)
                + " (a figure crop, or the scanned page an OCR passage was read from).\n"
                + prompt
            )
        data, in_tok, out_tok = self._chat(
            SYSTEM_PROMPT, prompt, ANSWER_SCHEMA, list((images or {}).values())
        )
        if data is None:
            return GeneratedAnswer(
                abstained=True,
                abstain_reason="unparseable_output",
                model=self.model,
                input_tokens=in_tok,
                output_tokens=out_tok,
            )
        claims, abstained = parse_claims(data, {e.evidence_id for e in pack.evidence})
        return GeneratedAnswer(
            claims=claims,
            abstained=abstained,
            abstain_reason="model_abstained" if abstained else None,
            model=self.model,
            input_tokens=in_tok,
            output_tokens=out_tok,
        )

    def cost(self, in_tok: int, out_tok: int) -> float:
        return 0.0  # local inference: no per-token price (hardware/energy are not attributed per query)
