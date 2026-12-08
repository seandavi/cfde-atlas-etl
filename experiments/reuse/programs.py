"""CFDE program definitions shared by the reuse scripts.

A "CFDE program" here = a Common Fund program that runs (or ran) a data
coordinating center in CFDE: the 16 DCCs with C2M2 submissions in
cfde_atlas_dev (c2m2.dcc) plus MoTrPAC and KOMP2, which have DRC assets
(analytics.drc_dcc_assets) but no loaded C2M2. "GEO" is a C2M2 submitter, not a
program, so it is not listed; its GSEs are attributed to programs by the other
routes. Bridge2AI is split into CM4AI and Voice to match the C2M2 DCCs.

title_re: case-sensitive regex over RePORTER project titles (program grant set).
"""

PROGRAMS = {
    # program: (c2m2 dcc_id suffix or None, RePORTER title regex)
    "4DN": ("4dn", r"4D Nucleome|\b4DN\b"),
    "Bridge2AI-CM4AI": ("cm4ai", r"CM4AI|Cell Maps for Artificial Intelligence"),
    "Bridge2AI-Voice": ("b2ai_voice", r"Bridge2AI.{0,40}Voice|Voice as a Biomarker"),
    "exRNA": ("exrna", r"exRNA|[Ee]xtracellular RNA|ERCC|Extracellular Communication"),
    "GlyGen": ("glygen", r"GlyGen"),
    "GTEx": ("gtex", r"GTEx|Genotype-Tissue Expression|Genotype Tissue Expression"),
    "HMP": ("hmp", r"Human Microbiome Project|\biHMP\b|\bHMP\b"),
    "HuBMAP": ("hubmap", r"HuBMAP|Human BioMolecular Atlas"),
    "IDG": ("idg", r"Illuminating the Druggable Genome|\bIDG\b"),
    "Kids First": ("kidsfirst", r"Kids First|Gabriella Miller"),
    "LINCS": ("lincs", r"LINCS|Library of Integrated Network"),
    "Metabolomics": ("metabolomics", r"Metabolomics Workbench|Metabolomics Data Repository|Common Fund Metabolomics|Regional Comprehensive Metabolomics"),
    "SCGE": ("scge", r"Somatic Cell Genome Editing|\bSCGE\b"),
    "SenNet": ("sennet", r"SenNet|Cellular Senescence Network"),
    "SPARC": ("sparc", r"\bSPARC\b|Stimulating Peripheral Activity"),
    "MoTrPAC": (None, r"MoTrPAC|Molecular Transducers of Physical Activity"),
    "KOMP2": (None, r"KOMP2?\b|Knockout Mouse Phenotyping"),
}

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
