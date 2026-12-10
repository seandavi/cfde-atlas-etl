"""Build the CFDE graph as parquet files, check them, and load them into databases.

DuckDB reads Postgres (raw.* / analytics.*, attached read-only) and runs the SQL under
sql/graph_build/ in a fixed order: _macros.sql, shared/*.sql (sorted), then one file per
node kind and per edge kind in the order of the LinkML schema
(cfde_graph.linkml.yaml). Each kind lands as one parquet file:

    <GRAPH_OUT_DIR>/<YYYY-MM-DD>/nodes/<kind>.parquet
    <GRAPH_OUT_DIR>/<YYYY-MM-DD>/edges/<kind>.parquet
    <GRAPH_OUT_DIR>/<YYYY-MM-DD>/manifest.json
    <GRAPH_OUT_DIR>/README.md                       (rewritten every build)
    <GRAPH_OUT_DIR>/latest -> <YYYY-MM-DD>          (moved only after the checks pass)

    uv run python -m cfde_atlas_etl.graph_build build      # build + check
    uv run python -m cfde_atlas_etl.graph_build load-pg    # latest -> graph.n_<kind>, graph.e_<kind>,
                                                           # views graph.nodes / graph.edges
    uv run python -m cfde_atlas_etl.graph_build check [DIR]
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import duckdb
import yaml

from cfde_atlas_etl import staging

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = ROOT / "sql" / "graph_build"
DEFAULT_OUT_DIR = "/data/davsean/data/cfde-graph"
GROUPS = {"nodes": "n", "edges": "e"}


def out_root() -> Path:
    return Path(os.environ.get("GRAPH_OUT_DIR") or DEFAULT_OUT_DIR)


SCHEMA = "cfde_graph.linkml.yaml"
# LinkML range -> DuckDB type; enums and node classes (node_id references) are VARCHAR.
TYPES: dict[str, str] = {
    "string": "VARCHAR",
    "integer": "INTEGER",
    "float": "DOUBLE",
    "boolean": "BOOLEAN",
    "date": "DATE",
    "datetime": "TIMESTAMP WITH TIME ZONE",
    "json": "JSON",
}
BASES = {"nodes": "Node", "edges": "Edge"}
PROVENANCE_KEY = ["primary_knowledge_source", "method"]
EDGE_KEY = ["src", "dst", *PROVENANCE_KEY]


def _kind(cls: str) -> str:
    """LinkML class name -> kind (PiOf -> pi_of)."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", cls).lower()


def load_spec(sql_dir: Path = SQL_DIR) -> dict[str, Any]:
    """The LinkML schema, read as plain YAML, as each kind's columns ([name, type,
    description]), key, enum columns and (edges) endpoint kinds."""
    raw = yaml.safe_load((sql_dir / SCHEMA).read_text())
    classes, slots, enums = raw["classes"], raw["slots"], raw.get("enums") or {}
    spec: dict[str, Any] = {"nodes": {}, "edges": {}}
    for group, base in BASES.items():
        b = classes[base]
        mixin_slots = [s for m in b.get("mixins", []) for s in classes[m]["slots"]]
        for name, c in classes.items():
            if c.get("is_a") != base:
                continue
            # slot_usage: the class's own, then the base's, then the mixins'
            usage = [c, b, *(classes[m] for m in b.get("mixins", []))]
            cols, kind_enums = [], {}
            for s in b["slots"] + c.get("slots", []) + mixin_slots:
                over = next((u["slot_usage"][s] for u in usage if s in u.get("slot_usage", {})), {})
                d = {**slots[s], **over}
                rng: str = d.get("range") or raw.get("default_range") or "string"
                if rng in enums:
                    kind_enums[s] = list(enums[rng]["permissible_values"])
                    t = "VARCHAR"
                else:
                    t = "VARCHAR" if rng in classes else TYPES[rng]
                cols.append([s, t + "[]" if d.get("multivalued") else t, d["description"].strip()])
            k: dict[str, Any] = {
                "description": c["description"].strip(),
                "columns": cols,
                "enums": kind_enums,
            }
            if group == "nodes":
                k["id"] = c["annotations"]["id_scheme"]
                k["key"] = ["node_id"]
            else:
                su = c.get("slot_usage", {})
                k["src"], k["dst"] = _kind(su["src"]["range"]), _kind(su["dst"]["range"])
                uk = c.get("unique_keys", {}).get("edge_key", {})
                k["key"] = uk.get("unique_key_slots", EDGE_KEY)
            spec[group][_kind(name)] = k
    return spec


