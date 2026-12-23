"""Per-query tracing.

query_request -> authz_filter_build -> query_planning -> dense_search -> sparse_search
-> fusion -> reranking -> evidence_pack -> generation -> citation_verification -> response

Each stage is an OpenTelemetry span (exported via OTLP when configured) *and* is
recorded in a lightweight in-request Trace so the API can return the latency breakdown
with the trace_id for the demo UI.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from opentelemetry import trace

_tracer = trace.get_tracer("edi")
_current: ContextVar[Trace | None] = ContextVar("edi_trace", default=None)
_configured = False


@dataclass
class SpanRecord:
    name: str
    start_ms: float
    duration_ms: float
    attrs: dict = field(default_factory=dict)


@dataclass
class Trace:
    trace_id: str
    started: float = field(default_factory=time.perf_counter)
    spans: list[SpanRecord] = field(default_factory=list)
    attrs: dict = field(default_factory=dict)

    def breakdown(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for s in self.spans:
            out[s.name] = round(out.get(s.name, 0.0) + s.duration_ms, 2)
        return out

    @property
    def total_ms(self) -> float:
        return round((time.perf_counter() - self.started) * 1000, 2)


def setup_tracing(service_name: str, otlp_endpoint: str = "") -> None:
    """Install an SDK tracer provider once (real trace ids even without an exporter)."""
    global _configured, _tracer
    if _configured:
        return
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider

    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    if otlp_endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{otlp_endpoint.rstrip('/')}/v1/traces"))
        )
    trace.set_tracer_provider(provider)
    _tracer = trace.get_tracer("edi")
    _configured = True


@contextmanager
def start_trace(name: str, **attrs) -> Iterator[Trace]:
    with _tracer.start_as_current_span(name, attributes=_clean(attrs)) as otel_span:
        ctx = otel_span.get_span_context()
        tid = format(ctx.trace_id, "032x") if ctx.is_valid else uuid.uuid4().hex
        t = Trace(trace_id=tid, attrs=dict(attrs))
        token = _current.set(t)
        try:
            yield t
        finally:
            _current.reset(token)


@contextmanager
def span(name: str, **attrs) -> Iterator[dict]:
    t = _current.get()
    extra: dict = {}
    start = time.perf_counter()
    with _tracer.start_as_current_span(name, attributes=_clean(attrs)) as otel_span:
        try:
            yield extra
        finally:
            dur = (time.perf_counter() - start) * 1000
            for k, v in _clean(extra).items():
                otel_span.set_attribute(k, v)
            if t is not None:
                t.spans.append(
                    SpanRecord(name, round((start - t.started) * 1000, 2), round(dur, 2), {**attrs, **extra})
                )
            from packages.observability.metrics import STAGE_LATENCY

            STAGE_LATENCY.labels(stage=name).observe(dur / 1000)


def current_trace() -> Trace | None:
    return _current.get()


def _clean(attrs: dict) -> dict:
    out = {}
    for k, v in attrs.items():
        if isinstance(v, (str, bool, int, float)):
            out[k] = v
        elif v is not None:
            out[k] = str(v)[:200]
    return out
