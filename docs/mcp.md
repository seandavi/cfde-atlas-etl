# Data MCP server

`cfde_atlas_etl.mcp_server` serves the curated CFDE evaluation data over the Model Context Protocol, read-only. Issue #96.

- **Endpoints:**
  - direct: `https://cfde-atlas-mcp.cancerdatasci.org/mcp`
  - through the CFDE MCP gateway, which records usage: `https://cfde-mcp.cancerdatasci.org/cfde-atlas/mcp`
- **Transport:** streamable HTTP, no auth.
- **Consumers:** the atlas agent (seandavi/cfde-atlas#84), and any MCP client (Claude, Gemini CLI, pi, ...).

## Tools

| Tool | What it does |
|---|---|
| `about_data` | Coverage and freshness: every relation with row counts and refresh times (`analytics.data_inventory`), plus graph node/edge counts. Call first. |
| `list_tables`, `describe_table` | Schema discovery over `analytics`, `graph` and `c2m2`; table and column comments are the contract. |
| `run_query` | One read-only `SELECT`/`WITH`/`TABLE`/`VALUES` statement. Row cap 1–5000 (default 200), 30 s timeout. |
| `find_nodes` | Graph node lookup by label or id. |
| `graph_neighbors` | Edges touching a node, with per-kind totals. |
| `graph_paths` | Shortest undirected paths between two nodes (bidirectional BFS, up to 6 hops, 10 paths). |
| `dataset_mentions` | Papers that mention CFDE dataset identifiers, with sentence and deposit/reuse label. |
| `pubsearch_summary` | Publication impact tiers from the latest pubsearch run. |

Resource `cfde://about` carries the same overview the server sends as its instructions.

## Safety

Read-only three ways, any one of which suffices:
1. **The database role.** `cfde_atlas_mcp_ro` (`deploy/mcp/readonly_role.sql`) has SELECT only, on `analytics`, `graph` and `c2m2`, plus `default_transaction_read_only` and a 30 s statement timeout.
2. **The transaction.** Every query runs in a READ ONLY transaction.
3. **SQL validation.** `run_query` accepts a single read-only statement and wraps it in a row cap.

## Contract

`tests/test_mcp_server.py::test_tool_contract_snapshot` compares tool names and input schemas with `tests/fixtures/mcp_tools.json`. A deliberate change:
1. Regenerate the snapshot (`UPDATE_MCP_SNAPSHOT=1 uv run pytest tests/test_mcp_server.py`).
2. Bump `version` in `server.py`.
3. Say so in the PR, since the atlas agent depends on it.

## Run and deploy

```bash
MCP_DATABASE_URL=postgresql://... uv run python -m cfde_atlas_etl.mcp_server --port 8000   # local
./deploy/mcp/deploy.sh   # on onclappc02: writes deploy/mcp/.env from GSM, docker compose up -d --build
```

Deployment details:
- The container joins the `proxy` network (Traefik) and `pg_main_stack_default` (Postgres).
- The hostname is orange-cloud (proxied). Traefik therefore serves the Cloudflare Origin certificate. A grey-cloud host would not work: Traefik never requests a Let's Encrypt cert for a name its wildcard Origin cert covers.
- The password for the read-only role is in GSM as `cfde-atlas-mcp-ro-db-password-onclappc02` (project `cdsci-infra`).
- Logs are one JSON line per tool call (`tool`, `status`, `duration_ms`).
- Usage logs keep flowing to ClickHouse through Vector, alongside the traces below.

## Telemetry

The server sends OpenTelemetry traces to the shared CFDE collector (Honeycomb) when `OTEL_EXPORTER_OTLP_ENDPOINT` is set (issue #133). Without it, telemetry is off: nothing is installed and nothing can fail. All of it lives in `src/cfde_atlas_etl/mcp_server/telemetry.py`.

Configuration uses only the standard OTel variables:

| Variable | Value here |
|---|---|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | collector base URL (OTLP/HTTP; the exporter appends `/v1/traces`) |
| `OTEL_EXPORTER_OTLP_HEADERS` | ingest key, e.g. `x-honeycomb-team=<key>` (percent-encode the value) |
| `OTEL_SERVICE_NAME` | `cfde-atlas-mcp` (the default) |
| `OTEL_RESOURCE_ATTRIBUTES` | e.g. `deployment.environment=prod,service.namespace=cfde` |

Each MCP message produces one span. The `mcp` SDK names it (`tools/call run_query`) and sets `mcp.method.name`, `gen_ai.tool.name`, `jsonrpc.request.id` and `error.type` (`tool_error` when a tool fails). If the client sends a `traceparent` in `_meta`, the span joins the client's trace. `telemetry.TelemetryMiddleware` adds the following attributes:

| Attribute | Meaning |
|---|---|
| `cfde.server` | `cfde-atlas` |
| `cfde.client.name`, `cfde.client.version` | the client's `clientInfo`, from `_meta` (2026-07-28) or the initialize handshake |
| `gen_ai.tool.call.arguments` | tool arguments as JSON. This is opt-in under the semconv; it is on here because all data behind the server is public |
| `cfde.result.row_count`, `cfde.result.truncated` | from the tool's structured result (`row_count`/`truncated`, or the length of a list result) |

SQL runs as child spans (psycopg instrumentation) that carry `db.query.text`. The pool's `DISCARD ALL` is not traced.

Deploy: `./deploy/mcp/deploy.sh` sends to Honeycomb (US, `https://api.honeycomb.io`) by default; override with `OTEL_EXPORTER_OTLP_ENDPOINT=...`, or set it empty to turn telemetry off. It reads the ingest key from GSM. The secret is `$OTEL_KEY_SECRET` (default `cfde-mcp-otel-ingest-key`, project `cdsci-infra`) and is sent as header `$OTEL_KEY_HEADER` (default `x-honeycomb-team`). The script writes the key into `deploy/mcp/.env`. With an empty endpoint, the `.env` has no OTel lines. (`cfde-mcp-otel-ingest-key-id` in GSM is the key id; it is not needed for export.)

Local check with a collector that prints spans:

```bash
cat > /data/davsean/tmp/collector.yaml <<'YAML'
receivers: {otlp: {protocols: {http: {endpoint: 0.0.0.0:4318}}}}
exporters: {debug: {verbosity: detailed}}
service: {pipelines: {traces: {receivers: [otlp], exporters: [debug]}}}
YAML
docker run -d --name otelcol -p 127.0.0.1:4318:4318 \
  -v /data/davsean/tmp/collector.yaml:/etc/otelcol/config.yaml:ro otel/opentelemetry-collector
OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 MCP_DATABASE_URL=postgresql://... \
  uv run python -m cfde_atlas_etl.mcp_server --port 8000
docker logs -f otelcol   # call a tool, then watch the spans arrive
```

### Adding this to your MCP server

This is for any Python MCP server on the `mcp` SDK 2.3 or later.

1. Add the dependencies: `opentelemetry-sdk` and `opentelemetry-exporter-otlp-proto-http`. Add `opentelemetry-instrumentation-psycopg` too if you want SQL spans; other DB drivers have their own instrumentors.
2. Copy `telemetry.py` into your package. It has no imports from this repo.
3. Register the middleware: `MCPServer("...", middleware=[TelemetryMiddleware("<your-server>")])`.
4. In `main()`, call `telemetry.setup("<your-server>-mcp")` before `mcp.run()` and before you open a database pool.
5. Set the four `OTEL_*` variables above in the deployment, with the shared collector endpoint and your ingest key.

The row-count attributes follow this server's result shape (`row_count` / `truncated`, or a list). If your tools return something else, adapt `_result_attrs`.
