"""Pure functions behind flows.program_users (#95): queries, text matching, labels, grants."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cfde_atlas_etl.flows.program_users import (
    fulltext_selection,
    reporter_link_row,
    team_grant_rows,
)
from cfde_atlas_etl.program_users.grants import (
    UNSPECIFIED,
    core_project,
    mechanism_class,
    paper_id,
    parse_nih_grant,
    record_grants,
)
from cfde_atlas_etl.program_users.label import (
    Mention,
    find_mentions,
    label_v1,
    mentions_in_sections,
    sentence_cue,
)
from cfde_atlas_etl.program_users.lake import load_passages, sections_from_passages
from cfde_atlas_etl.program_users.programs import Program, load_programs, term_pattern

PROGRAMS = {p.id: p for p in load_programs()}


def jats(methods: str, intro: str = "", refs: str = "") -> str:
    return f"""<article><front><article-meta><title-group><article-title>T</article-title>
    </title-group></article-meta></front><body>
    <sec><title>Introduction</title><p>{intro}</p></sec>
    <sec><title>Methods</title><p>{methods}</p></sec></body>
    <back><ref-list><ref>{refs}</ref></ref-list></back></article>"""


# ---------------------------------------------------------------- programs.yaml


def test_programs_yaml_has_the_benchmark_17() -> None:
    assert len(PROGRAMS) == 17
    assert PROGRAMS["gtex"].fulltext_sample == 400
    assert PROGRAMS["gtex"].fulltext == "nih_funded"


def test_rendered_query_methods_window_no_preprints() -> None:
    assert PROGRAMS["motrpac"].rendered_queries() == [
        '(METHODS:("MoTrPAC" OR "Molecular Transducers of Physical Activity") '
        "AND (FIRST_PDATE:[2023 TO 2026])) NOT SRC:PPR"
    ]


def test_rendered_query_and_not_groups() -> None:
    lincs = PROGRAMS["lincs"].rendered_queries()[0]
    assert 'NOT METHODS:("GROMACS" OR "molecular dynamics"' in lincs
    idg = PROGRAMS["idg"].rendered_queries()[1]
    assert idg.startswith('(METHODS:("Pharos") AND METHODS:("druggable" OR "Tdark"')


def test_term_pattern_acronyms_are_case_sensitive() -> None:
    assert term_pattern("GTEx") == r"\bGTEx\b"
    assert term_pattern("Kids First").startswith("(?i)")
    assert term_pattern("sparc.science") == r"(?i)\bsparc\.science\b"


def test_names_program_respects_other_meanings() -> None:
    lincs = PROGRAMS["lincs"]
    assert lincs.names_program("Signatures were downloaded from LINCS L1000.")
    assert not lincs.names_program("Bond lengths were constrained with LINCS in GROMACS.")
    assert not PROGRAMS["gtex"].names_program("gtex in lower case is not the acronym")
    sparc = PROGRAMS["sparc"]
    assert sparc.names_program("Data were obtained from the SPARC Portal.")
    assert not sparc.names_program("SPARC expression (osteonectin) was measured.")


# ---------------------------------------------------------------- labels


def test_sentence_cue() -> None:
    assert sentence_cue("Expression data were downloaded from the GTEx portal.") == "use"
    assert sentence_cue("Raw data have been deposited in the Metabolomics Workbench.") == "deposit"
    assert sentence_cue("We used HuBMAP data and deposited ours in HuBMAP.") == "mixed"
    assert sentence_cue("Our results are consistent with GTEx.") == "cite"
    assert sentence_cue("GTEx v8.") == "none"
    assert sentence_cue("Future work could integrate SMaHT datasets.") == "cite"


def test_find_mentions_skips_references_and_orders_sections() -> None:
    xml = jats(
        "We used GTEx v8 expression data.",
        intro="GTEx is a large resource.",
        refs="The GTEx Consortium. Science 2020.",
    )
    found = find_mentions(xml, PROGRAMS["gtex"])
    assert [m.section for m in found] == ["Methods", "Introduction"]
    assert found[0].cue == "use"


def test_label_rules_in_order() -> None:
    use = Mention("Methods", "We used GTEx data.", "use")
    dep = Mention("Methods", "Data were deposited in HuBMAP.", "deposit")
    plain = Mention("Methods", "GTEx v8.", "none")
    intro = Mention("Introduction", "GTEx is big.", "none")
    cite = Mention("Discussion", "Consistent with GTEx.", "cite")

    team = label_v1([use], team_grants=["U01HG007593"])
    assert team.label == "program_team" and "team_grant" in team.cues
    assert label_v1(None).label == "unclear" and label_v1(None).cues == ["no_fulltext"]
    assert label_v1(None, missing="not_sampled").cues == ["not_sampled"]
    assert label_v1([]).cues == ["no_text_match"]
    assert label_v1([dep, use]).label == "uses"
    assert label_v1([dep, use]).sentence == use.sentence
    assert label_v1([dep]).label == "deposit"
    assert label_v1([intro], dataset_mentions_deposit=True).label == "deposit"
    methods_only = label_v1([intro, plain])
    assert methods_only.label == "uses" and "methods_mention" in methods_only.cues
    assert label_v1([intro, cite]).label == "cites_only"


# ---------------------------------------------------------------- grants


def test_mechanism_class() -> None:
    assert [mechanism_class(c) for c in ("R01", "U01", "P01", "DP2", "R35", "R00")] == [
        "research"
    ] * 6
    assert [mechanism_class(c) for c in ("P30", "U54", "UL1", "S10", "U24", "P50")] == [
        "center"
    ] * 6
    assert [mechanism_class(c) for c in ("T32", "F31", "K99", "R25")] == ["training"] * 4
    assert [mechanism_class(c) for c in ("OT2", "R13", "X01", None)] == ["other"] * 4
    # CTSA hubs moved from UL1 to UM1 (NCATS) in 2023.
    assert mechanism_class("UM1", "TR") == "center"
    assert mechanism_class("UM1", "AI") == "research"


def test_core_project_matches_graph_core_project() -> None:
    assert core_project("R01 HG012345-02") == ("R01HG012345", "R01", "HG")
    assert core_project("3R01HG012345-02S1") == ("R01HG012345", "R01", "HG")
    assert core_project("5U01AG009740-37") == ("U01AG009740", "U01", "AG")
    assert core_project("NIH P30CA16672") == ("P30CA016672", "P30", "CA")
    assert core_project("HHSN268201000029C") is None


def test_parse_nih_grant() -> None:
    g = parse_nih_grant("R01 GM123456", "NIGMS NIH HHS")
    assert g is not None
    assert (g.grant_key, g.ic, g.mechanism_class) == ("R01GM123456", "NIGMS", "research")
    # RM is the Common Fund's Roadmap code -> OD.
    rm = parse_nih_grant("U54RM123456", None)
    assert rm is not None and rm.ic == "OD"
    intramural = parse_nih_grant("ZIA HG000001", "Intramural NIH HHS")
    assert intramural is not None and intramural.ic == "Intramural"
    # Unparseable number: institute from the agency string.
    contract = parse_nih_grant("HHSN268201000029C", "NHLBI NIH HHS")
    assert contract is not None
    assert (contract.grant_key, contract.ic, contract.mechanism_class) == (
        "nih:HHSN268201000029C",
        "NHLBI",
        "other",
    )
    bare = parse_nih_grant(None, "NIH HHS")
    assert bare is not None and bare.ic == UNSPECIFIED
    # Another HHS agency with an NIH-looking number, and non-NIH funders, are not NIH.
    assert parse_nih_grant("U01CE002345", "CDC HHS") is None
    assert parse_nih_grant("MR/123", "Medical Research Council") is None


def test_record_grants_dedupes_and_paper_id() -> None:
    record: dict[str, Any] = {
        "id": "38000000",
        "source": "MED",
        "pmid": "38000000",
        "grantsList": {
            "grant": [
                {"grantId": "R01 CA123456", "agency": "NCI NIH HHS"},
                {"grantId": "R01CA123456-03", "agency": "NCI NIH HHS"},
                {"grantId": "ERC-123", "agency": "European Research Council"},
            ]
        },
    }
    grants = record_grants(record)
    assert [g.grant_key for g, _, _ in grants] == ["R01CA123456"]
    assert paper_id(record) == "pmid:38000000"
    assert paper_id({"id": "PPR1", "source": "PPR"}) == "epmc:PPR:PPR1"


def test_reporter_link_row() -> None:
    row = reporter_link_row("pmid:1", "1", "U19AG078109")
    assert row is not None
    assert (row["grant_key"], row["ic"], row["mechanism_class"], row["via"]) == (
        "U19AG078109",
        "NIA",
        "research",
        "reporter",
    )
    assert reporter_link_row("pmid:1", "1", "not a grant") is None


def test_team_grant_rows_needs_od_money_and_skips_cfde_and_supplements() -> None:
    od = [{"abbreviation": "OD"}]
    found = [
        {
            "core_project_num": "U24AR071113",
            "project_title": "MoTrPAC CCC",
            "agency_ic_fundings": od,
        },
        {
            "core_project_num": "U24AR071113",
            "project_title": "MoTrPAC CCC",
            "agency_ic_fundings": od,
        },
        {
            "core_project_num": "R01AG000001",
            "project_title": "MoTrPAC aging",
            "agency_ic_fundings": [{"abbreviation": "NIA"}],
        },
        {
            "core_project_num": "U54OD000002",
            "project_title": "Administrative supplement",
            "agency_ic_fundings": od,
        },
        {
            "core_project_num": "OT2OD030544",
            "project_title": "CFDE MoTrPAC",
            "agency_ic_fundings": od,
        },
    ]
    rows = team_grant_rows(found, cfde_cores={"OT2OD030544"})
    assert [r["core_project_number"] for r in rows] == ["U24AR071113"]


# ---------------------------------------------------------------- full-text selection


def _records(n: int, oa: bool = True) -> dict[str, dict[str, Any]]:
    return {f"pmid:{i}": {"pmcid": f"PMC{i}", "isOpenAccess": "Y" if oa else "N"} for i in range(n)}


def test_fulltext_selection_all_reads_open_access_only() -> None:
    program = PROGRAMS["hubmap"]
    records = _records(3) | {"pmid:9": {"pmcid": "PMC9", "isOpenAccess": "N"}, "pmid:8": {}}
    read, skipped = fulltext_selection(program, records, nih_funded=set(), cfde_papers=set())
    assert read == {"pmid:0", "pmid:1", "pmid:2"}
    assert skipped == set()


def test_fulltext_selection_sample_is_stable_and_excludes_cfde() -> None:
    program = Program.model_validate(
        {
            "id": "x",
            "name": "X",
            "queries": [{"terms": ["X"]}],
            "fulltext": "nih_funded",
            "fulltext_sample": 5,
        }
    )
    records = _records(20)
    funded = {f"pmid:{i}" for i in range(12)}
    cfde = {"pmid:0"}
    read, skipped = fulltext_selection(program, records, funded, cfde)
    assert len(read) == 5 and read <= funded - cfde
    assert skipped == funded - cfde - read
    assert fulltext_selection(program, records, funded, cfde)[0] == read


def test_fulltext_selection_lake_makes_non_open_access_readable() -> None:
    program = PROGRAMS["hubmap"]
    records = {"pmid:1": {"pmcid": "PMC1", "isOpenAccess": "N"}, "pmid:2": {"pmcid": "PMC2"}}
    read, _ = fulltext_selection(program, records, set(), set(), lake_pmcids={"PMC1"})
    assert read == {"pmid:1"}


# ---------------------------------------------------------------- PMC lake passages


def test_sections_from_passages_maps_bioc_section_types() -> None:
    secs = sections_from_passages(
        [
            ("TITLE", "A title"),
            ("METHODS", "We downloaded GTEx v8 data."),
            ("FIG", "GTEx tissues in panel A."),
            ("COMP_INT", "No conflicts."),
            (None, None),
        ]
    )
    assert secs["Methods"] == "We downloaded GTEx v8 data."
    assert secs["Other"] == "GTEx tissues in panel A."
    assert "No conflicts." in secs[""]
    found = mentions_in_sections(secs, PROGRAMS["gtex"])
    assert [(m.section, m.cue) for m in found] == [("Methods", "use"), ("Other", "none")]


def test_load_passages_orders_and_keeps_marker_only_articles(tmp_path: Path) -> None:
    rows = [
        {"pmcid": "PMC1", "passage_index": 5, "section_type": "RESULTS", "text": "second"},
        {"pmcid": "PMC1", "passage_index": 2, "section_type": "RESULTS", "text": "first"},
        {"pmcid": "PMC2", "passage_index": -1, "section_type": None, "text": None},
    ]
    path = tmp_path / "p.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    loaded = load_passages(path)
    assert loaded["PMC1"]["Results"] == "first\nsecond"
    assert loaded["PMC2"] == {"": ""}
    assert mentions_in_sections(loaded["PMC2"], PROGRAMS["gtex"]) == []
