"""DCC deposit records (#118): portal keys, exRNA parsing, creators and provenance from tiny staged runs."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import duckdb
import pytest

from cfde_atlas_etl import graph_build as gb

AT = "2026-12-10T00:00:00+00:00"
HUBMAP = [
    {"uuid": "u1", "hubmap_id": "HBM1.AAAA.111", "entity_type": "Dataset", "status": "Published",
     "registered_doi": "10.35079/HBM1.AAAA.111", "creation_action": "Create Dataset Activity",
     "dbgap_study_url": "https://www.ncbi.nlm.nih.gov/projects/gap/cgi-bin/study.cgi?study_id=phs002268",
     "dbgap_sra_experiment_url": "https://www.ncbi.nlm.nih.gov/sra/SRX1",
     "contributors": [{"first_name": "Ann", "last_name": "Lee", "orcid_id": "0000-0001-2345-678x"},
                      {"first_name": "Bo", "last_name": "Kim"}]},
    {"uuid": "u2", "hubmap_id": "HBM2.BBBB.222", "entity_type": "Dataset", "status": "Published",
     "creation_action": "Central Process", "immediate_ancestor_ids": ["u1"]},
    {"uuid": "u3", "hubmap_id": "HBM3.CCCC.333", "entity_type": "Dataset", "status": "Retracted",
     "registered_doi": "10.35079/HBM3.CCCC.333", "immediate_ancestor_ids": ["u1"]},
]  # fmt: skip
SENNET = [{"uuid": "s1", "sennet_id": "SNT1", "entity_type": "Collection", "status": "Published",
           "registered_doi": "10.60586/SNT1", "datasets": [{"uuid": "s2"}]}]  # fmt: skip
DATACITE = [
    {"client_id": "psc.hubmap", "doi": "10.35079/hbm1.aaaa.111",
     "creators": [{"nameType": "Personal", "familyName": "Lee", "givenName": "Ann",
                   "nameIdentifiers": [{"nameIdentifierScheme": "ORCID",
                                        "nameIdentifier": "https://orcid.org/0000-0001-2345-678X"}]}]},
    {"client_id": "psc.hubmap", "doi": "10.35079/hbm3.cccc.333",  # retracted: not a node
     "creators": [{"nameType": "Personal", "familyName": "Lee", "givenName": "Ann"}]},
]  # fmt: skip
EXRNA = [{"AnalysisID": "EXR-X1-AN", "StudyID": "EXR-X-ST", "PI": "Louise C. Laurent",
          "Grant": "4UH3TR000906-03",
          "ExtDBRefs": "<a href=x?study_id=phs002143.v1.p1>dbGaP: phs002143.v1.p1</a><br>"
                       "<a href=y>GEO: GSE1</a><br><a href=z>SRA: prjna763810</a>",
          "Reference": "<a href=http://www.ncbi.nlm.nih.gov/pubmed/123 >123</a>"}]  # fmt: skip


@pytest.fixture
def con(
    tmp_path: Path, deposit_runs: Path, monkeypatch: pytest.MonkeyPatch
) -> duckdb.DuckDBPyConnection:
    for source, name, rows in [
        ("hubmap_entities", "entities", HUBMAP),
        ("sennet_entities", "entities", SENNET),
        ("datacite_dcc", "dois", DATACITE),
        ("exrna", "studies", EXRNA),
    ]:
        run = tmp_path / "raw" / source / "2026-12-10"
        run.mkdir(parents=True)
        (run.parent / "latest").symlink_to(run.name)
        with gzip.open(run / f"{name}.ndjson.gz", "wt") as f:
            f.writelines(json.dumps({**r, "fetched_at": AT}) + "\n" for r in rows)
    # deposit_runs: created / derived_from also read #98 / #99 rows
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    c = duckdb.connect()
    c.execute(gb._sql(gb.SQL_DIR / "_macros.sql"))
    c.execute(gb._sql(gb.SQL_DIR / "shared" / "50_deposit_records.sql"))
    # repo_ns_of() lives with the repository datasets (#114); take just the macros
    repo = (gb.SQL_DIR / "shared" / "50_repo_datasets.sql").read_text()
    c.execute(";".join(s for s in repo.split(";") if "MACRO repo_ns" in s))
    c.execute(gb._sql(gb.SQL_DIR / "shared" / "52_dcc_deposits.sql"))
    return c


def edges(c: duckdb.DuckDBPyConnection, kind: str) -> list[tuple]:
    sql = (gb.SQL_DIR / "edges" / f"{kind}.sql").read_text()
    return c.sql(f"SELECT src, dst, primary_knowledge_source FROM ({sql}) ORDER BY ALL").fetchall()


def test_portal_keys_and_provenance(con: duckdb.DuckDBPyConnection) -> None:
    # DOI when registered (lower-cased), else the portal id; retracted datasets dropped
    assert con.sql("SELECT identifier FROM portal_entity ORDER BY 1").fetchall() == [
        ("doi:10.35079/hbm1.aaaa.111",),
        ("doi:10.60586/snt1",),
        ("hubmap:HBM2.BBBB.222",),
    ]
    assert edges(con, "derived_from") == [
        ("dataset:doi:10.26275/aaaa-1111", "dataset:doi:10.26275/bbbb-2222", "dcc_api:sparc"),
        ("dataset:hubmap:HBM2.BBBB.222", "dataset:doi:10.35079/hbm1.aaaa.111", "dcc_api:hubmap"),
    ]


def test_exrna_parsing(con: duckdb.DuckDBPyConnection) -> None:
    row = con.sql("SELECT identifier, study, accessions, pmids FROM exrna_analysis").fetchone()
    assert row == (
        "exrna:EXR-X1-AN",
        "exrna:EXR-X-ST",
        ["GSE1", "PRJNA763810", "phs002143"],
        ["123"],
    )


def test_creators(con: duckdb.DuckDBPyConnection) -> None:
    assert edges(con, "created") == [
        ("person:name:kim b", "dataset:doi:10.26275/aaaa-1111", "dcc_api:sparc"),  # #99
        ("person:name:kim b", "dataset:doi:10.35079/hbm1.aaaa.111", "dcc_api:hubmap"),
        ("person:name:laurent l", "dataset:exrna:EXR-X1-AN", "dcc_api:exrna"),
        ("person:orcid:0000-0001-2345-678X", "dataset:doi:10.26275/aaaa-1111", "dcc_api:sparc"),
        ("person:orcid:0000-0001-2345-678X", "dataset:doi:10.35079/hbm1.aaaa.111", "datacite"),
        (
            "person:orcid:0000-0001-2345-678X",
            "dataset:doi:10.35079/hbm1.aaaa.111",
            "dcc_api:hubmap",
        ),
    ]
