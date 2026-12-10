"""mwTab header parsing and publication / grant id extraction (#98)."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from cfde_atlas_etl import graph_build as gb
from cfde_atlas_etl.sources.metabolomics_workbench import extract_ids, parse_header

HEADER = """#METABOLOMICS WORKBENCH x_mwtab.txt DATATRACK_ID:33 STUDY_ID:ST000001 ANALYSIS_ID:AN000001 PROJECT_ID:PR000001
VERSION             \t1
#PROJECT
PR:PROJECT_TITLE                 \tFatB Gene
PR:PROJECT_TITLE                 \tProject
PR:INSTITUTE                     \tUniversity of California, Davis
PR:PHONE                         \t-
PR:FUNDING_SOURCE                \tNIH U54 AI138370 and 5R01CA222005-05; also AG006786
PR:PUBLICATIONS                  \tdoi:10.1101/2025.04.09.647247. See http://www.ncbi.nlm.nih.gov/pubmed/18269577 (PubMed)
#STUDY
ST:PUBLICATIONS                  \tPMID: 31481869, PMC6449243, data at doi:10.21228/M8159B
"""


def test_parse_header() -> None:
    h = parse_header(HEADER + "#SUBJECT\nSU:SUBJECT_TYPE\tPlant\n")
    assert h["STUDY_ID"] == "ST000001" and h["PROJECT_ID"] == "PR000001"
    assert h["PR:PROJECT_TITLE"] == "FatB Gene Project"  # wrapped lines joined
    assert "PR:PHONE" not in h  # "-" is no value
    assert "SU:SUBJECT_TYPE" not in h  # stops at #SUBJECT
    assert "VERSION" not in h


def test_extract_ids() -> None:
    h = parse_header(HEADER)
    ids = extract_ids(f"{h['PR:PUBLICATIONS']} {h['ST:PUBLICATIONS']}")
    # trailing "." dropped; Metabolomics Workbench's own 10.21228 DOI left out
    assert ids["dois"] == ["10.1101/2025.04.09.647247"]
    assert ids["pmids"] == ["18269577", "31481869"]
    assert ids["pmcids"] == ["PMC6449243"]
    # awards need an activity code; bare "AG006786" is not taken
    assert extract_ids(h["PR:FUNDING_SOURCE"])["grants"] == ["5R01CA222005", "U54 AI138370"]
    assert extract_ids(None) == {"dois": [], "pmids": [], "pmcids": [], "grants": []}


def test_deposit_records_sql(deposit_runs: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_DIR", str(deposit_runs))
    c = duckdb.connect()
    c.execute(gb._sql(gb.SQL_DIR / "_macros.sql"))
    c.execute(gb._sql(gb.SQL_DIR / "shared" / "50_deposit_records.sql"))
    # the PMID and the DOI name the same paper: one pair; unknown DOIs are left out
    assert c.sql(
        "SELECT paper_id, identifier, pks, method FROM deposit_records ORDER BY ALL"
    ).fetchall() == [
        ("epmc:PPR:PPR9", "doi:10.26275/aaaa-1111", "dcc_api:sparc", "doi-epmc"),
        ("pmid:123", "mw:ST000001", "dcc_api:metabolomics", "doi-epmc"),
        ("pmid:123", "mw:ST000001", "dcc_api:metabolomics", None),
    ]
    assert c.sql("SELECT person, position FROM sparc_contributors ORDER BY 2").fetchall() == [
        ("person:orcid:0000-0001-2345-678X", 1),
        ("person:name:kim b", 2),
    ]
    assert c.sql("SELECT * EXCLUDE (as_of) FROM sparc_derived_from").fetchall() == [
        ("doi:10.26275/aaaa-1111", "doi:10.26275/bbbb-2222")
    ]
    # bare "AG006786" has no activity code
    assert c.sql("SELECT identifier, core FROM mw_study_grants").fetchall() == [
        ("mw:ST000001", "U54AI138370")
    ]
