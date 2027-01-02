"""PMC full-text mentions (#135): the stage's CFDE slice and judgments, and the build's
license gating and dataset filter, on tiny tables."""

from __future__ import annotations

import json
import runpy
from pathlib import Path

import duckdb
import pytest

from cfde_atlas_etl import graph_build as gb

ROOT = Path(__file__).resolve().parents[1]
COLS = "pmcid, passage_sha, passage_index, section_type, start_offset, end_offset, exact, prefix, suffix, sentence, quote_sha"


def _stage_module() -> dict:
    """scripts/stage_lake.py's globals (a script, not a package module)."""
    return runpy.run_path(str(ROOT / "scripts" / "stage_lake.py"))


def _row(pmcid: str, exact: str, sentence: str, n: int = 0) -> str:
    return f"('{pmcid}', 'sha{n}', {n}, 'METHODS', 0, {len(exact)}, '{exact}', '', '', '{sentence}', 'q')"


@pytest.fixture
def staged(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    stage = _stage_module()
    repo_run = tmp_path / "repo"
    repo_run.mkdir()
    con = duckdb.connect()
    con.execute(f"COPY (SELECT 'GSE1' accession) TO '{repo_run}/datasets.parquet' (FORMAT parquet)")
    mw_run = tmp_path / "mw"
    mw_run.mkdir()
    (mw_run / "studies.ndjson").write_text('{"study_id": "ST000001", "project_id": "PR000001"}\n')
    con.execute(f"COPY (SELECT * FROM '{mw_run}/studies.ndjson') TO '{mw_run}/studies.ndjson.gz'")
    con.execute("ATTACH ':memory:' AS lake; CREATE SCHEMA lake.pmc; CREATE SCHEMA lake.icite")
    acc = [
        ("PMC1", "geo_series", "GSE1"),  # a repo dataset: kept
        ("PMC1", "geo_series", "GSE2"),  # not a CFDE repository dataset: dropped
        ("PMC2", "mw_study", "ST000001"),  # DCC portal id: kept
        ("PMC2", "hubmap_dataset", "HBM123.ABCD.456"),
        ("PMC2", "geo_sample", "GSM1"),  # not a dataset family: dropped
        ("PMC9", "4dn_accession", "4DNES1234567"),  # portal id: also a 4DN program anchor
        ("PMC15", "mw_project", "PR150881"),  # a DoD grant number, not an MW project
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
        _row("PMC10", "IMPC", "Phenotypes were taken from the IMPC portal.", 9),
        _row(
            "PMC11",
            "Connectivity Map",
            "We queried the Connectivity Map with L1000 signatures.",
            10,
        ),
        _row(
            "PMC12", "Connectivity Map", "Drugs were ranked with the Connectivity Map (2006).", 11
        ),
        _row("PMC13", "KOMP", "KOMP mice were bred.", 12),
        _row("PMC13", "IMPC", "IMPC data.", 13),  # an umbrella name is not the program's full name
        _row("PMC14", "mousephenotype.org", "See mousephenotype.org.", 14),
        _row("PMC16", "IMPC", "Invasive micropapillary carcinoma (IMPC) of the breast.", 15),
        _row("PMC17", "Enrichr", "Pathways were tested with Enrichr.", 16),
        _row("PMC18", "Enrichr", "Peaks were called with the normR enrichR function.", 17),
        _row("PMC19", "GlyGen", "Glycans were cleaned on graphitized cartridges (GlyGen).", 18),
    ]
    con.execute(
        "CREATE TABLE nm AS SELECT * EXCLUDE (exact), exact, exact AS name FROM (VALUES "
        + ", ".join(names)
        + f") t({COLS})"
    )
    con.execute(
        "CREATE TABLE lake.pmc.documents AS SELECT * FROM (VALUES "
        "('PMC1', 11, 'd1', 't1', 'CC BY', '2026-10'), ('PMC2', NULL, NULL, 't2', 'CC BY-NC', '2026-10'),"
        "('PMC8', NULL, 'D8', 't8', 'CC BY', '2026-10'), ('PMC9', NULL, 'd9', 't9', 'CC BY', '2026-10')"
        ") t(pmcid, pmid, doi, title, license, snapshot_version)"
    )
    con.execute(
        "CREATE TABLE lake.icite.metadata AS SELECT * FROM (VALUES (11, 'd1', 2024), (18, 'd8', 2023),"
        " (19, 'd9', 2022), (20, 'd9', 2022)) t(pmid, doi, year)"
    )
    stage["build_pmc_mentions"](con, "acc", "nm", repo_run, mw_run)
    return con


def test_tool_mentions(staged: duckdb.DuckDBPyConnection) -> None:
    assert staged.sql("FROM tool_mentions").fetchall() == [("Enrichr", "PMC17", True, 1)]
    assert staged.sql("SELECT count(*) FROM papers WHERE pmcid = 'PMC17'").fetchone() == (1,)


def test_stage_keeps_the_cfde_slice(staged: duckdb.DuckDBPyConnection) -> None:
    got = staged.sql(
        "SELECT pmcid, identifier, alt_identifier FROM dataset_mentions ORDER BY 1, 2"
    ).fetchall()
    assert got == [
        ("PMC1", "geo:GSE1", None),
        ("PMC15", "mw:PR150881", None),  # portal families stay whole here; the build keeps nodes
        ("PMC2", "doi:10.35079/hbm123.abcd.456", "hubmap:HBM123.ABCD.456"),
        ("PMC2", "mw:ST000001", None),
        ("PMC9", "4dn:4DNES1234567", None),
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
        "PMC2:HBM123.ABCD.456": "unambiguous",
        "PMC2:ST000001": "unambiguous",
        "PMC9:4DNES1234567": "unambiguous",
        "PMC10:IMPC": "context",
        "PMC11:Connectivity Map": "context",
        "PMC12:Connectivity Map": "no_context",
        "PMC13:KOMP": "context",
        "PMC13:IMPC": "no_context",
        "PMC16:IMPC": "other_meaning",
        "PMC19:GlyGen": "other_meaning",
        "PMC14:mousephenotype.org": "unambiguous",
    }
    kinds = dict(staged.sql("SELECT pmcid || ':' || name, kind FROM program_mentions").fetchall())
    assert kinds["PMC8:GTEx"] == "name"
    assert kinds["PMC9:4DNES1234567"] == "accession"
    assert kinds["PMC10:IMPC"] == "umbrella_alias"
    assert kinds["PMC11:Connectivity Map"] == "umbrella_alias"
    assert kinds["PMC14:mousephenotype.org"] == "umbrella_alias"
    assert staged.sql("SELECT program FROM program_mentions WHERE pmcid = 'PMC9'").fetchall() == [
        ("4dn",)
    ]
    papers = staged.sql(
        "SELECT pmcid, pmid, year, license FROM papers"
        " WHERE pmcid IN ('PMC1', 'PMC2', 'PMC8', 'PMC9') ORDER BY 1, 2"
    ).fetchall()
    assert papers == [
        ("PMC1", 11, 2024, "CC BY"),
        ("PMC2", None, None, "CC BY-NC"),
        ("PMC8", 18, 2023, "CC BY"),  # no PMID in PMC: found by DOI (#162)
        ("PMC9", None, None, "CC BY"),  # two PMIDs share the DOI: not guessed
    ]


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
        "SELECT pmcid, dst, list_sort(names), kinds FROM pmc_program_edges() ORDER BY 1, 2"
    ).fetchall()
    # PMC3 (osteonectin), PMC6 (no context), PMC12 (the 2006 Connectivity Map), PMC15 (a DoD
    # grant number shaped like an MW project) and PMC16 (micropapillary carcinoma) give no edge;
    # portal ids are program anchors too (PMC2, PMC9)
    assert programs == [
        ("PMC10", "resource:komp2", ["IMPC"], ["umbrella_alias"]),
        ("PMC11", "resource:lincs", ["Connectivity Map"], ["umbrella_alias"]),
        ("PMC13", "resource:komp2", ["KOMP"], ["name"]),
        ("PMC14", "resource:komp2", ["mousephenotype.org"], ["umbrella_alias"]),
        ("PMC2", "resource:hubmap", ["HBM123.ABCD.456"], ["accession"]),
        ("PMC2", "resource:metabolomics", ["ST000001"], ["accession"]),
        ("PMC4", "resource:sparc", ["SPARC"], ["name"]),
        ("PMC5", "resource:hmp", ["HMP"], ["name"]),
        ("PMC7", "resource:hmp", ["HMP", "Human Microbiome Project"], ["name"]),
        ("PMC8", "resource:gtex", ["GTEx"], ["name"]),
        ("PMC9", "resource:4dn", ["4DNES1234567"], ["accession"]),
    ]


