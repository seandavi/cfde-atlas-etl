"""Tests for ROR affiliation matching: summarizing (#89), query and name guard (#127)."""

from __future__ import annotations

from cfde_atlas_etl.sources.ror import ror_query, shares_name, summarize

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


def test_ror_query_expands_nih_abbreviations() -> None:
    assert (
        ror_query("UNIV OF ARKANSAS FOR MED SCIS") == "UNIVERSITY OF ARKANSAS FOR MEDICAL SCIENCES"
    )
    assert ror_query("TEXAS A&amp;M UNIVERSITY") == "TEXAS A&M UNIVERSITY"
    assert ror_query("MEDICAL COLLEGE") == "MEDICAL COLLEGE"
    assert (
        ror_query("Univ. of Colorado, Lab of Med") == "Univ. of Colorado, Lab of Med"
    )  # mixed case


def test_shares_name_guard() -> None:
    college_station = ["College Station Medical Center", "The Med"]
    assert not shares_name(
        "CALIFORNIA PACIFIC MED CTR RES INSTITUTE, SAN FRANCISCO", college_station
    )
    assert not shares_name("Medical College of Wisconsin, Milwaukee, WI", college_station)
    assert not shares_name(
        "MODERNA THERAPEUTICS, INC.", ["NA Therapeutics", "NA Vaccine Institute"]
    )
    assert not shares_name("PURDUE UNIVERSITY", ["Hue University", "Hue University of Education"])
    assert shares_name(
        "Princess Margaret Cancer Centre, University Health Network, Toronto",
        ["University Health Network", "UHN"],
    )  # generic-only name, whole
    assert shares_name("HUDSON-ALPHA INSTITUTE FOR BIOTECHNOLOGY", ["HudsonAlpha Institute"])
    assert shares_name(
        "Medical University of Bialystok, Poland", ["Medical University of Białystok"]
    )
    assert shares_name("Element Biosciences, San Diego", ["Elements Biosciences"])


def test_summarize_rejects_guard_failure() -> None:
    row = summarize(
        "Purdue University",
        {"items": [{"chosen": True, "score": 1.0, "organization": ORG}]},
    )
    assert row["chosen"] is False and row["rejected"] == "no_shared_name"
    assert row["ror_id"] is None and row["top_ror_id"] == "https://ror.org/051m4vc48"
