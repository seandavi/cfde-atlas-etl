"""MCP server over the cfde_atlas database (#96).

Read-only access to the curated CFDE evaluation data: the `analytics` views, the
`graph` property graph (docs/graph.md) and the `c2m2` DCC metadata.

    uv run python -m cfde_atlas_etl.mcp_server --port 8000      # needs MCP_DATABASE_URL
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from functools import wraps
from typing import Annotated, Any, Literal

import psycopg
from loguru import logger
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from psycopg import sql as pgsql
from pydantic import Field

from cfde_atlas_etl.mcp_server import telemetry
from cfde_atlas_etl.mcp_server.db import SCHEMAS, Database, clamp_limit

INSTRUCTIONS = """\
Curated, read-only data about the NIH Common Fund Data Ecosystem (CFDE), maintained
by the CFDE evaluation team and refreshed weekly. Prefer it over web searches when it
covers the question; say when you go beyond it.

What it covers:
- CFDE grants (NIH RePORTER), their publications, citation metrics (iCite), the papers
  that cite them and the NIH grants (with institute, PI, organization, dollars) behind
  those citing papers.
- Publication impact tiers (pubsearch: Awardee / User / Broader influence, PPST method).
- Dataset identifier mentions in the literature (Metabolomics Workbench, SPARC, HuBMAP,
  SenNet, LINCS, exRNA, 4DN), labeled deposit / reuse / mixed / reference / unclear by a
  keyword heuristic (triage signal, not a verdict).
- C2M2 metadata submitted by the DCCs (files, biosamples, subjects, collections,
  anatomy/assay/disease vocabularies).
- GitHub activity, Google Analytics for CFDE sites, MCP server usage.
- A property graph joining all of it: graph.nodes(node_id, kind, label, props) and
  graph.edges(src, dst, kind, props), views over typed tables graph.n_<kind> /
  graph.e_<kind>. Edges keep one row per source and method; props carries provenance
  (primary_knowledge_source, knowledge_level, method, evidence).

