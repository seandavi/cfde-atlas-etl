"""Build the CFDE graph as parquet files, check them, and load them into databases.

DuckDB reads Postgres (raw.* / analytics.*, attached read-only) and runs the SQL under
sql/graph_build/ in a fixed order: _macros.sql, shared/*.sql (sorted), then one file per
node kind and per edge kind in spec.yaml order. Each kind lands as one parquet file:

    <GRAPH_OUT_DIR>/<YYYY-MM-DD>/nodes/<kind>.parquet
    <GRAPH_OUT_DIR>/<YYYY-MM-DD>/edges/<kind>.parquet
    <GRAPH_OUT_DIR>/<YYYY-MM-DD>/manifest.json
    <GRAPH_OUT_DIR>/README.md                       (rewritten every build)
    <GRAPH_OUT_DIR>/latest -> <YYYY-MM-DD>          (moved only after the checks pass)

    uv run python -m cfde_atlas_etl.graph_build build      # build + check
    uv run python -m cfde_atlas_etl.graph_build load-pg    # latest -> graph.n_<kind>, graph.e_<kind>
    uv run python -m cfde_atlas_etl.graph_build parity     # latest vs graph.nodes / graph.edges
    uv run python -m cfde_atlas_etl.graph_build check [DIR]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import duckdb
import yaml

ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = ROOT / "sql" / "graph_build"
DEFAULT_OUT_DIR = "/data/davsean/data/cfde-graph"
GROUPS = {"nodes": "n", "edges": "e"}


def out_root() -> Path:
    return Path(os.environ.get("GRAPH_OUT_DIR") or DEFAULT_OUT_DIR)


def load_spec(sql_dir: Path = SQL_DIR) -> dict[str, Any]:
    """spec.yaml with each kind's full column list ([name, type, description]) and key."""
    raw = yaml.safe_load((sql_dir / "spec.yaml").read_text())
    c = raw["common"]
    spec: dict[str, Any] = {"nodes": {}, "edges": {}}
    for kind, k in raw["nodes"].items():
        cols = c["node_columns"] + k["columns"] + c["node_provenance"]
        spec["nodes"][kind] = {**k, "columns": cols, "key": ["node_id"]}
    for kind, k in raw["edges"].items():
        cols = c["edge_columns"] + k["columns"] + c["edge_provenance"]
        spec["edges"][kind] = {**k, "columns": cols, "key": k.get("key", ["src", "dst", "source"])}
    for group in GROUPS:
        for kind, k in spec[group].items():
            if bad := [c for c in k["columns"] if len(c) != 3]:
                raise ValueError(
                    f"spec {group}/{kind}: columns must be [name, type, description]: {bad}"
                )
    return spec


def run_sql(
    con: duckdb.DuckDBPyConnection, spec: dict[str, Any], sql_dir: Path = SQL_DIR
) -> list[str]:
    """Run the build SQL in order into tables n_<kind> / e_<kind>; return the files run."""
    files = [sql_dir / "_macros.sql", *sorted((sql_dir / "shared").glob("*.sql"))]
    for path in files:
        con.execute(path.read_text())
    for group, prefix in GROUPS.items():
        for kind, k in spec[group].items():
            path = sql_dir / group / f"{kind}.sql"
            con.execute(f"CREATE OR REPLACE TABLE {prefix}_{kind} AS {path.read_text()}")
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

Every build is checked before `latest` moves: columns and types match the spec below,
node ids are unique (within and across kinds), edge keys are unique, and every edge
endpoint exists as a node of the declared kind.

## IDs and provenance

`node_id` is a namespaced string, so ids never collide across kinds. Edges point at node
ids through `src` and `dst`. Every node carries `source` (list of sources it was seen
in) and `as_of` (latest `fetched_at` of those rows). Edge files keep **one row per
source** (`source` is a single value), so the same `src -> dst` link can appear once
per source: use `SELECT DISTINCT src, dst` (or group by the edge key minus `source`)
when you want one row per link. Some edges also carry `method` (how a match or label
was made).

Sources: `reporter` (RePORTER CFDE projects and their publications,
analytics.publications), `reporter_citing` (RePORTER projects/publications behind
citing papers), `icite` / `icite_citing` (iCite records and citations), `epmc` (Europe
PMC records), `pubsearch` (Europe PMC search hits), `dataset_mentions` (dataset ids in
Europe PMC full text), `c2m2` (DCC C2M2 submissions). Postgres tables read:
{", ".join(f"`{t}`" for t in m["source_tables"])}.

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


def load_postgres(database_url: str, build: Path | None = None) -> dict[str, int]:
    """Replace graph.n_<kind> / graph.e_<kind> with a build's files, in one transaction."""
    build = (build or out_root() / "latest").resolve()
    spec = load_spec()
    con = _attach(database_url, read_only=False)
    loaded: dict[str, int] = {}
    con.execute("BEGIN")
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


def parity(database_url: str, build: Path | None = None) -> list[dict[str, Any]]:
    """Per-kind counts: files (rows, distinct links) vs graph.nodes / graph.edges."""
    build = (build or out_root() / "latest").resolve()
    spec = load_spec()
    con = _attach(database_url)
    pg = dict(
        con.execute(
            "SELECT * FROM postgres_query('pg', $$SELECT 'nodes:' || kind, count(*) FROM graph.nodes "
            "GROUP BY 1 UNION ALL SELECT 'edges:' || kind, count(*) FROM graph.edges GROUP BY 1$$)"
        ).fetchall()
    )
    rows = []
    for group in GROUPS:
        for kind, k in spec[group].items():
            link = ", ".join(c for c in k["key"] if c != "source")
            n, links = con.execute(
                f"SELECT count(*), count(DISTINCT ({link})) FROM '{build / group / kind}.parquet'"
            ).fetchone() or (0, 0)
            p = int(pg.get(f"{group}:{kind}", 0))
            rows.append(
                {"kind": f"{group}/{kind}", "rows": n, "links": links, "pg": p, "diff": links - p}
            )
    return rows


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("command", choices=["build", "load-pg", "parity", "check"])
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
    elif a.command == "load-pg":
        print(json.dumps(load_postgres(url, a.dir), indent=2))
    else:
        for r in parity(url, a.dir):
            print(
                f"{r['kind']:22} rows={r['rows']:>8} links={r['links']:>8} pg={r['pg']:>8} "
                f"diff={r['diff']:>+6}"
            )


if __name__ == "__main__":
    main()