def edge_id_sql(kind: str, key: list[str]) -> str:
    """md5 over the kind and the edge key: stable across builds while the key is."""
    parts = ", ".join(f"coalesce(CAST(\"{c}\" AS VARCHAR), '')" for c in key)
    return f"md5(concat_ws('|', '{kind}', {parts}))"


# {{staged:<source>}} in build SQL -> the folder of the source's latest staging run (#106).
# {{staged?:<source>}} is optional: with no completed run, it resolves to an empty run
# whose <name>.ndjson.gz files are empty, so the source contributes no rows (#116: the
# portal publication lists, so one dead API never breaks the build).
STAGED = re.compile(r"\{\{staged(\??):([\w-]+)\}\}")
EMPTY_RUN = Path(tempfile.gettempdir()) / "cfde-graph-empty-run"


def _latest(source: str, optional: str) -> Path | None:
    try:
        return staging.latest(source)
    except FileNotFoundError:
        if optional:
            logger.warning("graph build: no staged run of %s, its rows are skipped", source)
            return None
        raise


def staged_runs(sql_dir: Path = SQL_DIR) -> dict[str, str]:
    """Staging sources the build SQL reads, each with the folder of its latest run."""
    sql = " ".join(p.read_text() for p in sorted(sql_dir.rglob("*.sql")))
    found = {s: _latest(s, o) for o, s in set(STAGED.findall(sql))}
    return {s: str(p or "skipped: no staged run") for s, p in sorted(found.items())}


def _sql(path: Path) -> str:
    def sub(m: re.Match[str]) -> str:
        run = _latest(m[2], m[1])
        if run:
            return str(run)
        # ponytail: only ndjson.gz files can be read from an empty run
        EMPTY_RUN.mkdir(exist_ok=True)
        for name in re.findall(re.escape(m[0]) + r"/([\w.-]+\.ndjson\.gz)", text):
            gzip.open(EMPTY_RUN / name, "wt").close()
        return str(EMPTY_RUN)

    text = path.read_text()
    return STAGED.sub(sub, text)


def run_sql(
    con: duckdb.DuckDBPyConnection, spec: dict[str, Any], sql_dir: Path = SQL_DIR
) -> list[str]:
    """Run the build SQL in order into tables n_<kind> / e_<kind>; return the files run."""
    files = [sql_dir / "_macros.sql", *sorted((sql_dir / "shared").glob("*.sql"))]
    for path in files:
        con.execute(_sql(path))
    for group, prefix in GROUPS.items():
        for kind, k in spec[group].items():
            path = sql_dir / group / f"{kind}.sql"
            sql = _sql(path)
            if group == "edges":  # edge_id comes from the key, so derived edges can cite it
                sql = f"SELECT {edge_id_sql(kind, k['key'])} AS edge_id, * FROM ({sql})"
            con.execute(f"CREATE OR REPLACE TABLE {prefix}_{kind} AS {sql}")
            got = [r[0] for r in con.execute(f"DESCRIBE {prefix}_{kind}").fetchall()]
            want = [c[0] for c in k["columns"]]
            if sorted(got) != sorted(want):
                raise ValueError(f"{group}/{kind}.sql columns {got} != spec {want}")
            files.append(path)
    return [str(p.relative_to(sql_dir)) for p in files]


def write_parquet(con: duckdb.DuckDBPyConnection, spec: dict[str, Any], out: Path) -> None:
    for group, prefix in GROUPS.items():
        (out / group).mkdir(parents=True, exist_ok=True)
        for kind, k in spec[group].items():
            cols = ", ".join(f'"{c[0]}"' for c in k["columns"])
            order = ", ".join(f'"{c}"' for c in k["key"])
            con.execute(
                f"COPY (SELECT {cols} FROM {prefix}_{kind} ORDER BY {order}) "
                f"TO '{out / group / kind}.parquet' (FORMAT parquet, COMPRESSION zstd)"
            )