Start with about_data for coverage and freshness, list_tables / describe_table for the
schema (column comments are the contract), then run_query. Use find_nodes,
graph_neighbors and graph_paths for the graph instead of hand-written recursive SQL.
"""

DEFAULT_SERVER_LIMIT = 200
READ_ONLY = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)

_db: Database | None = None


def db() -> Database:
    if _db is None:
        raise RuntimeError("database not initialized")
    return _db


@asynccontextmanager
async def _lifespan(_server: MCPServer) -> AsyncIterator[None]:
    global _db
    if _db is None:
        # Never fall back to DATABASE_URL: that is the ETL owner role, not the read-only one.
        url = os.environ["MCP_DATABASE_URL"]
        _db = Database(url)
    try:
        yield None
    finally:
        if _db is not None:
            _db.close()
            _db = None


mcp = MCPServer(
    "CFDE Atlas data",
    instructions=INSTRUCTIONS,
    version="0.2.4",
    website_url="https://github.com/seandavi/cfde-atlas-etl",
    lifespan=_lifespan,
    middleware=[telemetry.TelemetryMiddleware("cfde-atlas")],
)


def logged[T](fn: Callable[..., T]) -> Callable[..., T]:
    """Log one structured line per tool call (Vector ships container logs to ClickHouse)."""

    @wraps(fn)
    def inner(*args: Any, **kwargs: Any) -> T:
        t0 = time.perf_counter()
        try:
            try:
                result = fn(*args, **kwargs)
            except (ValueError, psycopg.Error) as exc:
                # Caller-fixable (bad SQL, unknown id, timeout): show the model the message.
                raise ToolError(str(exc).strip()) from exc
        except Exception as exc:
            logger.bind(
                tool=fn.__name__,
                status="error",
                error=str(exc)[:300],
                duration_ms=round((time.perf_counter() - t0) * 1000, 1),
            ).warning("tool_call")
            raise
        logger.bind(
            tool=fn.__name__, status="ok", duration_ms=round((time.perf_counter() - t0) * 1000, 1)
        ).info("tool_call")
        return result

    return inner


# ------------------------------------------------------------------ discovery


@mcp.tool(annotations=READ_ONLY)
@logged
def about_data() -> dict[str, Any]:
    """Coverage and freshness of the curated data: every table and view with its row count,
    last refresh time and description, grouped by topic. Call this first."""
    rows = db().fetch(
        "SELECT section, qname, kind, row_count, data_refreshed_at, description "
        "FROM analytics.data_inventory ORDER BY section NULLS LAST, qname"
    )
    graph = db().fetch(
        "SELECT 'node' AS what, kind, count(*) AS n FROM graph.nodes GROUP BY kind "
        "UNION ALL SELECT 'edge', kind, count(*) FROM graph.edges GROUP BY kind ORDER BY 1, 3 DESC"
    )
    return {"overview": INSTRUCTIONS, "relations": rows, "graph_counts": graph}


@mcp.tool(annotations=READ_ONLY)
@logged
def list_tables(
    schema: Annotated[
        Literal["analytics", "graph", "c2m2"] | None,
        Field(description="Limit to one schema; omit for all three."),
    ] = None,
) -> list[dict[str, Any]]:
    """Tables and views you can query, with their kind and description (from the database
    comments). analytics = curated views, graph = property graph, c2m2 = DCC metadata."""
    schemas = [schema] if schema else list(SCHEMAS)
    return db().fetch(
        """
        SELECT n.nspname AS schema, c.relname AS name,
               CASE c.relkind WHEN 'r' THEN 'table' WHEN 'v' THEN 'view'
                              WHEN 'm' THEN 'matview' END AS kind,
               obj_description(c.oid) AS description
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = ANY(%s) AND c.relkind IN ('r', 'v', 'm')
          AND NOT (n.nspname = 'graph' AND c.relname LIKE 'v\\_%%')
        ORDER BY 1, 2
        """,
        (schemas,),
    )


@mcp.tool(annotations=READ_ONLY)
@logged
def describe_table(
    name: Annotated[
        str, Field(description="Qualified name, e.g. analytics.citing_grants or graph.edges.")
    ],
) -> dict[str, Any]:
    """Columns of one table or view: name, type, nullability and the column comment, which
    documents meaning, units and join keys."""
    schema, _, rel = name.partition(".")
    if not rel or schema not in SCHEMAS:
        raise ValueError(
            f"Use a qualified name in one of {', '.join(SCHEMAS)}, e.g. analytics.publications."
        )
    cols = db().fetch(
        """
        SELECT a.attname AS column, format_type(a.atttypid, a.atttypmod) AS type,
               NOT a.attnotnull AS nullable, col_description(c.oid, a.attnum) AS description
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
        WHERE n.nspname = %s AND c.relname = %s ORDER BY a.attnum
        """,
        (schema, rel),
    )
    if not cols:
        raise ValueError(f"No table or view named {name}. Use list_tables.")
    desc = db().fetch(
        "SELECT obj_description(c.oid) AS d FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = %s AND c.relname = %s",
        (schema, rel),
    )
    return {"name": name, "description": desc[0]["d"] if desc else None, "columns": cols}


# ------------------------------------------------------------------ SQL


@mcp.tool(annotations=READ_ONLY)
@logged
def run_query(
    sql: Annotated[
        str,
        Field(
            description="One read-only statement: SELECT, WITH, TABLE or VALUES. Postgres dialect."
        ),
    ],
    limit: Annotated[
        int, Field(description="Maximum rows returned (1-5000).", ge=1, le=5000)
    ] = DEFAULT_SERVER_LIMIT,
) -> dict[str, Any]:
    """Run a read-only SQL query against the curated schemas (analytics, graph, c2m2).
    Returns rows, row_count and truncated (true when more rows matched than `limit`).
    Queries time out after 30 seconds; aggregate in SQL rather than pulling raw rows."""
    return db().run_query(sql, limit)


# ------------------------------------------------------------------ graph

NodeKind = Literal["paper", "grant", "dataset", "resource", "person", "org", "software"]
EdgeKind = Literal[
    "cites",
    "funded_by",
    "authored",
    "affiliated",
    "pi_of",
    "held_by",
    "mentions",
    "hosted_by",
    "dataset_funded_by",
    "same_as",
    "part_of",
    "attributed_to",
    "created",
    "derived_from",
    "requested_access",
    "resource_funded_by",
    "mentions_resource",
    "software_funded_by",
    "software_attributed_to",
]


@mcp.tool(annotations=READ_ONLY)
@logged
def find_nodes(
    query: Annotated[
        str,
        Field(
            description="Text to match in node labels or ids (case-insensitive), e.g. 'HuBMAP', 'R03OD032630', 'stanford'."
        ),
    ],
    kind: Annotated[NodeKind | None, Field(description="Restrict to one node kind.")] = None,
    limit: Annotated[int, Field(ge=1, le=200)] = 20,
) -> list[dict[str, Any]]:
    """Look up graph nodes by label or id, to get node_ids for graph_neighbors / graph_paths.
    Node ids are namespaced: pmid:<pmid>, grant:<core project>, dataset:<identifier>,
    resource:<slug>, person:orcid:<ORCID> or person:name:<last name> <initial> (linked by
    same_as edges), org:ror:<id> or org:<name>."""
    pattern = f"%{query}%"
    return db().fetch(
        "SELECT node_id, kind, label, props FROM graph.nodes "
        "WHERE (label ILIKE %s OR node_id ILIKE %s) AND (%s::text IS NULL OR kind = %s) "
        "ORDER BY (lower(label) = lower(%s)) DESC, length(label) LIMIT %s",
        (pattern, pattern, kind, kind, query, limit),
    )


@mcp.tool(annotations=READ_ONLY)
@logged
def graph_neighbors(
    node_id: Annotated[
        str, Field(description="A node id from find_nodes, e.g. 'grant:R03OD032630'.")
    ],
    edge_kinds: Annotated[
        list[EdgeKind] | None, Field(description="Only these edge kinds; omit for all.")
    ] = None,
    direction: Annotated[
        Literal["out", "in", "both"],
        Field(description="Edges leaving the node, arriving, or both."),
    ] = "both",
    limit: Annotated[int, Field(ge=1, le=1000)] = 100,
) -> dict[str, Any]:
    """Edges touching one node, with the node at the other end. Also returns the total count
    per edge kind so you know what was cut off by `limit`. A link several sources assert
    appears once per source and method (see props.primary_knowledge_source)."""
    node = db().fetch(
        "SELECT node_id, kind, label, props FROM graph.nodes WHERE node_id = %s", (node_id,)
    )
    if not node:
        raise ValueError(f"No node {node_id}. Use find_nodes.")
    params = {
        "n": node_id,
        "k": list(edge_kinds) if edge_kinds else None,
        "out": direction in ("out", "both"),
        "in": direction in ("in", "both"),
        "lim": limit,
    }
    touching = (
        "((%(out)s AND e.src = %(n)s) OR (%(in)s AND e.dst = %(n)s)) "
        "AND (%(k)s::text[] IS NULL OR e.kind = ANY(%(k)s))"
    )
    edges = db().fetch(
        "SELECT e.kind, CASE WHEN e.src = %(n)s THEN 'out' ELSE 'in' END AS direction, e.props, "
        "o.node_id AS other_id, o.kind AS other_kind, o.label AS other_label "
        "FROM graph.edges e JOIN graph.nodes o "
        "  ON o.node_id = CASE WHEN e.src = %(n)s THEN e.dst ELSE e.src END "
        f"WHERE {touching} ORDER BY e.kind, o.label LIMIT %(lim)s",
        params,
    )
    counts = db().fetch(
        f"SELECT e.kind, count(*) AS n FROM graph.edges e WHERE {touching} GROUP BY e.kind ORDER BY 2 DESC",
        params,
    )
    return {"node": node[0], "counts": counts, "edges": edges}


MAX_FRONTIER = 20_000
MAX_EDGES = 60_000


def _expand(frontier: set[str], kinds: list[str] | None, budget: int) -> list[dict[str, Any]]:
    """Edges touching the frontier, at most `budget` + 1 (one extra signals the cap)."""
    return db().fetch(
        "SELECT DISTINCT src, dst, kind FROM graph.edges "
        "WHERE (src = ANY(%(f)s) OR dst = ANY(%(f)s)) AND (%(k)s::text[] IS NULL OR kind = ANY(%(k)s)) "
        "LIMIT %(lim)s",
        {"f": list(frontier), "k": kinds, "lim": budget + 1},
    )


def shortest_paths(
    src: str,
    dst: str,
    max_hops: int,
    kinds: list[str] | None,
    expand: Callable[[set[str], list[str] | None, int], list[dict[str, Any]]] = _expand,
    max_paths: int = 10,
    max_edges: int = MAX_EDGES,
) -> tuple[list[list[str]], dict[tuple[str, str], str], bool, bool]:
    """Bidirectional BFS over undirected edges.

    Returns (paths, edge kinds, search_capped, paths_truncated). search_capped means the edge or
    frontier budget ran out before a meet, so a longer search might still find a path.
    """
    if src == dst:
        return [[src]], {}, False, False
    parents: list[dict[str, set[str]]] = [{src: set()}, {dst: set()}]
    frontiers: list[set[str]] = [{src}, {dst}]
    edge_kind: dict[tuple[str, str], str] = {}
    capped = False
    edges_seen = 0
    meet: set[str] = set()
    for _ in range(max_hops):
        side = 0 if len(frontiers[0]) <= len(frontiers[1]) else 1
        if not frontiers[side]:
            break
        if len(frontiers[side]) > MAX_FRONTIER:
            capped = True
            break
        budget = max_edges - edges_seen
        batch = expand(frontiers[side], kinds, budget)
        if len(batch) > budget:
            capped = True
            break
        edges_seen += len(batch)
        nxt: set[str] = set()
        for e in batch:
            for a, b in ((e["src"], e["dst"]), (e["dst"], e["src"])):
                if a in frontiers[side] and b not in parents[side]:
                    nxt.add(b)
                if a in frontiers[side]:
                    edge_kind[(a, b)] = edge_kind[(b, a)] = e["kind"]
                    if b not in parents[side] or b in nxt:
                        parents[side].setdefault(b, set()).add(a)
        frontiers[side] = nxt
        meet = nxt & parents[1 - side].keys()
        if meet:
            break
    if not meet:
        return [], edge_kind, capped, False

    def walk(node: str, side: int) -> Iterator[list[str]]:
        ps = parents[side][node]
        if not ps:
            yield [node]
            return
        for p in sorted(ps):
            for path in walk(p, side):
                yield [*path, node]

    paths: list[list[str]] = []
    for m in sorted(meet):
        for left in walk(m, 0):
            for right in walk(m, 1):
                if len(paths) == max_paths:
                    return paths, edge_kind, capped, True
                paths.append(left + list(reversed(right))[1:])
    return paths, edge_kind, capped, False


@mcp.tool(annotations=READ_ONLY)
@logged
def graph_paths(
    src: Annotated[str, Field(description="Start node id, e.g. 'grant:R03OD032630'.")],
    dst: Annotated[str, Field(description="End node id, e.g. 'org:ror:00f54p054'.")],
    max_hops: Annotated[int, Field(ge=1, le=6)] = 4,
    edge_kinds: Annotated[
        list[EdgeKind] | None, Field(description="Only traverse these edge kinds.")
    ] = None,
) -> dict[str, Any]:
    """Shortest connections between two nodes (edges treated as undirected), up to 10 paths.
    search_capped=true means the search hit its edge budget before finding a path (a path may
    still exist); paths_truncated=true means there are more than 10 shortest paths.
    Hub nodes (big orgs, prolific authors) make searches explode; restrict edge_kinds when
    you know the route, e.g. ['funded_by', 'cites'] for grant-to-paper chains."""
    known = {
        r["node_id"]
        for r in db().fetch(
            "SELECT node_id FROM graph.nodes WHERE node_id = ANY(%s)", ([src, dst],)
        )
    }
    missing = [n for n in (src, dst) if n not in known]
    if missing:
        raise ValueError(f"Unknown node id(s) {missing}. Use find_nodes.")
    paths, kinds_by_edge, capped, truncated = shortest_paths(
        src, dst, max_hops, list(edge_kinds) if edge_kinds else None
    )
    ids = sorted({n for p in paths for n in p})
    labels = (
        {
            r["node_id"]: r
            for r in db().fetch(
                "SELECT node_id, kind, label FROM graph.nodes WHERE node_id = ANY(%s)", (ids,)
            )
        }
        if ids
        else {}
    )
    out = [
        [
            {
                **labels.get(n, {"node_id": n}),
                **({"via": kinds_by_edge.get((p[i - 1], n))} if i else {}),
            }
            for i, n in enumerate(p)
        ]
        for p in paths
    ]
    return {
        "paths": out,
        "hops": len(paths[0]) - 1 if paths else None,
        "search_capped": capped,
        "paths_truncated": truncated,
    }


# ------------------------------------------------------------------ typed shortcuts


@mcp.tool(annotations=READ_ONLY)
@logged
def dataset_mentions(
    resource: Annotated[
        str | None, Field(description="metabolomics, sparc, hubmap, sennet, lincs, exrna or 4dn.")
    ] = None,
    identifier: Annotated[
        str | None,
        Field(description="Canonical id, e.g. 'doi:10.35079/hbm389.pkhl.936' or 'mw:ST000046'."),
    ] = None,
    relation: Annotated[
        Literal["deposit", "reuse", "mixed", "reference", "unclear"] | None, Field()
    ] = None,
    limit: Annotated[int, Field(ge=1, le=1000)] = 100,
) -> dict[str, Any]:
    """Papers that mention CFDE dataset identifiers, with the sentence and the heuristic
    relation label, plus a summary by resource and relation. Use relation='reuse' (or 'mixed')
    for candidate secondary use, 'deposit' for data sharing."""
    where = pgsql.SQL(
        "WHERE (%(r)s::text IS NULL OR resource = %(r)s) AND (%(i)s::text IS NULL OR identifier = %(i)s) "
        "AND (%(rel)s::text IS NULL OR relation = %(rel)s)"
    )
    params = {"r": resource, "i": identifier, "rel": relation, "lim": clamp_limit(limit)}
    summary = db().fetch(
        pgsql.SQL(
            "SELECT resource, relation, count(DISTINCT pmcid) AS papers, count(DISTINCT identifier) AS identifiers "
            "FROM analytics.dataset_mentions {} GROUP BY 1, 2 ORDER BY 1, 3 DESC"
        ).format(where),
        params,
    )
    rows = db().fetch(
        pgsql.SQL(
            "SELECT pmid, pmcid, pub_year, title, journal, resource, identifier, relation, sections, "
            "sentence, in_c2m2, c2m2_name FROM analytics.dataset_mentions {} "
            "ORDER BY pub_year DESC NULLS LAST LIMIT %(lim)s"
        ).format(where),
        params,
    )
    return {"summary": summary, "mentions": rows}


@mcp.tool(annotations=READ_ONLY)
@logged
def pubsearch_summary(
    program: Annotated[
        str, Field(description="Program slug from the latest pubsearch run, e.g. 'cfde'.")
    ] = "cfde",
) -> list[dict[str, Any]]:
    """Publication impact tiers from the latest pubsearch run (PPST method): paper counts per
    tier (Awardee, User, Broader influence) and per query cluster. Report
    paper_count_excl_preprints; never add Broader influence to the other tiers."""
    return db().fetch(
        "SELECT * FROM analytics.pubsearch_current_summary WHERE program = %s ORDER BY level, label",
        (program,),
    )


@mcp.resource(
    "cfde://about",
    name="about",
    mime_type="text/markdown",
    description="What the curated CFDE data covers and how to use this server.",
)
def about_resource() -> str:
    return INSTRUCTIONS


# ------------------------------------------------------------------ entry point


class _InterceptHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            level: str | int = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno
        logger.opt(depth=6, exception=record.exc_info).log(level, record.getMessage())


def main() -> None:
    p = argparse.ArgumentParser(description="CFDE Atlas data MCP server")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args()
    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if a.verbose else "INFO", serialize=True)
    logging.basicConfig(handlers=[_InterceptHandler()], level=0, force=True)
    telemetry.setup("cfde-atlas-mcp")  # no-op unless OTEL_EXPORTER_OTLP_ENDPOINT is set
    mcp.run(
        transport="streamable-http",
        host=a.host,
        port=a.port,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )


if __name__ == "__main__":
    main()
