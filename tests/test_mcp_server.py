"""Tests for the data MCP server (#96): SQL guard, graph BFS, tool contract snapshot."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any

import pytest

from cfde_atlas_etl.mcp_server.db import clamp_limit, clean_sql
from cfde_atlas_etl.mcp_server.server import mcp, shortest_paths

SNAPSHOT = Path(__file__).parent / "fixtures" / "mcp_tools.json"


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        "  with x as (select 1) select * from x;",
        "-- comment\nSELECT 'a;b' AS s",
        "TABLE analytics.publications",
        'SELECT 1 AS "semi;colon"',
    ],
)
def test_clean_sql_accepts_read_only(sql: str) -> None:
    assert clean_sql(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM analytics.publications",
        "SELECT 1; DROP TABLE x",
        "/* SELECT */ UPDATE t SET a = 1",
        "COPY t TO '/tmp/x'",
        "",
    ],
)
def test_clean_sql_rejects(sql: str) -> None:
    with pytest.raises(ValueError):
        clean_sql(sql)


def test_clamp_limit() -> None:
    assert clamp_limit(None) == 200
    assert clamp_limit(0) == 200
    assert clamp_limit(10**9) == 5000


EDGES = [
    ("pmid:2", "pmid:1", "cites"),
    ("pmid:1", "grant:A", "funded_by"),
    ("pmid:2", "grant:B", "funded_by"),
    ("grant:B", "org:x", "held_by"),
    ("pmid:3", "grant:B", "funded_by"),
    ("pmid:3", "pmid:1", "cites"),
]


def fake_expand(frontier: set[str], kinds: list[str] | None, budget: int) -> list[dict[str, Any]]:
    return [
        {"src": s, "dst": d, "kind": k}
        for s, d, k in EDGES
        if (s in frontier or d in frontier) and (kinds is None or k in kinds)
    ]


def test_shortest_paths_finds_all_shortest() -> None:
    paths, kinds, capped, truncated = shortest_paths(
        "grant:A", "org:x", 6, None, expand=fake_expand
    )
    assert not capped and not truncated
    assert sorted(paths) == [
        ["grant:A", "pmid:1", "pmid:2", "grant:B", "org:x"],
        ["grant:A", "pmid:1", "pmid:3", "grant:B", "org:x"],
    ]
    assert kinds[("grant:B", "org:x")] == "held_by"


def test_shortest_paths_respects_kinds_and_hops() -> None:
    assert shortest_paths("grant:A", "org:x", 6, ["cites"], expand=fake_expand)[0] == []
    assert shortest_paths("grant:A", "org:x", 3, None, expand=fake_expand)[0] == []
    assert shortest_paths("pmid:1", "pmid:1", 3, None, expand=fake_expand)[0] == [["pmid:1"]]


def _contract() -> list[dict[str, Any]]:
    tools = asyncio.run(mcp.list_tools())
    return [
        {
            "name": t.name,
            "input_schema": t.input_schema,
            "read_only": bool(t.annotations and t.annotations.read_only_hint),
        }
        for t in sorted(tools, key=lambda t: t.name)
    ]


def test_tool_contract_snapshot() -> None:
    """Tool names and parameters are a contract with the atlas agent (seandavi/cfde-atlas#84).

    A deliberate change: regenerate with UPDATE_MCP_SNAPSHOT=1 pytest tests/test_mcp_server.py
    and bump the server version.
    """
    current = _contract()
    if os.environ.get("UPDATE_MCP_SNAPSHOT"):
        SNAPSHOT.write_text(json.dumps(current, indent=2, sort_keys=True) + "\n")
    assert current == json.loads(SNAPSHOT.read_text())
    assert all(t["read_only"] for t in current)


def test_shortest_paths_budget_and_truncation() -> None:
    _, _, capped, _ = shortest_paths("grant:A", "org:x", 6, None, expand=fake_expand, max_edges=1)
    assert capped
    paths, _, _, truncated = shortest_paths(
        "grant:A", "org:x", 6, None, expand=fake_expand, max_paths=1
    )
    assert len(paths) == 1 and truncated