def check(build: Path, spec: dict[str, Any]) -> list[str]:
    """Problems with a build directory: column names/types, key uniqueness, dangling edges."""
    con = duckdb.connect()
    errors: list[str] = []
    for group in GROUPS:
        for kind, k in spec[group].items():
            path = build / group / f"{kind}.parquet"
            if not path.exists():
                errors.append(f"{group}/{kind}: missing {path.name}")
                continue
            con.execute(f"CREATE VIEW {group}_{kind} AS SELECT * FROM read_parquet('{path}')")
            got = [(r[0], r[1]) for r in con.execute(f"DESCRIBE {group}_{kind}").fetchall()]
            want = [(c[0], c[1]) for c in k["columns"]]
            if got != want:
                errors.append(f"{group}/{kind}: columns {got} != spec {want}")
                continue
            key = ", ".join(f'"{c}"' for c in k["key"])
            n, distinct, nulls = con.execute(
                f"SELECT count(*), count(DISTINCT ({key})), "
                f"count(*) FILTER ({' OR '.join(f'{c} IS NULL' for c in k['key'][:2])}) "
                f"FROM {group}_{kind}"
            ).fetchone() or (0, 0, 0)
            if n != distinct:
                errors.append(f"{group}/{kind}: {n - distinct} duplicate keys on ({key})")
            if nulls:
                errors.append(f"{group}/{kind}: {nulls} rows with a null id")
            for col, values in k["enums"].items():
                vals = ", ".join(_lit(v) for v in values)
                (bad,) = con.execute(
                    f"SELECT count(*) FROM {group}_{kind} WHERE {col} IS NULL OR {col} NOT IN ({vals})"
                ).fetchone() or (0,)
                if bad:
                    errors.append(f"{group}/{kind}: {bad} rows whose {col} is not one of {values}")
    if errors:
        return errors
    nodes = " UNION ALL ".join(f"SELECT node_id FROM nodes_{kind}" for kind in spec["nodes"])
    (dups,) = con.execute(
        f"SELECT count(*) - count(DISTINCT node_id) FROM ({nodes})"
    ).fetchone() or (0,)
    if dups:
        errors.append(f"nodes: {dups} node_ids shared across kinds")
    for kind, k in spec["edges"].items():
        for end in ("src", "dst"):
            (n,) = con.execute(
                f"SELECT count(*) FROM edges_{kind} e ANTI JOIN nodes_{k[end]} n "
                f"ON n.node_id = e.{end}"
            ).fetchone() or (0,)
            if n:
                errors.append(f"edges/{kind}: {n} rows whose {end} is not a {k[end]} node")
    return errors


def counts(build: Path, spec: dict[str, Any]) -> dict[str, dict[str, int]]:
    con = duckdb.connect()
    return {
        group: {
            kind: int(
                (
                    con.execute(f"SELECT count(*) FROM '{build / group / kind}.parquet'").fetchone()
                    or (0,)
                )[0]
            )
            for kind in spec[group]
        }
        for group in GROUPS
    }


def _git_sha() -> str | None:
    try:
        return subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _redact(url: str) -> str:
    u = urlsplit(url)
    return f"{u.scheme}://{u.hostname}:{u.port or 5432}{u.path}"


def manifest(
    build: Path,
    spec: dict[str, Any],
    database_url: str,
    started: dt.datetime,
    sql_dir: Path = SQL_DIR,
) -> dict[str, Any]:
    sql = " ".join(p.read_text() for p in sql_dir.rglob("*.sql"))
    return {
        "build": build.name,
        "started_at": started.isoformat(timespec="seconds"),
        "finished_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "git_sha": _git_sha(),
        "duckdb_version": duckdb.__version__,
        "postgres": _redact(database_url),
        "source_tables": sorted(set(re.findall(r"\bpg\.(\w+\.\w+)", sql))),
        "staged_runs": staged_runs(sql_dir),
        "counts": counts(build, spec),
    }


