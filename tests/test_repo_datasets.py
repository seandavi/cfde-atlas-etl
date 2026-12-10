"""Repository datasets (#114): ids, seed filtering and program routes from a tiny staged run."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from cfde_atlas_etl import graph_build as gb


@pytest.fixture
def con(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> duckdb.DuckDBPyConnection:
    run = tmp_path / "raw" / "repo_datasets" / "2026-12-10"
    run.mkdir(parents=True)
    (run.parent / "latest").symlink_to(run.name)
    (run / "manifest.json").write_text(json.dumps({"finished_at": "2026-12-10T00:00:00+00:00"}))
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    c = duckdb.connect()
    tables = {
        "datasets": "SELECT * FROM (VALUES ('phs000424', 'dbgap_study', 'dbGaP', 'GTEx', true),"
        " ('GSE1', 'geo_series', 'GEO', 'a series', true),"
        " ('PRJNA9', 'bioproject', 'BioProject', 'its project', false))"
        " t(accession, accession_type, repository, title, in_seed)",
        "seed": "SELECT * FROM (VALUES"
        " ('GTEx', 'dbGaP', 'phs000424', 'dbgap_study', 'r4_dbgap_name', 'name', 1, false),"
        " ('GTEx', 'dbGaP', 'phs000424', 'dbgap_study', 'r1_c2m2', 'c2m2', 1, false),"
        " ('exRNA', 'GEO', 'GSE1', 'geo_series', 'r2_link', 'pmid 1', 1, false),"
        " ('exRNA', 'GEO', 'GSE1', 'geo_series', 'r3_name', 'name', 2, false),"  # tier 2
        " ('GEO-DCC (not a program)', 'GEO', 'GSE1', 'geo_series', 'r1_c2m2', 'x', 1, true))"
        " t(program, repository, accession, accession_type, route, evidence, tier, excluded)",
        "programs": "SELECT * FROM (VALUES ('GTEx', 'gtex'), ('exRNA', 'exrna')) t(program, slug)",
        "links": "SELECT * FROM (VALUES (11, NULL, 'GSE1', 'repo_link', 'geo_series'))"
        " t(pmid, pmcid, accession, route, detail)",
    }
    for name, sql in tables.items():
        c.execute(f"COPY ({sql}) TO '{run / name}.parquet' (FORMAT parquet)")
    c.execute(gb._sql(gb.SQL_DIR / "shared" / "50_repo_datasets.sql"))
    return c


def test_ids_routes_and_levels(con: duckdb.DuckDBPyConnection) -> None:
    ids = con.sql("SELECT node_id, identifier FROM repo_datasets ORDER BY 1").fetchall()
    assert ids == [
        ("dataset:bioproject:PRJNA9", "bioproject:PRJNA9"),
        ("dataset:dbgap:phs000424", "dbgap:phs000424"),
        ("dataset:geo:GSE1", "geo:GSE1"),
    ]
    assert con.sql("SELECT repo_ns_of('SRP1'), repo_ns_of('PRJEB2')").fetchone() == (
        "sra",
        "bioproject",
    )
    rows = con.sql(
        "SELECT src, dst, method, primary_knowledge_source, knowledge_level FROM ("
        + (gb.SQL_DIR / "edges" / "attributed_to.sql").read_text()
        + ") ORDER BY 1, 3"
    ).fetchall()
    # tier 2 and excluded seed rows (GEO DCC) are not attributions
    assert rows == [
        (
            "dataset:dbgap:phs000424",
            "resource:gtex",
            "r1_c2m2",
            "cfde:c2m2:gtex",
            "knowledge_assertion",
        ),
        (
            "dataset:dbgap:phs000424",
            "resource:gtex",
            "r4_dbgap_name",
            "cfde-atlas:repo_datasets",
            "prediction",
        ),
        ("dataset:geo:GSE1", "resource:exrna", "r2_link", "cfde-atlas:repo_datasets", "prediction"),
    ]
    assert con.sql("SELECT src, dst FROM repo_links").fetchall() == [
        ("pmid:11", "dataset:geo:GSE1")
    ]