def test_program_version() -> None:
    con = duckdb.connect()
    sql = (gb.SQL_DIR / "shared" / "53_pmc_fulltext.sql").read_text()
    start = sql.index("CREATE OR REPLACE MACRO program_version")
    con.execute(sql[start : sql.index("'');", start) + 4])

    def version(program: str, sentence: str) -> str | None:
        row = con.execute("SELECT program_version(?, ?)", [program, sentence]).fetchone()
        assert row
        return row[0]

    assert version("gtex", "eQTLs from GTEx v8 were used.") == "8"
    assert version("gtex", "Genotype-Tissue Expression (GTEx) project V6P") == "6p"
    assert version("gtex", "the GTEx portal (https://gtexportal.org/home, release v7).") == "7"
    assert version("gtex", "GTEx_Analysis_2017-06-05_v8_RNASeQCv1.1.9_gene_tpm.gct") == "8"
    assert version("gtex", "samples of the version 7 release of GTEx") == "7"
    assert version("gtex", "GTEx data were tested with DESeq2 (version 1.38.3).") is None
    assert version("gtex", "GTEx samples were run through GEPIA2 (version 2)") is None
    assert version("komp2", "We used IMPC data release 17.0.") == "17.0"
    assert version("komp2", "IMPC genes were mapped to ENSEMBL release-85.") is None
    assert version("hmp", "HMP V1-V3 reads, version 8") is None