def readme(spec: dict[str, Any], m: dict[str, Any]) -> str:
    def table(cols: list[list[str]]) -> str:
        rows = "\n".join(f"| `{n}` | {t} | {d.replace('|', '\\|')} |" for n, t, d in cols)
        return f"| column | type | description |\n|---|---|---|\n{rows}\n"

    n_rows = m["counts"]
    out = [
        f"""# CFDE graph files

Generated by `cfde_atlas_etl.graph_build` (repo seandavi/cfde-atlas-etl, docs/graph.md);
this README is rewritten on every build. Latest build: **{m["build"]}** (git
`{m["git_sha"]}`, finished {m["finished_at"]}).

## Layout

```
<this dir>/<YYYY-MM-DD>/nodes/<kind>.parquet   one file per node kind
<this dir>/<YYYY-MM-DD>/edges/<kind>.parquet   one file per edge kind
<this dir>/<YYYY-MM-DD>/manifest.json          row counts, build time, git sha, source tables
<this dir>/latest -> <YYYY-MM-DD>              newest build that passed its checks
```

Every build is checked before `latest` moves: columns and types match the schema below
(LinkML, `sql/graph_build/cfde_graph.linkml.yaml` in the repo), node ids are unique
(within and across kinds), edge keys are unique, `knowledge_level` and `agent_type`
hold Biolink enum values, and every edge endpoint exists as a node of the declared kind.

## IDs and provenance

`node_id` is a namespaced string, so ids never collide across kinds. Edges point at node
ids through `src` and `dst`. Every node carries `source` (list of sources it was seen
in) and `as_of` (latest `fetched_at` of those rows).

Edges carry Biolink-style provenance, so two routes to the same link stay separate
rows that can be compared (which route finds what, where they agree):

- `primary_knowledge_source`: who asserts the edge (`nih:reporter`, `nih:icite`,
  `epmc`, `cfde-atlas:dataset_mentions`, `cfde:c2m2:<dcc>`, `dcc_api:<program>`, or
  `cfde-atlas:inferred` for derived edges).
- `knowledge_level`: `knowledge_assertion` (the source states it), `prediction` (a
  matcher or heuristic made it: ROR/heuristic org matches, dataset mention labels), or
  `logical_entailment` (the build derived it from other edges).
- `agent_type`: `automated_agent`, `text_mining_agent`, ... (Biolink's enum).
- `method` (how a match, label or derivation was made), `as_of`, and `evidence` (JSON:
  sentence, raw field or path, when available).
- `edge_id`: md5 of the kind and the edge key (src, dst, any kind-specific key columns,
  `primary_knowledge_source`, `method`), stable across builds.
- Derived edges are rows of their own, never merged into asserted ones, and list the
  `edge_id`s they rest on in `derived_from`.

Edge files keep **one row per source and method**, so the same `src -> dst` link can
appear several times: use `SELECT DISTINCT src, dst` (or group by the edge key minus
`primary_knowledge_source` and `method`) when you want one row per link, and filter on
`knowledge_level` to keep or drop derived edges.

Node sources: `reporter` (RePORTER CFDE projects and their publications,
analytics.publications), `reporter_citing` (RePORTER projects/publications behind
citing papers), `icite` / `icite_citing` (iCite records and citations), `epmc` (Europe
PMC records), `pubsearch` (Europe PMC search hits), `dataset_mentions` (dataset ids in
Europe PMC full text), `c2m2` (DCC C2M2 submissions), `4dn` (4DN portal API), `dbgap_requesters` (dbGaP
approved requesters), `metabolomics_workbench` (MW REST and mwTab), `pennsieve` (Pennsieve
Discover), `<program>_publications` (portal-curated publication lists: impc, lincs,
cfde_workbench, hubmap, kidsfirst). Postgres tables
read: {", ".join(f"`{t}`" for t in m["source_tables"])}. Staged files read (latest run of
each source, #106): {", ".join(f"`{k}` ({v})" for k, v in m.get("staged_runs", {}).items()) or "none"}.

## Loading

DuckDB reads the files directly:

```sql
CREATE VIEW paper AS SELECT * FROM '<this dir>/latest/nodes/paper.parquet';
CREATE VIEW authored AS SELECT * FROM '<this dir>/latest/edges/authored.parquet';
SELECT count(DISTINCT (src, dst)) FROM authored;
```

`cfde_atlas_etl.scripts.graph_pgq` builds a DuckPGQ property graph over `latest`.
Postgres: `uv run python -m cfde_atlas_etl.graph_build load-pg` copies `latest` into
typed tables `graph.n_<kind>` and `graph.e_<kind>` with these descriptions as column
comments.
"""
    ]
    for group in GROUPS:
        out.append(f"## {group.title()}\n")
        for kind, k in spec[group].items():
            head = f"### {kind} ({n_rows[group][kind]:,} rows)\n\n{k['description']}\n\n"
            if group == "nodes":
                head += f"id: `{k['id']}`\n\n"
            else:
                head += f"`{k['src']}` -> `{k['dst']}`; key ({', '.join(k['key'])})\n\n"
            out.append(head + table(k["columns"]))
    return "\n".join(out)


