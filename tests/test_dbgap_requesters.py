"""dbGaP approved requesters (#115): TSV parsing and the ROR query string."""

from cfde_atlas_etl.flows.dbgap_requesters import parse_tsv, ror_query

HEAD = (
    "Requestor\tAffiliation\tProject\tDate of approval\tRequest status\t"
    "Public Research Use Statement\tTechnical Research Use Statement\n"
)


def test_parse_tsv_junk_prefix_trailing_tab_and_quotes() -> None:
    text = (
        "Cloud Service AdministratorData steward"
        + HEAD
        + '\'t Hoen, Peter-Bram \tLEIDEN UMC\tCo-expression "networks"\tJul12, 2017\tclosed\tpub\ttech\t\n'
        + "\n"
    )
    assert parse_tsv(text) == [
        {
            "Requestor": "'t Hoen, Peter-Bram",
            "Affiliation": "LEIDEN UMC",
            "Project": 'Co-expression "networks"',
            "Date of approval": "Jul12, 2017",
            "Request status": "closed",
            "Public Research Use Statement": "pub",
            "Technical Research Use Statement": "tech",
        }
    ]
    assert parse_tsv("study_not_found") == []


def test_ror_query_expands_nih_abbreviations() -> None:
    assert (
        ror_query("UNIV OF ARKANSAS FOR MED SCIS") == "UNIVERSITY OF ARKANSAS FOR MEDICAL SCIENCES"
    )
    assert ror_query("TEXAS A&amp;M UNIVERSITY") == "TEXAS A&M UNIVERSITY"
    assert ror_query("MEDICAL COLLEGE") == "MEDICAL COLLEGE"
