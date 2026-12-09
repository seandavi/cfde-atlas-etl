"""NIH grant ids on papers -> core project, institute and mechanism class. Pure functions.

`parse_nih_grant` mirrors the SQL `graph.core_project()` (migration 0039) for the core
project number (dropping a budget-year suffix first, see `core_project`), and adds what the SQL does not: the institute from the two-letter IC code
(or from Europe PMC's agency string for ids without a parseable number), and a mechanism
class grouping activity codes the way the benchmark report does:

- research: NIH research project grants (R01, R21, R35, U01, U19, P01, DP*, R00, ...)
- center:   centers and infrastructure (P30, P50, U54, U24, U2C, UL1, S10, R24, ...)
- training: training and career awards (T*, F*, K*, R25, D43, ...)
- other:    everything else (OT2, R13, X01, contracts, intramural, unknown)
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# Two-letter IC code in an NIH grant number -> institute acronym. RM is the Common Fund's
# historical Roadmap code and RR the dissolved NCRR; both are listed as written in RePORTER.
IC_CODES: dict[str, str] = {
    "AA": "NIAAA",
    "AG": "NIA",
    "AI": "NIAID",
    "AR": "NIAMS",
    "AT": "NCCIH",
    "CA": "NCI",
    "CL": "CC",
    "DA": "NIDA",
    "DC": "NIDCD",
    "DE": "NIDCR",
    "DK": "NIDDK",
    "EB": "NIBIB",
    "ES": "NIEHS",
    "EY": "NEI",
    "GM": "NIGMS",
    "HD": "NICHD",
    "HG": "NHGRI",
    "HL": "NHLBI",
    "LM": "NLM",
    "MD": "NIMHD",
    "MH": "NIMH",
    "NR": "NINR",
    "NS": "NINDS",
    "OD": "OD",
    "RM": "OD",
    "RR": "NCRR",
    "TR": "NCATS",
    "TW": "FIC",
}
NIH_ACRONYMS = frozenset(IC_CODES.values()) | {"NCCAM", "NIH"}
INTRAMURAL = "Intramural"
UNSPECIFIED = "NIH (unspecified)"

RESEARCH_CODES = frozenset(
    """R00 R01 R03 R15 R16 R21 R22 R23 R29 R33 R34 R35 R36 R37 R50 R55 R56 R57 R61 RF1 RL1 RL2
    RL9 R41 R42 R43 R44 RM1 RC1 RC2 RC4 SB1 SC1 SC2 SC3 P01 PN1 U01 U19 U34 U3R U43 U44 U56
    UA5 UC1 UC2 UC3 UC4 UC7 UF1 UG3 UH2 UH3 UH5 UM1 DP1 DP2 DP3 DP4 DP5""".split()  # noqa: SIM905
)
CENTER_CODES = frozenset(
    """U54 U24 U2C U41 U42 U45 U10 UG1 UG4 UL1 UC6 S10 S06 S21 G12 G20 C06 R24""".split()  # noqa: SIM905
)
TRAINING_CODES = frozenset("R25 R38 R90 D43 D71 E11 U2R UE5 RL5".split())  # noqa: SIM905

# Same regex as graph.core_project(): optional application type digit, activity code,
# IC code, serial.
_CORE = re.compile(r"^[0-9]?([A-Z][0-9A-Z][0-9A-Z])([A-Z]{2})0*([0-9]{4,6})")
_NON_ALNUM = re.compile(r"[^A-Za-z0-9]")
# Budget-year suffix ("-02", "-34S1", "-03A1"). graph.core_project() strips punctuation
# first, so "R01 HG012345-02" reads as serial 123450 there; dropping the suffix here avoids it.
_YEAR_SUFFIX = re.compile(r"-\s*\d{2}(?:[SAX]\d+)*\s*$", re.I)


@dataclass(frozen=True)
class NihGrant:
    grant_key: str  # core project number, else "nih:<agency or id>" for unparseable NIH awards
    core_project_number: str | None
    activity_code: str | None
    ic_code: str | None
    ic: str
    mechanism_class: str


def mechanism_class(activity_code: str | None, ic_code: str | None = None) -> str:
    """research | center | training | other, from an NIH activity code.

    NCATS UM1s are CTSA hub awards (UL1 until 2023), so they class as centers.
    """
    code = (activity_code or "").upper()
    if code == "UM1" and ic_code == "TR":
        return "center"
    if code in RESEARCH_CODES:
        return "research"
    if code in CENTER_CODES or (code.startswith("P") and code not in {"P01", "PN1"}):
        return "center"
    if code in TRAINING_CODES or code[:1] in {"T", "F", "K"}:
        return "training"
    return "other"


def core_project(grant_id: str) -> tuple[str, str, str] | None:
    """(core project number, activity code, IC code) like graph.core_project(), or None.

    Unlike the SQL, a budget-year suffix is dropped first, so serials with a leading zero
    ("R01 HG012345-02") parse correctly.
    """
    s = _NON_ALNUM.sub("", _YEAR_SUFFIX.sub("", grant_id or "")).upper()
    s = s.removeprefix("NIH")
    m = _CORE.match(s)
    if not m:
        return None
    activity, ic_code, serial = m.groups()
    return f"{activity}{ic_code}{serial.zfill(6)}", activity, ic_code


def _agency_ic(agency: str) -> str | None:
    """Institute acronym from a Europe PMC agency string like "NCI NIH HHS"; None if not NIH."""
    tokens = agency.replace(",", " ").split()
    if "NIH" not in tokens and "National Institutes of Health" not in agency:
        return None
    if tokens and tokens[0] == "Intramural":
        return INTRAMURAL
    first = tokens[0] if tokens else ""
    return first if first in NIH_ACRONYMS and first != "NIH" else UNSPECIFIED


def parse_nih_grant(grant_id: str | None, agency: str | None = None) -> NihGrant | None:
    """An NIH award from a Europe PMC grantsList entry, or None when it is not NIH.

    A parseable number with an NIH IC code is NIH unless the agency names another HHS
    agency (CDC, AHRQ, FDA, ...). An unparseable id counts when the agency says NIH; its
    institute comes from the agency string.
    """
    agency = (agency or "").strip()
    parsed = core_project(grant_id or "")
    other_hhs = "HHS" in agency.split() and _agency_ic(agency) is None
    if parsed and parsed[2] in IC_CODES and not other_hhs:
        core, activity, ic_code = parsed
        ic = INTRAMURAL if activity.startswith("Z") else IC_CODES[ic_code]
        return NihGrant(core, core, activity, ic_code, ic, mechanism_class(activity, ic_code))
    ic = _agency_ic(agency)
    if ic is None:
        return None
    ident = _NON_ALNUM.sub("", grant_id or "").upper() or agency
    return NihGrant(f"nih:{ident}", None, None, None, ic, "other")


def paper_id(record: dict[str, Any]) -> str:
    """Graph node id for a Europe PMC record: pmid:<pmid>, else epmc:<source>:<id>."""
    if record.get("pmid"):
        return f"pmid:{record['pmid']}"
    return f"epmc:{record['source']}:{record['id']}"


def record_grants(record: dict[str, Any]) -> list[tuple[NihGrant, str | None, str | None]]:
    """(grant, grant id as written, agency) for each NIH award on a Europe PMC core record."""
    out: dict[str, tuple[NihGrant, str | None, str | None]] = {}
    for g in (record.get("grantsList") or {}).get("grant") or []:
        grant = parse_nih_grant(g.get("grantId"), g.get("agency"))
        if grant is not None:
            out.setdefault(grant.grant_key, (grant, g.get("grantId"), g.get("agency")))
    return list(out.values())
