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


def test_person_keys_and_same_as() -> None:
    """#113: ORCID parsing, name keys, and same_as rows per method on a tiny fixture."""
    con = duckdb.connect()
    con.execute((gb.SQL_DIR / "_macros.sql").read_text())
    orcid = "SELECT orcid(?)"
    assert con.execute(orcid, ["https://orcid.org/0000-0002-1825-009x"]).fetchone() == (
        "0000-0002-1825-009X",
    )
    assert con.execute(orcid, ["0000-0003-0098-476"]).fetchone() == (None,)  # check digit cut
    assert con.execute("SELECT person_key(' Van  Dyke ', 'jo')").fetchone() == (
        "person:name:van dyke j",
    )
    # name node "wang y" (iCite paper p2 with coauthor "li x", org u1) and two ORCIDs
    # recorded under that name: A shares the coauthor and the org, B shares neither.
    con.execute(
        "CREATE TABLE authorship AS SELECT *, 'epmc' AS source, now() AS fetched_at FROM (VALUES "
        "('p1', 1, 2, 'person:orcid:A', 'person:name:wang y', 'A'), "
        "('p1', 2, 2, 'person:name:li x', 'person:name:li x', NULL), "
        "('p2', 1, 2, 'person:name:wang y', 'person:name:wang y', NULL), "
        "('p2', 2, 2, 'person:name:li x', 'person:name:li x', NULL), "
        "('p3', 1, 1, 'person:orcid:B', 'person:name:wang y', 'B')"
        ") t(paper, position, n_authors, person, name_key, orcid)"
    )
    con.execute("CREATE TABLE n_person AS SELECT DISTINCT person AS node_id FROM authorship")
    con.execute(
        "CREATE TABLE e_affiliated AS SELECT * FROM (VALUES "
        "('person:orcid:A', 'org:u1'), ('person:name:wang y', 'org:u1'), "
        "('person:orcid:B', 'org:u2')) t(src, dst)"
    )
    con.execute("CREATE TABLE e_pi_of (src VARCHAR, dst VARCHAR)")
    con.execute("CREATE TABLE e_held_by (src VARCHAR, dst VARCHAR)")
    same_as = (gb.SQL_DIR / "edges" / "same_as.sql").read_text()
    got = con.execute(
        f"SELECT dst, method, knowledge_level, n_orcids FROM ({same_as}) ORDER BY ALL"
    ).fetchall()
    assert got == [
        ("person:orcid:A", "coauthor_overlap-v1", "prediction", 2),
        ("person:orcid:A", "institution_overlap-v1", "prediction", 2),
        ("person:orcid:A", "orcid_author_record", "knowledge_assertion", 2),
        ("person:orcid:B", "orcid_author_record", "knowledge_assertion", 2),
    ]


def test_staged_placeholder_reads_latest_run(tmp_path: Path, monkeypatch) -> None:
    from cfde_atlas_etl.staging import stage

    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    with stage("demo") as run:
        run.write_ndjson("people", [{"k": "a", "n": 1}, {"k": "b", "n": 2}])
    people = (
        "CREATE OR REPLACE TEMP TABLE people AS SELECT * FROM '{{staged:demo}}/people.ndjson.gz';"
    )
    out, r = build(tmp_path, **{"shared/10_people.sql": people})
    assert gb.counts(out, r["spec"])["nodes"]["person"] == 2
    assert gb.staged_runs(tmp_path / "sql") == {"demo": str(run.path)}


def test_optional_staged_placeholder_without_run(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    people = (
        "CREATE OR REPLACE TEMP TABLE people AS SELECT * FROM (VALUES ('a', 1)) t(k, n) "
        "UNION ALL SELECT * FROM read_json('{{staged?:nope}}/people.ndjson.gz', "
        "format = 'newline_delimited', columns = {k: 'VARCHAR', n: 'INTEGER'});"
    )
    out, r = build(tmp_path, **{"shared/10_people.sql": people})
    assert gb.counts(out, r["spec"])["nodes"]["person"] == 1
    assert gb.staged_runs(tmp_path / "sql") == {"nope": "skipped: no staged run"}


def test_core_project_from_c2m2_project_fields() -> None:
    # 4DN puts the award in the project name, SPARC in the local id; others name none.
    con = duckdb.connect()
    con.execute((gb.SQL_DIR / "_macros.sql").read_text())
    got = con.execute(
        "SELECT core_project(regexp_extract(x, '^\\S+')) FROM (VALUES "
        "('1U01DK127422-01 - Andrew Belmont'), ('U41NS129514S1'), ('OD008540-01'), "
        "('75N95024D00038'), ('EXR-KJENS1ADPD0000-ST'), ('TMC - University of Pennsylvania')) t(x)"
    ).fetchall()
    assert [g for (g,) in got] == ["U01DK127422", "U41NS129514", None, None, None, None]


def test_union_views_cover_every_kind() -> None:
    spec = gb.load_spec()
    ddl = gb.union_views_sql(spec)
    nodes, edges = (d for d in ddl if d.startswith("CREATE VIEW"))
    assert nodes.startswith("CREATE VIEW graph.nodes (node_id, kind, label, props) AS SELECT")
    assert edges.startswith("CREATE VIEW graph.edges (src, dst, kind, props) AS SELECT")
    for view, group, prefix in ((nodes, "nodes", "n"), (edges, "edges", "e")):
        assert view.count(" UNION ALL ") == len(spec[group]) - 1
        for kind in spec[group]:
            assert f"'{kind}'::text" in view and f"FROM graph.{prefix}_{kind} t" in view
