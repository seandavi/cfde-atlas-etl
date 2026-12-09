"""DuckPGQ over the Postgres graph schema (#88).

Copies graph.nodes / graph.edges from Postgres into DuckDB (one table per node
and edge kind, with the props the queries need as typed columns), declares a
SQL/PGQ property graph over them, and runs the .sql files under sql/graph/.

    uv run --extra graph python -m cfde_atlas_etl.scripts.graph_pgq            # run all queries
    uv run --extra graph python -m cfde_atlas_etl.scripts.graph_pgq --shell   # drop into a REPL
    uv run --extra graph python -m cfde_atlas_etl.scripts.graph_pgq --db graph.duckdb

Nothing is written to Postgres; it is attached read-only.
"""

from __future__ import annotations

import argparse
import code
import os
import re
from pathlib import Path

import duckdb

QUERY_DIR = Path(__file__).resolve().parents[3] / "sql" / "graph"

LOAD_SQL = """
CREATE OR REPLACE TABLE paper AS
    SELECT node_id, label AS title, (props->>'pub_year')::INT AS pub_year,
           COALESCE((props->>'cfde_awardee')::BOOLEAN, FALSE) AS cfde_awardee
    FROM pg.graph.nodes WHERE kind = 'paper';
CREATE OR REPLACE TABLE grant_ AS
    SELECT node_id, label AS title, COALESCE((props->>'cfde')::BOOLEAN, FALSE) AS cfde,
           props->>'activity_code' AS activity_code, props->>'organization' AS organization
    FROM pg.graph.nodes WHERE kind = 'grant';
CREATE OR REPLACE TABLE dataset AS
    SELECT node_id, label, props->>'resource' AS resource,
           COALESCE((props->>'in_c2m2')::BOOLEAN, FALSE) AS in_c2m2
    FROM pg.graph.nodes WHERE kind = 'dataset';
CREATE OR REPLACE TABLE resource AS
    SELECT node_id, label FROM pg.graph.nodes WHERE kind = 'resource';
CREATE OR REPLACE TABLE person AS
    SELECT node_id, label FROM pg.graph.nodes WHERE kind = 'person';
CREATE OR REPLACE TABLE org AS
    SELECT node_id, label FROM pg.graph.nodes WHERE kind = 'org';

CREATE OR REPLACE TABLE cites AS
    SELECT src, dst FROM pg.graph.edges WHERE kind = 'cites';
CREATE OR REPLACE TABLE funded_by AS
    SELECT src, dst FROM pg.graph.edges WHERE kind = 'funded_by';
CREATE OR REPLACE TABLE authored AS
    SELECT src, dst, (props->>'position')::INT AS position,
           COALESCE((props->>'last')::BOOLEAN, FALSE) AS is_last
    FROM pg.graph.edges WHERE kind = 'authored';
CREATE OR REPLACE TABLE affiliated AS
    SELECT src, dst, props->>'paper' AS paper, props->>'country' AS country
    FROM pg.graph.edges WHERE kind = 'affiliated';
CREATE OR REPLACE TABLE pi_of AS
    SELECT src, dst FROM pg.graph.edges WHERE kind = 'pi_of';
CREATE OR REPLACE TABLE held_by AS
    SELECT src, dst, props->>'country' AS country FROM pg.graph.edges WHERE kind = 'held_by';
CREATE OR REPLACE TABLE mentions AS
    SELECT src, dst, props->>'relation' AS relation FROM pg.graph.edges WHERE kind = 'mentions';
CREATE OR REPLACE TABLE hosted_by AS
    SELECT src, dst FROM pg.graph.edges WHERE kind = 'hosted_by';
"""

GRAPH_SQL = """
CREATE PROPERTY GRAPH cfde
VERTEX TABLES (
    paper, grant_ LABEL grant_, dataset, resource, person, org
)
EDGE TABLES (
    cites      SOURCE KEY (src) REFERENCES paper (node_id)
               DESTINATION KEY (dst) REFERENCES paper (node_id),
    funded_by  SOURCE KEY (src) REFERENCES paper (node_id)
               DESTINATION KEY (dst) REFERENCES grant_ (node_id),
    authored   SOURCE KEY (src) REFERENCES person (node_id)
               DESTINATION KEY (dst) REFERENCES paper (node_id),
    affiliated SOURCE KEY (src) REFERENCES person (node_id)
               DESTINATION KEY (dst) REFERENCES org (node_id),
    pi_of      SOURCE KEY (src) REFERENCES person (node_id)
               DESTINATION KEY (dst) REFERENCES grant_ (node_id),
    held_by    SOURCE KEY (src) REFERENCES grant_ (node_id)
               DESTINATION KEY (dst) REFERENCES org (node_id),
    mentions   SOURCE KEY (src) REFERENCES paper (node_id)
               DESTINATION KEY (dst) REFERENCES dataset (node_id),
    hosted_by  SOURCE KEY (src) REFERENCES dataset (node_id)
               DESTINATION KEY (dst) REFERENCES resource (node_id)
);
"""


def connect(db: str = ":memory:", database_url: str | None = None) -> duckdb.DuckDBPyConnection:
    url = database_url or os.environ["DATABASE_URL"]
    con = duckdb.connect(db)
    con.sql("INSTALL postgres; LOAD postgres; INSTALL duckpgq FROM community; LOAD duckpgq;")
    con.execute(f"ATTACH '{url}' AS pg (TYPE postgres, READ_ONLY)")
    con.sql(LOAD_SQL)
    con.sql("DETACH pg")
    con.sql(GRAPH_SQL)
    return con


def strip_comments(sql: str) -> str:
    """Drop ``--`` line comments: duckpgq's parser fails on queries whose comments hold ``->``."""
    return re.sub(r"--[^\n]*", "", sql)


def run_queries(con: duckdb.DuckDBPyConnection, names: list[str] | None = None) -> None:
    for path in sorted(QUERY_DIR.glob("*.sql")):
        if names and path.stem not in names:
            continue
        print(f"\n== {path.stem}")
        *setup, final = [q for q in strip_comments(path.read_text()).split(";") if q.strip()]
        for stmt in setup:
            con.execute(stmt)
        con.sql(final).show(max_rows=25, max_width=200)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--db", default=":memory:", help="DuckDB file to build (default in-memory)")
    p.add_argument("--query", action="append", help="Run only these sql/graph/<name>.sql")
    p.add_argument("--shell", action="store_true", help="Open a Python REPL with `con`")
    a = p.parse_args()
    con = connect(a.db)
    if a.shell:
        code.interact(local={"con": con}, banner="DuckPGQ graph `cfde` loaded; try con.sql(...)")
    else:
        run_queries(con, a.query)


if __name__ == "__main__":
    main()
