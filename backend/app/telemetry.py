"""OpenTelemetry spans and Prometheus metrics. Labels are bounded enums; no tenant or content labels."""

import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from prometheus_client import Counter, Histogram

SERVICE = "p21-mcp-client"
tracer = trace.get_tracer(SERVICE, "1.0.0")
runs_total = Counter("p21_runs", "Terminal agent run states", ["status"])
run_seconds = Histogram(
    "p21_run_seconds",
    "Wall-clock duration of agent runs",
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 60),
)
tool_calls_total = Counter("p21_tool_calls", "Tool invocations by server and outcome", ["server", "outcome"])
policy_decisions_total = Counter("p21_policy_decisions", "Policy decisions", ["decision", "code"])


_provider: TracerProvider | None = None


def configure_tracing() -> TracerProvider:
    """Install the process-wide tracer provider once. OpenTelemetry forbids replacing it."""
    global _provider
    if _provider is not None:
        return _provider
    provider = TracerProvider(resource=Resource.create({"service.name": SERVICE}))
    trace.set_tracer_provider(provider)
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")))
    _provider = provider
    return provider