def build(database_url: str, root: Path | None = None, sql_dir: Path = SQL_DIR) -> dict[str, Any]:
    """Build, check and publish one dated graph; raise if any check fails."""
    root = root or out_root()
    started = dt.datetime.now(dt.UTC)
    final = root / dt.date.today().isoformat()
    partial = root / f".{final.name}.partial"
    shutil.rmtree(partial, ignore_errors=True)
    spec = load_spec(sql_dir)

    con = _attach(database_url)
    run_sql(con, spec, sql_dir)
    write_parquet(con, spec, partial)
    con.close()

    if errors := check(partial, spec):
        raise RuntimeError(f"graph build failed its checks ({partial}):\n" + "\n".join(errors))
    m = manifest(partial, spec, database_url, started, sql_dir)
    m["build"] = final.name
    (partial / "manifest.json").write_text(json.dumps(m, indent=2) + "\n")
    shutil.rmtree(final, ignore_errors=True)
    partial.rename(final)
    (root / "README.md").write_text(readme(spec, m))
    tmp_link = root / ".latest.tmp"
    tmp_link.unlink(missing_ok=True)
    tmp_link.symlink_to(final.name)
    tmp_link.replace(root / "latest")
    return m


VIEW_COMMENTS = {
    "nodes": "All graph nodes, one row per node: a view over the typed graph.n_<kind> tables "
    "(graph_build load-pg, docs/graph.md). props holds the kind's other columns "
    "(source, as_of, ...).",
    "edges": "All graph edges src -> dst, one row per source and method (a link several "
    "routes assert has several rows): a view over the typed graph.e_<kind> tables "
    "(graph_build load-pg, docs/graph.md). props holds the kind's other columns, provenance "
    "included (edge_id, primary_knowledge_source, knowledge_level, agent_type, method, as_of, "
    "evidence, derived_from).",
}


VIEW_COLUMNS = {
    "nodes": {
        "node_id": "Namespaced node id (pmid:..., grant:..., dataset:..., person:orcid:... or "
        "person:name:..., org:ror:... or org:...); unique across kinds.",
        "kind": "Node kind: the graph.n_<kind> table the row comes from.",
        "label": "Display name (paper or grant title, person name, org name, ...).",
        "props": "The kind's other columns as JSON; graph.n_<kind> column comments document them.",
    },
    "edges": {
        "src": "node_id of the source node (biolink:subject).",
        "dst": "node_id of the target node (biolink:object).",
        "kind": "Edge kind: the graph.e_<kind> table the row comes from.",
        "props": "The kind's other columns as JSON, provenance included (edge_id, "
        "primary_knowledge_source, knowledge_level, agent_type, method, as_of, evidence, "
        "derived_from); graph.e_<kind> column comments document them.",
    },
}


