"""Tests for ROR affiliation-match summarizing (#89)."""

from __future__ import annotations

from cfde_atlas_etl.sources.ror import summarize

ORG = {
    "id": "https://ror.org/051m4vc48",
    "names": [
        {"value": "App State", "types": ["acronym"]},
        {"value": "Appalachian State University", "types": ["ror_display", "label"]},
    ],
    "locations": [{"geonames_details": {"country_name": "United States"}}],
}


def test_summarize_chosen() -> None:
    row = summarize(
        "Dept Biology, Appalachian State University",
        {"items": [{"chosen": True, "score": 1.0, "organization": ORG}]},
    )
    assert row["chosen"] is True
    assert row["ror_id"] == "https://ror.org/051m4vc48"
    assert row["ror_name"] == "Appalachian State University"
    assert row["country"] == "United States"


def test_summarize_unchosen_keeps_top_candidate() -> None:
    row = summarize("somewhere", {"items": [{"chosen": False, "score": 0.7, "organization": ORG}]})
    assert row["chosen"] is False
    assert row["ror_id"] is None and row["ror_name"] is None
    assert row["top_ror_id"] == "https://ror.org/051m4vc48"
    assert row["top_score"] == 0.7


def test_summarize_empty() -> None:
    row = summarize("x", {"items": []})
    assert row["chosen"] is False and row["top_ror_id"] is None
