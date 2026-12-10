"""OpenTelemetry for a Python MCP server: a drop-in other CFDE MCP servers can copy (#133).

The `mcp` SDK (>= 2.3) already opens one span per MCP message (`mcp.method.name`,
`gen_ai.tool.name`, `jsonrpc.request.id`, `error.type`, ...) and continues a `traceparent`
sent in `_meta`. They stay no-ops until a tracer provider is installed, which `setup()` does
when an OTLP endpoint is configured. `TelemetryMiddleware` adds what the semconv lacks:
which server and which client app, the tool arguments and the result size.

Configuration is the standard OTel env vars only, e.g. for the shared CFDE collector:
    OTEL_EXPORTER_OTLP_ENDPOINT=https://<collector>   OTEL_EXPORTER_OTLP_HEADERS=x-honeycomb-team=<key>
    OTEL_SERVICE_NAME=<your-server>-mcp               OTEL_RESOURCE_ATTRIBUTES=deployment.environment=prod
No endpoint -> nothing is installed. Telemetry never fails startup or a request.

Use (deps: opentelemetry-sdk, opentelemetry-exporter-otlp-proto-http, and
opentelemetry-instrumentation-psycopg if you want SQL spans):
    mcp = MCPServer("...", middleware=[TelemetryMiddleware("cfde-atlas")])
    telemetry.setup("cfde-atlas-mcp")   # in main(), before mcp.run(); before opening DB pools
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from opentelemetry import trace

log = logging.getLogger(__name__)
CLIENT_INFO_META_KEY = "io.modelcontextprotocol/clientInfo"


def setup(service_name: str, exporter: Any = None) -> Any:
    """Install a tracer provider exporting OTLP/HTTP; returns it, or None when telemetry is off.

    `exporter` overrides the OTLP exporter (tests pass an in-memory one)."""
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or os.environ.get(
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"
    )
    if exporter is None and (not endpoint or os.environ.get("OTEL_SDK_DISABLED") == "true"):
        return None
    os.environ.setdefault("OTEL_SERVICE_NAME", service_name)
    # SQL spans carry the stable `db.query.text` (not the legacy `db.statement`).
    os.environ.setdefault("OTEL_SEMCONV_STABILITY_OPT_IN", "database")
    try:
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        if exporter is None:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            exporter = OTLPSpanExporter()
        # Resource.create() reads OTEL_SERVICE_NAME and OTEL_RESOURCE_ATTRIBUTES.
        provider = TracerProvider(resource=Resource.create())
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        try:
            from opentelemetry.instrumentation.psycopg import PsycopgInstrumentor

            PsycopgInstrumentor().instrument(skip_dep_check=True)
        except ImportError:
            pass
        log.info("OpenTelemetry on: exporting to %s", endpoint or type(exporter).__name__)
        return provider
    except Exception:
        log.exception("OpenTelemetry setup failed; continuing without telemetry")
        return None


def _client_info(ctx: Any) -> dict[str, Any]:
    """clientInfo from the request `_meta` (2026-07-28) or the initialize handshake (2025-11-25)."""
    info = (ctx.meta or {}).get(CLIENT_INFO_META_KEY)
    if isinstance(info, dict):
        return info
    params = getattr(ctx.session, "client_params", None)
    return params.client_info.model_dump() if params and params.client_info else {}


class TelemetryMiddleware:
    """Server middleware; runs inside the SDK's per-message span and annotates it."""

    def __init__(self, server: str) -> None:
        self.server = server

    async def __call__(self, ctx: Any, call_next: Any) -> Any:
        span = trace.get_current_span()
        if not span.is_recording():
            return await call_next(ctx)
        try:
            info = _client_info(ctx)
            attrs: dict[str, Any] = {
                "cfde.server": self.server,
                "cfde.client.name": info.get("name"),
                "cfde.client.version": info.get("version"),
            }
            if ctx.method == "tools/call" and ctx.params:
                # Opt-in per semconv; all data behind CFDE servers is public.
                attrs["gen_ai.tool.call.arguments"] = json.dumps(
                    ctx.params.get("arguments") or {}, default=str
                )
            span.set_attributes({k: v for k, v in attrs.items() if v is not None})
        except Exception:
            log.debug("telemetry: could not annotate request span", exc_info=True)
        result = await call_next(ctx)
        if ctx.method == "tools/call":
            try:
                span.set_attributes(_result_attrs(result))
            except Exception:
                log.debug("telemetry: could not annotate tool result", exc_info=True)
        return result


def _result_attrs(result: Any) -> dict[str, Any]:
    """Row count / truncated flag from the structured result ({rows, row_count, truncated},
    a top-level list wrapped as {"result": [...]}, or a dict of lists)."""
    sc = getattr(result, "structured_content", None)
    if sc is None and isinstance(result, dict):
        sc = result.get("structuredContent")
    if not isinstance(sc, dict):
        return {}
    out: dict[str, Any] = {}
    if isinstance(sc.get("row_count"), int):
        out["cfde.result.row_count"] = sc["row_count"]
    elif isinstance(sc.get("result"), list):
        out["cfde.result.row_count"] = len(sc["result"])
    if isinstance(sc.get("truncated"), bool):
        out["cfde.result.truncated"] = sc["truncated"]
    return out