def union_views_sql(spec: dict[str, Any]) -> list[str]:
    """Postgres DDL for graph.nodes(node_id, kind, label, props) and
    graph.edges(src, dst, kind, props): UNION ALL over every kind in the spec."""
    shapes = {  # group -> (view columns, select list; {k} is the kind)
        "nodes": (
            "node_id, kind, label, props",
            "t.node_id::text, '{k}'::text, t.label::text, to_jsonb(t) - ARRAY['node_id', 'label']",
        ),
        "edges": (
            "src, dst, kind, props",
            "t.src::text, t.dst::text, '{k}'::text, to_jsonb(t) - ARRAY['src', 'dst']",
        ),
    }
    ddl = []
    for group, prefix in GROUPS.items():
        cols, select = shapes[group]
        body = " UNION ALL ".join(
            f"SELECT {select.format(k=kind)} FROM graph.{prefix}_{kind} t" for kind in spec[group]
        )
        ddl.append(f"CREATE VIEW graph.{group} ({cols}) AS {body}")
        ddl.append(f"COMMENT ON VIEW graph.{group} IS {_lit(VIEW_COMMENTS[group])}")
        ddl += [
            f"COMMENT ON COLUMN graph.{group}.{c} IS {_lit(d)}"
            for c, d in VIEW_COLUMNS[group].items()
        ]
    return ddl


def load_postgres(database_url: str, build: Path | None = None) -> dict[str, int]:
    """Replace graph.n_<kind> / graph.e_<kind> with a build's files and recreate the
    graph.nodes / graph.edges views over them, in one transaction."""
    build = (build or out_root() / "latest").resolve()
    spec = load_spec()
    con = _attach(database_url, read_only=False)
    loaded: dict[str, int] = {}
    con.execute("BEGIN")
    con.execute("CALL postgres_execute('pg', 'DROP VIEW IF EXISTS graph.edges, graph.nodes')")
    for group, prefix in GROUPS.items():
        for kind, k in spec[group].items():
            table = f"graph.{prefix}_{kind}"
            con.execute(f"DROP TABLE IF EXISTS pg.{table}")
            con.execute(
                f"CREATE TABLE pg.{table} AS SELECT * FROM '{build / group / kind}.parquet'"
            )
            ddl = [
                f"COMMENT ON TABLE {table} IS {_lit(k['description'] + f' Build {build.name}.')}"
            ]
            ddl += [f"COMMENT ON COLUMN {table}.{n} IS {_lit(d)}" for n, _, d in k["columns"]]
            if group == "nodes":
                ddl.append(f"ALTER TABLE {table} ADD PRIMARY KEY (node_id)")
            else:
                ddl.append(f"CREATE INDEX ON {table} (src)")
                ddl.append(f"CREATE INDEX ON {table} (dst)")
            con.execute("CALL postgres_execute('pg', ?)", ["; ".join(ddl)])
            loaded[f"{prefix}_{kind}"] = int(
                (con.execute(f"SELECT count(*) FROM pg.{table}").fetchone() or (0,))[0]
            )
    con.execute("CALL postgres_execute('pg', ?)", ["; ".join(union_views_sql(spec))])
    con.execute("COMMIT")
    return loaded


def _attach(database_url: str, read_only: bool = True) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("INSTALL postgres; LOAD postgres")
    mode = ", READ_ONLY" if read_only else ""
    con.execute(f"ATTACH {_lit(database_url)} AS pg (TYPE postgres{mode})")
    return con


def _lit(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("command", choices=["build", "load-pg", "check"])
    p.add_argument("dir", nargs="?", type=Path, help="build dir (default <GRAPH_OUT_DIR>/latest)")
    a = p.parse_args()
    if a.command == "check":
        errors = check(a.dir or out_root() / "latest", load_spec())
        print("\n".join(errors) or "ok")
        raise SystemExit(1 if errors else 0)
    from cfde_atlas_etl.config import get_settings  # loads .env

    url = get_settings().database_url
    if a.command == "build":
        print(json.dumps(build(url), indent=2))
    else:
        print(json.dumps(load_postgres(url, a.dir), indent=2))


if __name__ == "__main__":
    main()
