"""DuckPGQ over the graph files (#88).

Loads the parquet graph build (cfde_atlas_etl.graph_build; default
<GRAPH_OUT_DIR>/latest) into DuckDB, one table per node and edge kind with edges
deduped across sources, declares a SQL/PGQ property graph over them, and runs the
.sql files under sql/graph/.

    uv run python -m cfde_atlas_etl.scripts.graph_pgq            # run all queries
    uv run python -m cfde_atlas_etl.scripts.graph_pgq --shell   # drop into a REPL
    uv run python -m cfde_atlas_etl.scripts.graph_pgq --db graph.duckdb
"""

from __future__ import annotations

import argparse
import code
import re
from pathlib import Path

import duckdb

from cfde_atlas_etl.graph_build import out_root

LABEL_METHOD = "clef-flash-v1"  # the one mention-label method queries count (#136)

QUERY_DIR = Path(__file__).resolve().parents[3] / "sql" / "graph"

# Edge files keep one row per source; the property graph wants one row per link.
LOAD_SQL = """
CREATE OR REPLACE TABLE paper AS
    SELECT node_id, label AS title, pub_year, cfde_awardee FROM '{d}/nodes/paper.parquet';
CREATE OR REPLACE TABLE grant_ AS
    SELECT node_id, label AS title, cfde, activity_code, organization
    FROM '{d}/nodes/grant.parquet';
CREATE OR REPLACE TABLE dataset AS
    SELECT node_id, label, resource, in_c2m2 FROM '{d}/nodes/dataset.parquet';
CREATE OR REPLACE TABLE resource AS
    SELECT node_id, label, resource_type, program, archived, last_cf_support_fy, data_type
    FROM '{d}/nodes/resource.parquet';
CREATE OR REPLACE TABLE person AS SELECT node_id, label FROM '{d}/nodes/person.parquet';
CREATE OR REPLACE TABLE org AS SELECT node_id, label FROM '{d}/nodes/org.parquet';

CREATE OR REPLACE TABLE cites AS SELECT DISTINCT src, dst FROM '{d}/edges/cites.parquet';
CREATE OR REPLACE TABLE funded_by AS SELECT DISTINCT src, dst FROM '{d}/edges/funded_by.parquet';
CREATE OR REPLACE TABLE authored AS
    SELECT src, dst, min(position) AS position, bool_or(is_last) AS is_last
    FROM '{d}/edges/authored.parquet' GROUP BY src, dst;
CREATE OR REPLACE TABLE affiliated AS
    SELECT DISTINCT src, dst, paper, country FROM '{d}/edges/affiliated.parquet';
CREATE OR REPLACE TABLE pi_of AS SELECT DISTINCT src, dst FROM '{d}/edges/pi_of.parquet';
CREATE OR REPLACE TABLE held_by AS
    SELECT DISTINCT src, dst, country FROM '{d}/edges/held_by.parquet';
-- Mention labels from ONE method ({label_method}, default the reuse classifier; heuristic-v1
-- only for pairs it has no row for) plus asserted links; unlabeled routes (regex, Europe PMC,
-- Data Citation Corpus) only say the pair exists. Heuristic and classifier rows never both
-- count (#136); the build's labeled_mentions() applies the same rule.
CREATE OR REPLACE TABLE mention_label AS
    WITH m AS (SELECT * FROM '{d}/edges/mentions.parquet')
    SELECT src, dst, relation, method FROM m WHERE method = '{label_method}'
    UNION ALL
    SELECT src, dst, relation, method FROM m h WHERE method = 'heuristic-v1' AND NOT EXISTS (
        SELECT 1 FROM m c WHERE c.method = '{label_method}' AND c.src = h.src AND c.dst = h.dst);
CREATE OR REPLACE TABLE mentions AS
    SELECT DISTINCT src, dst, relation FROM (
        SELECT src, dst, relation FROM '{d}/edges/mentions.parquet'
        WHERE knowledge_level = 'knowledge_assertion'
        UNION ALL SELECT src, dst, relation FROM mention_label
        UNION ALL SELECT src, dst, NULL FROM '{d}/edges/mentions.parquet' WHERE relation IS NULL);
-- paper -> program, the same one-method rule (#152): the classifier's relation for program pairs.
CREATE OR REPLACE TABLE mentions_resource AS
    WITH m AS (SELECT * FROM '{d}/edges/mentions_resource.parquet')
    SELECT DISTINCT src, dst, relation FROM m WHERE method = '{label_method}';
-- What a paper's text cites, per full-text or annotation route (#154): dataset identifiers, and
-- the program's portal ids and data releases. Repository and DCC records are left out: they link
-- a paper to a dataset without the paper citing it.
CREATE OR REPLACE TABLE cites_dataset AS
    SELECT DISTINCT src, dst FROM '{d}/edges/mentions.parquet'
    WHERE primary_knowledge_source IN ('cdsci:pmc_fulltext', 'epmc', 'datacite:mdc', 'cfde-atlas:dataset_mentions');
CREATE OR REPLACE TABLE program_text AS
    SELECT src, dst, list_contains((evidence->'$.kinds')::VARCHAR[], 'accession') AS accession,
           len((evidence->'$.versions')::VARCHAR[]) > 0 AS version
    FROM '{d}/edges/mentions_resource.parquet' WHERE primary_knowledge_source = 'cdsci:pmc_fulltext';
-- The classifier's attribution answer per (paper, dataset): null where it wasn't asked.
CREATE OR REPLACE TABLE mention_attribution AS
    SELECT src, dst, max(attribution_probability) AS attribution_probability
    FROM '{d}/edges/mentions.parquet' WHERE method = '{label_method}' GROUP BY src, dst;
CREATE OR REPLACE TABLE attributed_to AS
    SELECT DISTINCT src, dst FROM '{d}/edges/attributed_to.parquet';
CREATE OR REPLACE TABLE hosted_by AS SELECT DISTINCT src, dst FROM '{d}/edges/hosted_by.parquet';
CREATE OR REPLACE TABLE dataset_funded_by AS
    SELECT DISTINCT src, dst FROM '{d}/edges/dataset_funded_by.parquet';
-- name-keyed person -> ORCID-keyed person, one row per method (docs/graph.md "People").
CREATE OR REPLACE TABLE same_as AS
    SELECT DISTINCT src, dst, method, n_orcids FROM '{d}/edges/same_as.parquet';
-- person -> dbGaP study, one row per published request (#115).
CREATE OR REPLACE TABLE requested_access AS
    SELECT edge_id, src, dst, approval_date, request_status, organization
    FROM '{d}/edges/requested_access.parquet';
-- One row per list: lists disagree on consortium (null when a list doesn't say).
CREATE OR REPLACE TABLE uses AS
    SELECT DISTINCT src, dst, primary_knowledge_source, consortium, komp_allele
    FROM '{d}/edges/uses.parquet';
-- Every edge row with its provenance (not deduped), for route comparisons.
CREATE OR REPLACE TABLE edge_routes AS
    SELECT regexp_extract(filename, '([^/]+)\.parquet$', 1) AS kind, edge_id, src, dst,
           primary_knowledge_source, knowledge_level, agent_type, method, relation
    FROM read_parquet('{d}/edges/*.parquet', filename = true, union_by_name = true);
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
               DESTINATION KEY (dst) REFERENCES resource (node_id),
    dataset_funded_by SOURCE KEY (src) REFERENCES dataset (node_id)
               DESTINATION KEY (dst) REFERENCES grant_ (node_id),
    uses       SOURCE KEY (src) REFERENCES paper (node_id)
               DESTINATION KEY (dst) REFERENCES resource (node_id)
);
"""


