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
