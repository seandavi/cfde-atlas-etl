# CFDE data reuse — investigation (December 2026)

Goal (CFDE Integration and Coordination Center evaluation team): measure reuse of data produced by Common Fund **data coordinating centers / data producers** (CFDE), for the CFDE program office and Council of Councils, and possibly a paper.

Questions:
1. Which CFDE datasets are in NIH repositories (GEO, SRA, BioProject, dbGaP), or carry DOIs or portal IDs?
2. How are they cited or used in papers (deposit, secondary analysis, methods, background mention)?
3. Co-use: a CFDE dataset used with another CFDE dataset, or with other NIH data.

| Document | What it answers |
|---|---|
| [nih-advisory-recommendations.md](nih-advisory-recommendations.md) | What NIH's own advisory bodies asked for (14 sources, verbatim quotes, crosswalk to what we deliver) |
| [prior-art.md](prior-art.md) | How others measure data reuse; what to borrow |
| [cfde-dataset-inventory.md](cfde-dataset-inventory.md) | Q1 inventory; first pass at Q2/Q3 from pre-extracted link tables |
| [text-engine-benchmark.md](text-engine-benchmark.md) | Infrastructure for mining PMC full text |
| [classifier.md](classifier.md) | Q2: the validated reuse classifier (#136): rubric, questions, evaluation, thresholds |

## Why this matters to NIH

- The 2022 CFDE Council of Councils working group: "The chief metric of success for the CFDE is discovery: if the CFDE is successful, in five years, many investigators will be using Common Fund data for new discoveries and new purposes." The five years end in 2027.
- Its Rec 7.1 asks for "tracking publications for data repositories akin to RePORTER grant tracking".
- The CFDE Phase 2 concept's success metric: "growth in the number of investigators using CF data and resources".
- The Science of Science working group (August 2026), Rec 12: "using new tools that can generate data usage statistics … by employing validated LLMs to mine scientific publications."
- The ICC funding notice (RFA-RM-23-002) charges the Evaluation Core to "establish evaluation metrics that can be used to monitor progress against CFDE programmatic goals" with "automated methods for collecting metrics" and an annual report. Reuse metrics from this pipeline are automated and re-runnable, so they can go straight into that report.
- No published, method-documented reuse count exists for any CFDE dataset. Program publication pages list grant acknowledgments, which miss data users.

## Findings so far

- **Identifiers.** C2M2 holds portal IDs and DOIs (4DN, HuBMAP, SenNet, SPARC, Metabolomics Workbench, LINCS). Program-funded labs deposit in GEO/SRA under their own accessions. The two sets barely overlap (17 shared accessions). GEO/SRA/BioProject tables in the lake carry no grant metadata.
- **Reuse is concentrated.** Across Europe PMC annotations, repository paper links and the Data Citation Corpus, 4,114 papers mention a CFDE dataset seed. How many count as "external" depends on the rule (all three are computed from stored facts in `experiments/reuse/report.py`):

  | Rule | Definition | External papers | GTEx phs000424 |
  |---|---|---|---|
  | default (decision 2) | no grant from the program | 3,197 | 1,251 |
  | v1 | default, plus not the repository-linked paper, plus no other CFDE grant | 3,067 | — |
  | strict | v1, plus no author overlap with the program's papers of 30 or fewer authors | 2,325 | 945 |

  Next after GTEx: LINCS GSE92742 (124 default / 115 strict). Author overlap cuts most for SPARC (25 → 9) and Kids First (43 → 23).
- **The Data Citation Corpus adds a route but doesn't replace Europe PMC.** Both find 1,875 papers; the corpus alone 648, Europe PMC alone 1,484. The corpus adds the first ID-level reuse for Metabolomics Workbench (145 papers by `ST` ID). Neither has LINCS `LDG`, 4DN, exRNA `EXR` or Kids First `SD_` IDs; those need the full-text scan.
- **Trend is unsettled.** Europe PMC alone shows external papers rising through 2025; with the corpus added they peak in 2022. Possibly a coverage artifact of the corpus (ends August 2025); not verified.
- **DOIs undercount reuse.** HuBMAP has ~8,400 dataset DOIs, but only a handful of papers cite one; reusers cite the study ID or the portal. Most DOI mentions are the authors' own data-availability statements.
- **Full text finds what the annotations miss.** One scan of all 974M PMC passages (2 min 50 s on the local copy) found, by paper: GTEx phs000424 1,222; Metabolomics Workbench `ST` IDs 1,154 (pattern not yet filtered for false hits); 4DN IDs 257; LINCS GSE92742 153; HMP phs000228 35; HuBMAP `HBM` IDs 26; LINCS `LDG` 19; SenNet `SNT` 4. Europe PMC doesn't annotate the portal IDs at all.
- **Co-use across programs is rare** (46 papers cite datasets from two programs, one from five; top pair 4DN + GTEx, 21). Co-use with other NIH data is common: of 2,325 strict-external papers, 891 also cite a non-CFDE GEO series and 56 a non-CFDE dbGaP study.
- **The main error is attribution, not mention type.** In a 45-mention hand sample, most were secondary analysis. But about 20% of datasets found through repository paper links were deposits by program-funded labs, not program data. The classifier needs an "is this really the program's data?" decision.
- **HMP and Kids First reuse is hard to see** by accession: HMP asks users to cite consortium papers, and dbGaP approved-user publication lists aren't public (requested in #82).

## Decisions (2026-12-07)

1. "CFDE" = data coordinating centers / data producers.
2. "External" = citing paper has no RePORTER grant from that program. The underlying facts (grant overlap, author overlap) are stored so the rule stays configurable.
3. Start with PMC open-access full text; state the undercount.
4. Mining tables live in cdsci-lake as corpus-wide tables (`pmc.accession_mention`, `pmc.name_mention`; drafts in `experiments/pmc_text/models/pmc/`). cfde-atlas-etl pulls the CFDE slice.
5. No workflow engine: one scan step, cdsci-lake's plain-SQL transform runner, one classify script, and the existing flow script for the Postgres copy.

## Infrastructure

DuckDB over a local zstd parquet copy of `pmc.passages` (89 GB). Accession scans take minutes; dictionary scans need the combined-prefilter query shape (the current `mine_mentions.py` shape is ~28 h). A Rust tool, tantivy, and DuckDB FTS were benchmarked and not worth building for batch mining. `pmc.passages` has 1.3M duplicate key rows (cdsci-lake#174); the draft models deduplicate.

## Data on onclappc02 (outside the repo)

| Path | Contents |
|---|---|
| `/data/davsean/data/pmc_passages/2026-06/` | Local copy of `lake.pmc.passages` (pmcid, passage_index, section_type, text), 326 files; recipe `../copy_passages.py` |
| `/data/davsean/data/data-citation-corpus/v4.1/` | Make Data Count / DataCite Data Citation Corpus v4.1 (CC0), raw zip + parquet, 10.7M rows; used as a link route (`experiments/reuse/mdc_route.py`) |
| `/data/davsean/data/cfde-reuse/` | Seed table, mention tables, per-(paper, program) facts, author overlap, Data Citation Corpus matches, report tables per rule |
| `/data/davsean/data/cfde-reuse-sources/` | Every cited NIH/prior-art PDF and HTML, text extracts, quote-verification scripts |

## Open decisions

- Which external rule is the headline: default (no program grant) or strict (also no author overlap, 27% lower)? The 30-author cutoff and first/last-author-only are open.
- Should headline numbers use only flagship datasets (C2M2, dbGaP, named series) until repository-linked datasets are checked?
- Should the ~1.6k "Human Microbiome Project reference genome" BioProjects count as HMP datasets?
- Should grant fields from BioProject and GEO be added to the lake's repository tables, so the grant route works?
- Name matching: exact-case rules for ambiguous acronyms (TARGET, ENCODE, SPARC, HMP) plus review.