def connect(
    db: str = ":memory:", build: Path | None = None, label_method: str = LABEL_METHOD
) -> duckdb.DuckDBPyConnection:
    build = (build or out_root() / "latest").resolve()
    con = duckdb.connect(db)
    con.sql("INSTALL duckpgq FROM community; LOAD duckpgq;")
    con.sql(LOAD_SQL.format(d=build, label_method=label_method.replace("'", "")))
    con.sql(GRAPH_SQL)
    return con


def strip_comments(sql: str) -> str:
    """Drop ``--`` line comments: duckpgq's parser fails on queries whose comments hold ``->``."""
    return re.sub(r"--[^\n]*", "", sql)


def run_queries(con: duckdb.DuckDBPyConnection, names: list[str] | None = None) -> None:
    for path in sorted(QUERY_DIR.glob("setup/*.sql")):
        for stmt in strip_comments(path.read_text()).split(";"):
            if stmt.strip():
                con.execute(stmt)
    for path in sorted(QUERY_DIR.glob("*.sql")):
        if names and path.stem not in names:
            continue
        print(f"\n== {path.stem}")
        *setup, final = [q for q in strip_comments(path.read_text()).split(";") if q.strip()]
        for stmt in setup:
            con.execute(stmt)
        con.sql(final).show(max_rows=60, max_width=200)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--db", default=":memory:", help="DuckDB file to build (default in-memory)")
    p.add_argument("--build", type=Path, help="graph build dir (default <GRAPH_OUT_DIR>/latest)")
    p.add_argument("--query", action="append", help="Run only these sql/graph/<name>.sql")
    p.add_argument(
        "--label-method",
        default=LABEL_METHOD,
        help="mention-label method the queries count (heuristic-v1 to compare)",
    )
    p.add_argument("--shell", action="store_true", help="Open a Python REPL with `con`")
    a = p.parse_args()
    con = connect(a.db, a.build, a.label_method)
    if a.shell:
        code.interact(local={"con": con}, banner="DuckPGQ graph `cfde` loaded; try con.sql(...)")
    else:
        run_queries(con, a.query)


if __name__ == "__main__":
    main()
