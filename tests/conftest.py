"""Shared fixtures."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

# ---- graph build: tiny staged runs of both sources (#98, #99)

AT = "2026-12-10T00:00:00+00:00"
MW_STUDIES = [
    {"study_id": "ST000001", "project_id": "PR000001", "project_title": "FatB",
     "summary": {"study_title": "FatB study"}, "funding_source": "NIH U54 AI138370",
     "publication_ids": {"dois": ["10.1/x"], "pmids": ["123"], "pmcids": []},
     "grant_ids": ["U54 AI138370", "AG006786"], "fields": {}, "header": ""},
    {"study_id": "ST000002", "project_id": None, "project_title": None,
     "summary": {"study_title": "No project"}, "funding_source": None,
     "publication_ids": {"dois": ["10.9/unknown"], "pmids": [], "pmcids": []},
     "grant_ids": [], "fields": {}, "header": ""},
]  # fmt: skip
MW_PUBS = [
    {"id_type": "pmid", "id": "123", "pmid": "123", "source": "MED", "epmc_id": "123",
     "title": "P", "pub_year": 2020},
    {"id_type": "doi", "id": "10.1/x", "pmid": "123", "source": "MED", "epmc_id": "123",
     "title": "P", "pub_year": 2020},
]  # fmt: skip
PENNSIEVE = [
    {"id": 1, "doi": "10.26275/AAAA-1111", "name": "D1", "sparc": True,
     "contributors": [{"firstName": "Ann", "lastName": "Lee", "orcid": "0000-0001-2345-678X"},
                      {"firstName": "Bo", "lastName": "Kim", "orcid": None}],
     "externalPublications": [{"doi": "10.2/Y", "relationshipType": "IsDescribedBy"},
                              {"doi": "10.26275/bbbb-2222", "relationshipType": "IsDerivedFrom"},
                              {"doi": "10.17504/protocols", "relationshipType": "IsSupplementedBy"}]},
    {"id": 2, "doi": "10.26275/cccc-3333", "name": "not SPARC", "sparc": False,
     "contributors": [], "externalPublications": []},
]  # fmt: skip
PN_PUBS = [
    {"id_type": "doi", "id": "10.2/y", "pmid": None, "source": "PPR", "epmc_id": "PPR9",
     "title": "Q", "pub_year": 2024}
]  # fmt: skip


@pytest.fixture
def deposit_runs(tmp_path: Path) -> Path:
    """Tiny latest runs of metabolomics_workbench and pennsieve under tmp_path/raw (#98, #99);
    returns tmp_path, the DATA_DIR."""
    root = tmp_path
    for source, files in {
        "metabolomics_workbench": {"studies": MW_STUDIES, "publications": MW_PUBS},
        "pennsieve": {"datasets": PENNSIEVE, "publications": PN_PUBS},
    }.items():
        run = root / "raw" / source / "2026-12-10"
        run.mkdir(parents=True)
        (run.parent / "latest").symlink_to(run.name)
        (run / "manifest.json").write_text(json.dumps({"source": source, "finished_at": AT}))
        for name, rows in files.items():
            with gzip.open(run / f"{name}.ndjson.gz", "wt") as f:
                f.writelines(json.dumps(r) + "\n" for r in rows)
    return root
