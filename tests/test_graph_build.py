"""Graph file build: runner order and spec checks on a tiny fixture (no database)."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from cfde_atlas_etl import graph_build as gb

SPEC = """
slots:
  node_id: {identifier: true, description: id}
  label: {description: label}
  source: {multivalued: true, description: sources}
  edge_id: {identifier: true, description: edge id}
  src: {description: src}
  dst: {description: dst}
  primary_knowledge_source: {description: pks}
  knowledge_level: {range: KnowledgeLevelEnum, description: level}
  n: {range: integer, description: a number}
enums:
  KnowledgeLevelEnum: {permissible_values: {knowledge_assertion: {}, prediction: {}}}
classes:
  Node: {abstract: true, slots: [node_id, label], mixins: [NodeProv]}
  NodeProv: {mixin: true, slots: [source]}
  Edge: {abstract: true, slots: [edge_id, src, dst], mixins: [EdgeProv]}
  EdgeProv: {mixin: true, slots: [primary_knowledge_source, knowledge_level]}
  Person: {is_a: Node, description: P, annotations: {id_scheme: "person:<x>"}, slots: [n]}
  Paper: {is_a: Node, description: A, annotations: {id_scheme: "paper:<x>"}}
  Authored:
    is_a: Edge
    description: E
    slot_usage: {src: {range: Person}, dst: {range: Paper}}
    unique_keys: {edge_key: {unique_key_slots: [src, dst, primary_knowledge_source]}}
"""

FILES = {
    "_macros.sql": "CREATE OR REPLACE MACRO pid(x) AS 'person:' || x;",
    # shared/ runs sorted: 20 reads the table 10 creates
    "shared/10_people.sql": "CREATE OR REPLACE TEMP TABLE people AS SELECT * FROM (VALUES ('a', 1), ('b', 2)) t(k, n);",
    "shared/20_links.sql": "CREATE OR REPLACE TEMP TABLE links AS SELECT pid(k) AS src, 'paper:1' AS dst FROM people;",
    "nodes/person.sql": "SELECT pid(k) AS node_id, k AS label, n::INT AS n, ['x'] AS source FROM people",
    "nodes/paper.sql": "SELECT 'paper:1' AS node_id, 'P1' AS label, ['x'] AS source",
    "edges/authored.sql": "SELECT src, dst, 'x' AS primary_knowledge_source, "
    "'knowledge_assertion' AS knowledge_level FROM links",
}


def fixture(tmp_path: Path, **overrides: str) -> Path:
    sql = tmp_path / "sql"
    for name, text in {gb.SCHEMA: SPEC, **FILES, **overrides}.items():
        (sql / name).parent.mkdir(parents=True, exist_ok=True)
        (sql / name).write_text(text)
    return sql


def build(tmp_path: Path, **overrides: str) -> tuple[Path, dict]:
    sql = fixture(tmp_path, **overrides)
    spec = gb.load_spec(sql)
    con = duckdb.connect()
    order = gb.run_sql(con, spec, sql)
    out = tmp_path / "out"
    gb.write_parquet(con, spec, out)
    return out, {"spec": spec, "order": order}


def test_runner_order_and_clean_build(tmp_path: Path) -> None:
    out, r = build(tmp_path)
    assert r["order"] == [
        "_macros.sql",
        "shared/10_people.sql",
        "shared/20_links.sql",
        "nodes/person.sql",  # spec order, not alphabetical
        "nodes/paper.sql",
        "edges/authored.sql",
    ]
    assert gb.check(out, r["spec"]) == []
    assert gb.counts(out, r["spec"]) == {
        "nodes": {"person": 2, "paper": 1},
        "edges": {"authored": 2},
    }
    m = {
        "build": "x",
        "git_sha": "y",
        "finished_at": "z",
        "source_tables": [],
        "counts": gb.counts(out, r["spec"]),
    }
    assert "### authored (2 rows)" in gb.readme(r["spec"], m)
    assert r["spec"]["edges"]["authored"]["columns"][0][0] == "edge_id"
    assert r["spec"]["nodes"]["person"]["columns"][2] == ["n", "INTEGER", "a number"]


def test_check_catches_dangling_duplicate_and_type(tmp_path: Path) -> None:
    out, r = build(
        tmp_path,
        **{
            "nodes/paper.sql": "SELECT 'paper:2' AS node_id, 'P2' AS label, ['x'] AS source",
            "edges/authored.sql": "SELECT src, dst, 'x' AS primary_knowledge_source, "
            "'knowledge_assertion' AS knowledge_level FROM links UNION ALL "
            "SELECT 'person:a', 'paper:1', 'x', 'bogus'",
        },
    )
    errors = gb.check(out, r["spec"])
    assert any("duplicate keys" in e for e in errors)
    assert any("knowledge_level is not one of" in e for e in errors)
    # dangling/type checks run once keys are clean
    out, r = build(
        tmp_path,
        **{"nodes/paper.sql": "SELECT 'paper:2' AS node_id, 'P2' AS label, ['x'] AS source"},
    )
    assert gb.check(out, r["spec"]) == ["edges/authored: 2 rows whose dst is not a paper node"]
    out, r = build(
        tmp_path,
        **{
            "nodes/person.sql": "SELECT pid(k) AS node_id, k AS label, n::BIGINT AS n, ['x'] AS source FROM people"
        },
    )
    assert "nodes/person: columns" in gb.check(out, r["spec"])[0]


def test_runner_rejects_columns_off_spec(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"nodes/paper\.sql columns"):
        build(tmp_path, **{"nodes/paper.sql": "SELECT 'paper:1' AS node_id, ['x'] AS source"})


def test_repo_spec_matches_sql_files() -> None:
    spec = gb.load_spec()
    for group in ("nodes", "edges"):
        files = {p.stem for p in (gb.SQL_DIR / group).glob("*.sql")}
        assert files == set(spec[group])
    for k in spec["edges"].values():
        assert k["src"] in spec["nodes"] and k["dst"] in spec["nodes"]
        assert all(c in [n for n, _, _ in k["columns"]] for c in k["key"])
    assert spec["edges"]["pi_of"]["src"] == "person"


def test_edge_id_is_stable_hash_of_kind_and_key() -> None:
    con = duckdb.connect()
    sql = gb.edge_id_sql("cites", ["src", "dst", "method"])
    got = con.execute(
        f"SELECT {sql} = md5('cites|a|b|') FROM (SELECT 'a' AS src, 'b' AS dst, NULL AS method)"
    ).fetchone()
    assert got == (True,)
