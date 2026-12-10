"""Portal publication lists (#116): parsing, title matching, row building; no network."""

from __future__ import annotations

import json

from cfde_atlas_etl.flows import portal_publications as pp


def test_clean_pmid() -> None:
    assert pp.clean_pmid("42693487.0") == "42693487"
    assert pp.clean_pmid(41220726) == "41220726"
    assert pp.clean_pmid(None) is None
    assert pp.clean_pmid("") is None


def test_workbench_records_from_flight_data() -> None:
    rec = [{"id": "x", "pmid": "1.0", "dccs": [{"dcc": {"short_label": "Kids First"}}]}]
    flight = 'junk,{"publications":' + json.dumps(rec) + "}]"
    half = len(flight) // 2  # records span two push() chunks
    page = "".join(
        f"<script>self.__next_f.push([1,{json.dumps(part)}])</script>"
        for part in (flight[:half], flight[half:])
    )
    assert pp.workbench_records(page) == rec
    rows = pp.cfde_workbench_uses(rec, {})
    assert [(r["paper_id"], r["resource"]) for r in rows] == [("pmid:1", "kidsfirst")]


def test_pick_title_match_exact_prefers_pmid() -> None:
    hits = [
        {
            "id": "PPR1",
            "source": "PPR",
            "title": "Rare variants &amp; cleft lip.",
            "pubYear": "2025",
        },
        {"id": "9", "source": "MED", "pmid": "9", "title": "Rare Variants and Cleft Lip"},
        {"id": "8", "source": "MED", "pmid": "8", "title": "Rare variants & cleft lip"},
    ]
    best = pp.pick_title_match("Rare variants &#038; cleft lip", hits)
    assert best is not None and pp.paper_id(best) == "pmid:8"  # "and" != "&"
    assert pp.paper_id(hits[0]) == "epmc:PPR:PPR1"
    assert pp.pick_title_match("Something else", hits) is None


def test_lincs_rows_doi_fallback_and_consortium() -> None:
    recs = [
        {"id": 1, "pmId": 5, "doi": "10.1/a", "centerPub": 1, "dataAnalysis": True},
        {"id": 2, "pmId": None, "doi": "10.1/B", "centerPub": 0},
        {"id": 3, "pmId": None, "doi": "10.1/unresolved", "centerPub": 0},
    ]
    rows = pp.lincs_uses(recs, {"10.1/b": {"id": "PPR2", "source": "PPR"}})
    assert [(r["paper_id"], r["consortium"]) for r in rows] == [
        ("pmid:5", True),
        ("epmc:PPR:PPR2", False),
    ]
    assert rows[0]["evidence"]["flags"] == ["dataAnalysis"]
    assert rows[0]["primary_knowledge_source"] == "dcc_api:lincs"


def test_impc_rows_reviewed_only_to_komp2_with_komp_allele() -> None:
    recs = [
        {"pmid": "1", "status": "reviewed", "consortiumPaper": False,
         "alleles": [{"acc": "MGI:1", "alleleSymbol": "Crlf3<tm1a(KOMP)Wtsi>", "project": "KOMP"}]},
        {"pmid": "2", "status": "reviewed", "consortiumPaper": True,
         "alleles": [{"acc": "MGI:2", "alleleSymbol": "Abc<tm1a(EUCOMM)Wtsi>", "project": "EUCOMM"}]},
        {"pmid": "3", "status": "falsePositive", "alleles": []},
    ]  # fmt: skip
    rows = pp.impc_uses(recs, {})
    assert [(r["paper_id"], r["resource"], r["komp_allele"], r["consortium"]) for r in rows] == [
        ("pmid:1", "komp2", True, False),
        ("pmid:2", "komp2", False, True),
    ]
    assert rows[1]["allele_projects"] == ["EUCOMM"]
    assert rows[0]["evidence"]["status"] == "reviewed"
