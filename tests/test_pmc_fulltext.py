"""PMC full-text mentions (#135): the stage's CFDE slice and judgments, and the build's
license gating and dataset filter, on tiny tables."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import duckdb
import pytest

from cfde_atlas_etl import graph_build as gb

ROOT = Path(__file__).resolve().parents[1]
COLS = "pmcid, passage_sha, passage_index, section_type, start_offset, end_offset, exact, prefix, suffix, sentence, quote_sha"


def _stage_module():
    spec = importlib.util.spec_from_file_location("stage_lake", ROOT / "scripts" / "stage_lake.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(mod)
    return mod


def _row(pmcid: str, exact: str, sentence: str, n: int = 0) -> str:
    return f"('{pmcid}', 'sha{n}', {n}, 'METHODS', 0, {len(exact)}, '{exact}', '', '', '{sentence}', 'q')"


@pytest.fixture
def staged(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    stage = _stage_module()
    repo_run = tmp_path / "repo"
    repo_run.mkdir()
    con = duckdb.connect()
    con.execute(f"COPY (SELECT 'GSE1' accession) TO '{repo_run}/datasets.parquet' (FORMAT parquet)")
    con.execute("ATTACH ':memory:' AS lake; CREATE SCHEMA lake.pmc; CREATE SCHEMA lake.icite")
    acc = [
        ("PMC1", "geo_series", "GSE1"),  # a repo dataset: kept
        ("PMC1", "geo_series", "GSE2"),  # not a CFDE repository dataset: dropped
        ("PMC2", "mw_study", "ST000001"),  # DCC portal id: kept
        ("PMC2", "hubmap_dataset", "HBM123.ABCD.456"),
        ("PMC2", "geo_sample", "GSM1"),  # not a dataset family: dropped
    ]
    con.execute(
        "CREATE TABLE acc AS SELECT * FROM (VALUES "
        + ", ".join(
            f"('{p}', '{t}', '{a}', 'sha{i}', {i}, 'METHODS', 0, 1, '{a}', '', '', 's', 'q')"
            for i, (p, t, a) in enumerate(acc)
        )
        + f") t(pmcid, accession_type, accession, {COLS.replace('pmcid, ', '')})"
    )
    names = [
        _row("PMC3", "SPARC", "SPARC (osteonectin) is a matricellular protein.", 1),
        _row("PMC4", "SPARC", "Data are on the SPARC Portal via Pennsieve.", 2),
        _row("PMC5", "HMP", "We used HMP stool samples.", 3),
        _row("PMC6", "HMP", "HMP levels were measured.", 4),
        _row("PMC7", "HMP", "HMP levels rose.", 5),
        _row("PMC7", "Human Microbiome Project", "From the Human Microbiome Project.", 6),
        _row("PMC8", "GTEx", "GTEx v8.", 7),
        _row("PMC8", "KEGG", "KEGG pathways.", 8),  # not a CFDE program name
    ]
    con.execute(
        "CREATE TABLE nm AS SELECT * EXCLUDE (exact), exact, exact AS name FROM (VALUES "
        + ", ".join(names)
        + f") t({COLS})"
    )
    con.execute(
        "CREATE TABLE lake.pmc.documents AS SELECT * FROM (VALUES "
        "('PMC1', 11, 'd1', 't1', 'CC BY', '2026-10'), ('PMC2', NULL, NULL, 't2', 'CC BY-NC', '2026-10')"
        ") t(pmcid, pmid, doi, title, license, snapshot_version)"
    )
    con.execute("CREATE TABLE lake.icite.metadata AS SELECT 11 pmid, 2024 AS year")
    stage.build_pmc_mentions(con, "acc", "nm", repo_run)
    return con


def test_stage_keeps_the_cfde_slice(staged: duckdb.DuckDBPyConnection) -> None:
    got = staged.sql(
        "SELECT pmcid, identifier, alt_identifier FROM dataset_mentions ORDER BY 1, 2"
    ).fetchall()
    assert got == [
        ("PMC1", "geo:GSE1", None),
        ("PMC2", "doi:10.35079/hbm123.abcd.456", "hubmap:HBM123.ABCD.456"),
        ("PMC2", "mw:ST000001", None),
    ]
    judged = dict(
        staged.sql("SELECT pmcid || ':' || name, judgment FROM program_mentions").fetchall()
    )
    assert judged == {
        "PMC3:SPARC": "other_meaning",
        "PMC4:SPARC": "context",
        "PMC5:HMP": "context",
        "PMC6:HMP": "no_context",
        "PMC7:HMP": "full_name_in_paper",
        "PMC7:Human Microbiome Project": "unambiguous",
        "PMC8:GTEx": "unambiguous",
    }
    papers = staged.sql(
        "SELECT pmcid, pmid, year, license FROM papers WHERE pmcid IN ('PMC1', 'PMC2') ORDER BY 1, 2"
    ).fetchall()
    assert papers == [("PMC1", 11, 2024, "CC BY"), ("PMC2", None, None, "CC BY-NC")]


def test_build_gates_text_by_license_and_keeps_known_datasets(
    staged: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = tmp_path / "raw" / "pmc_fulltext_mentions" / "2026-12-10"
    run.mkdir(parents=True)
    (run.parent / "latest").symlink_to(run.name)
    (run / "manifest.json").write_text(json.dumps({"finished_at": "2026-12-10T00:00:00+00:00"}))
    for t in ("dataset_mentions", "program_mentions", "papers"):
        staged.execute(f"COPY {t} TO '{run / t}.parquet' (FORMAT parquet)")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    con = duckdb.connect()
    con.execute(gb._sql(gb.SQL_DIR / "shared" / "53_pmc_fulltext.sql"))
    # mw:ST000001 and the HuBMAP portal-id form are dataset nodes; geo:GSE1 is not in this graph
    con.execute(
        "CREATE TABLE n_dataset AS SELECT * FROM (VALUES ('dataset:mw:ST000001'),"
        " ('dataset:hubmap:HBM123.ABCD.456')) t(node_id)"
    )
    edges = con.sql(
        "SELECT src, dst, n_mentions, anchors[1].exact, anchors[1].quote_sha"
        " FROM pmc_dataset_edges() ORDER BY dst"
    ).fetchall()
    # PMC2 has no PMID and a CC BY-NC license: epmc paper id, anchors without text
    assert edges == [
        ("epmc:PMC:PMC2", "dataset:hubmap:HBM123.ABCD.456", 1, None, "q"),
        ("epmc:PMC:PMC2", "dataset:mw:ST000001", 1, None, "q"),
    ]
    programs = con.sql(
        "SELECT dst, list_sort(names) FROM pmc_program_edges() ORDER BY 1, 2"
    ).fetchall()
    # PMC3 (osteonectin) and PMC6 (no context) give no edge
    assert programs == [
        ("resource:gtex", ["GTEx"]),
        ("resource:hmp", ["HMP"]),
        ("resource:hmp", ["HMP", "Human Microbiome Project"]),
        ("resource:sparc", ["SPARC"]),
    ]
