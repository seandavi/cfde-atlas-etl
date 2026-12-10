"""CFDE program definitions shared by the reuse scripts.

A "CFDE program" here = a Common Fund program that runs (or ran) a data
coordinating center in CFDE: the 16 DCCs with C2M2 submissions in
cfde_atlas_dev (c2m2.dcc) plus MoTrPAC and KOMP2, which have DRC assets
(analytics.drc_dcc_assets) but no loaded C2M2. "GEO" is a C2M2 submitter, not a
program, so it is not listed; its GSEs are attributed to programs by the other
routes. Bridge2AI is split into CM4AI and Voice to match the C2M2 DCCs.

title_re: case-sensitive regex over RePORTER project titles (program grant set).
Both come from the CFDE program registry, src/cfde_atlas_etl/cfde_programs.yaml (#130),
which also adds A2CPS, NPH and SMaHT (no C2M2 or DRC assets yet).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from cfde_atlas_etl.cfde_programs import load_registry  # noqa: E402


PROGRAMS = load_registry().reuse_programs()

# Seeds excluded from the reuse analysis: parent cohorts that a program's
# xrefs point to, so a mention is almost always about the cohort, not the
# program's data (names from dbGaP esummary, 2026-12-07).
EXCLUDE_SEEDS = {
    ("exRNA", "phs000007"),  # Framingham Cohort
    ("exRNA", "phs001692"),  # LIFE Study
    ("exRNA", "phs001695"),  # UCSF Center for Reproductive Health Research Bank
}

# Grants whose title matches only through a one-year supplement title; their
# parent award is not program work and would swamp the program paper set.
EXCLUDE_GRANTS = {
    "P51RR000166",  # Washington National Primate Research Center (SPARC supplement)
    "P41GM108569",  # National Resource for Translational and Developmental Proteomics (HuBMAP supplement)
}
