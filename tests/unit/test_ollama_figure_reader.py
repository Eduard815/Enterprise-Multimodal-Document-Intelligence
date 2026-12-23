"""The real chart reader against a mocked Ollama server: request shape, model choice, vision gating,
rejected readings, errors. No model needed."""

import base64
import json

import httpx
import pytest

from packages.core.config import Settings
from packages.core.errors import TransientError
from packages.figures.reader import MAX_CHARS, SCHEMA, OllamaFigureReader

PNG = b"\x89PNGfake"
CHART = {
    "is_chart": True,
    "chart_type": "Pie chart",
    "title": "Shares",
    "transcription": "Others: 320\nCigarettes: 86",
}


def reader(payload=None, *, status=200, caps=("completion", "vision"), raw=None, **settings):
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": list(caps)})
        seen.append(body)
        if status != 200:
            return httpx.Response(status, text="boom")
        return httpx.Response(
            200, json={"message": {"content": raw if raw is not None else json.dumps(payload)}}
        )

    client = httpx.Client(base_url="http://ollama", transport=httpx.MockTransport(handler))
    return OllamaFigureReader(Settings(_env_file=None, **settings), client=client), seen


def test_sends_the_image_with_the_schema_and_returns_the_reading():
    r, seen = reader(CHART)
    reading = r.read(PNG)
    assert reading.description() == "Pie chart: Shares\nOthers: 320\nCigarettes: 86"
    body = seen[0]
    assert body["model"] == "qwen3.5:4b" and body["format"] == SCHEMA and body["options"]["temperature"] == 0
    assert body["messages"][-1]["images"] == [base64.standard_b64encode(PNG).decode()]


def test_a_dedicated_reader_model_overrides_the_answer_model():
    r, seen = reader(CHART, ollama_model="qwen3.5:4b", figure_reader_model="qwen3.5:27b")
    r.read(PNG)
    assert r.model == "qwen3.5:27b" and seen[0]["model"] == "qwen3.5:27b"
    assert reader(CHART, figure_reader_model="")[0].model == "qwen3.5:4b"  # empty in docker-compose.yml


def test_a_model_without_vision_is_not_available():
    assert reader(CHART)[0].available
    assert not reader(CHART, caps=("completion",))[0].available


def test_not_a_chart_is_reported_as_such():
    reading = reader({"is_chart": False, "chart_type": "", "title": "", "transcription": ""})[0].read(PNG)
    assert reading is not None and not reading.is_chart


@pytest.mark.parametrize(
    "kw",
    [
        {"payload": {**CHART, "transcription": "  "}},  # says chart, transcribes nothing
        {"payload": {**CHART, "transcription": "x" * (MAX_CHARS + 1)}},  # runaway output
        {"payload": {"chart_type": "Pie chart"}},  # required field missing
        {"raw": "not json"},
    ],
)
def test_unusable_readings_are_rejected(kw):
    assert reader(**kw)[0].read(PNG) is None


def test_server_errors_are_raised_for_the_caller_to_handle():
    with pytest.raises(TransientError):
        reader(CHART, status=500)[0].read(PNG)
