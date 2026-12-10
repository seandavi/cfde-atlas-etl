"""OpenTelemetry for the MCP server (#133): spans and attributes, against an in-memory exporter."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from mcp import Client
from mcp.types import Implementation
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from cfde_atlas_etl.mcp_server import server, telemetry

TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"


class FakeDb:
    def run_query(self, sql: str, limit: int) -> dict[str, Any]:
        return {"rows": [{"x": 1}, {"x": 2}], "row_count": 2, "truncated": True}

    def close(self) -> None:
        pass


def test_no_endpoint_means_no_telemetry(monkeypatch: Any) -> None:
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
    assert telemetry.setup("x") is None


def test_tool_call_span(monkeypatch: Any) -> None:
    exporter = InMemorySpanExporter()
    provider = telemetry.setup("cfde-atlas-mcp", exporter=exporter)
    assert provider is not None
    monkeypatch.setattr(server, "_db", FakeDb())

    async def call() -> None:
        async with Client(
            server.mcp, client_info=Implementation(name="test-agent", version="1.2")
        ) as c:
            await c.call_tool(
                "run_query",
                {"sql": "SELECT 1", "limit": 2},
                meta={"traceparent": f"00-{TRACE_ID}-00f067aa0ba902b7-01"},
            )

    asyncio.run(call())
    provider.force_flush()
    spans = [s for s in exporter.get_finished_spans() if s.name == "tools/call run_query"]
    assert len(spans) == 1
    span = spans[0]
    a: dict[str, Any] = dict(span.attributes or {})
    assert a["gen_ai.tool.name"] == "run_query"
    assert json.loads(a["gen_ai.tool.call.arguments"]) == {"sql": "SELECT 1", "limit": 2}
    assert a["cfde.server"] == "cfde-atlas"
    assert a["cfde.client.name"] == "test-agent" and a["cfde.client.version"] == "1.2"
    assert a["cfde.result.row_count"] == 2 and a["cfde.result.truncated"] is True
    ctx = span.get_span_context()
    assert ctx is not None and format(ctx.trace_id, "032x") == TRACE_ID  # joined the caller's trace
    assert span.resource.attributes["service.name"] == "cfde-atlas-mcp"
