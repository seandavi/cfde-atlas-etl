"""Files-first staging for raw source pulls (#106).

Each run of a source writes into its own dated folder; `latest` moves only when the run
finishes cleanly:

    <DATA_DIR>/raw/<source>/<YYYY-MM-DD>/<name>.ndjson.gz   records as fetched
    <DATA_DIR>/raw/<source>/<YYYY-MM-DD>/<name>.parquet     tabular extracts (optional)
    <DATA_DIR>/raw/<source>/<YYYY-MM-DD>/manifest.json      source, times, git sha, files, rows, sha256, meta
    <DATA_DIR>/raw/<source>/latest -> <YYYY-MM-DD>

Usage:

    with stage("metabolomics_workbench", meta={"endpoint": url}) as run:
        run.write_ndjson("studies", records)        # iterable of dicts
        run.write_parquet("studies", con, "SELECT ...")  # optional, any DuckDB query
    # run.path is the final folder; read it later with latest("metabolomics_workbench")

A failed run leaves `.<date>.partial` behind and does not move `latest`. A second run on the
same day replaces that day's folder.
"""

from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import os
import shutil
import subprocess
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

DEFAULT_DATA_DIR = "/data/davsean/data/cfde-atlas"
_ROOT = Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    return Path(os.environ.get("DATA_DIR") or DEFAULT_DATA_DIR)


def latest(source: str, root: Path | None = None) -> Path:
    """Folder of the newest completed run of `source` (raises if there is none)."""
    p = (root or data_dir()) / "raw" / source / "latest"
    if not p.exists():
        raise FileNotFoundError(f"no completed staging run for {source!r} at {p}")
    return p.resolve()


def previous(source: str, name: str, root: Path | None = None) -> list[dict[str, Any]]:
    """Records of `name`.ndjson.gz in the latest run of `source` ([] if none): a cache for
    flows that only re-fetch what changed."""
    try:
        path = latest(source, root) / f"{name}.ndjson.gz"
    except FileNotFoundError:
        return []
    if not path.exists():
        return []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_sha() -> str | None:
    try:
        return subprocess.run(
            ["git", "-C", str(_ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


class Run:
    def __init__(self, source: str, path: Path) -> None:
        self.source = source
        self.path = path
        self.files: dict[str, int] = {}

    def write_ndjson(self, name: str, records: Iterable[dict[str, Any]]) -> Path:
        out = self.path / f"{name}.ndjson.gz"
        n = 0
        with gzip.open(out, "wt", encoding="utf-8") as f:
            for r in records:
                f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
                n += 1
        self.files[out.name] = n
        return out

    def write_parquet(self, name: str, con: Any, query: str) -> Path:
        """Write any DuckDB query result as zstd parquet (`con` is a duckdb connection)."""
        out = self.path / f"{name}.parquet"
        con.sql(f"COPY ({query}) TO '{out}' (FORMAT parquet, COMPRESSION zstd)")
        self.files[out.name] = con.sql(f"SELECT count(*) FROM '{out}'").fetchone()[0]
        return out


@contextmanager
def stage(
    source: str, meta: dict[str, Any] | None = None, root: Path | None = None
) -> Iterator[Run]:
    base = (root or data_dir()) / "raw" / source
    base.mkdir(parents=True, exist_ok=True)
    started = dt.datetime.now(dt.UTC)
    final = base / dt.date.today().isoformat()
    partial = base / f".{final.name}.partial"
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir()
    run = Run(source, partial)
    yield run  # an exception here leaves the partial folder and skips the rest
    manifest = {
        "source": source,
        "run": final.name,
        "started_at": started.isoformat(timespec="seconds"),
        "finished_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "git_sha": _git_sha(),
        "files": {
            n: {"rows": rows, "sha256": _sha256(partial / n)}
            for n, rows in sorted(run.files.items())
        },
        "meta": meta or {},
    }
    (partial / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    shutil.rmtree(final, ignore_errors=True)
    partial.rename(final)
    run.path = final
    tmp = base / ".latest.tmp"
    tmp.unlink(missing_ok=True)
    tmp.symlink_to(final.name)
    tmp.replace(base / "latest")
