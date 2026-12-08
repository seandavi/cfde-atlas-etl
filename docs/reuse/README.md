# CFDE data reuse — investigation (December 2026)

Goal: measure reuse of data produced by Common Fund **data coordinating centers / data producers** (CFDE), for the CFDE program office and Council of Councils, and possibly a paper.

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

## Why this matters to NIH

- The 2022 CFDE Council of Councils working group: "The chief metric of success for the CFDE is discovery: if the CFDE is successful, in five years, many investigators will be using Common Fund data for new discoveries and new purposes." The five years end in 2027.
- Its Rec 7.1 asks for "tracking publications for data repositories akin to RePORTER grant tracking".
- The CFDE Phase 2 concept's success metric: "growth in the number of investigators using CF data and resources".
- The Science of Science working group (August 2026), Rec 12: "using new tools that can generate data usage statistics … by employing validated LLMs to mine scientific publications."
- No published, method-documented reuse count exists for any CFDE dataset. Program publication pages list grant acknowledgments, which miss data users.

## Findings so far

- **Identifiers.** C2M2 holds portal IDs and DOIs (4DN, HuBMAP, SenNet, SPARC, Metabolomics Workbench, LINCS). Program-funded labs deposit in GEO/SRA under their own accessions. The two sets barely overlap (17 shared accessions). GEO/SRA/BioProject tables in the lake carry no grant metadata.
- **Reuse is concentrated.** About 2,536 papers in the Europe PMC open-access annotations use a CFDE dataset by a trackable ID with no program grant. GTEx `phs000424` accounts for 1,135. Excluding it, external papers rose from 24 (2016) to 209 (2025).
- **DOIs undercount reuse.** HuBMAP has ~8,400 dataset DOIs, but only a handful of papers cite one; reusers cite the study ID or the portal. Most DOI mentions are the authors' own data-availability statements.
- **Full text finds what the annotations miss.** One scan of all 974M PMC passages (2 min 50 s on the local copy) found, by paper: GTEx phs000424 1,222; Metabolomics Workbench `ST` IDs 1,154 (pattern not yet filtered for false hits); 4DN IDs 257; LINCS GSE92742 153; HMP phs000228 35; HuBMAP `HBM` IDs 26; LINCS `LDG` 19; SenNet `SNT` 4. Europe PMC doesn't annotate the portal IDs at all.
- **Co-use across programs is rare** in the link tables (39 papers mention two programs; top pair 4DN + GTEx). Co-use with other NIH data is common: 1,059 external papers also cite a non-CFDE GEO series.
- **The main error is attribution, not mention type.** In a 45-mention hand sample, most were secondary analysis. But about 20% of datasets found through repository paper links were deposits by program-funded labs, not program data. The classifier needs an "is this really the program's data?" decision.
- **HMP and Kids First reuse is hard to see** by accession: HMP asks users to cite consortium papers, and dbGaP approved-user publication lists aren't public (requested in #82).

## Decisions (2026-12-07)

1. "CFDE" = data coordinating centers / data producers.
2. "External" = citing paper has no RePORTER grant from that program. The underlying facts (grant overlap, author overlap) are stored so the rule stays configurable.
3. Start with PMC open-access full text; state the undercount.
4. Mining tables live in cdsci-lake as corpus-wide tables (`pmc.accession_mention`, `pmc.name_mention`; drafts in `experiments/pmc_text/models/pmc/`). cfde-atlas-etl pulls the CFDE slice.
5. No workflow engine: one scan step, cdsci-lake's plain-SQL transform runner, one classify script, and the existing Prefect flow for the Postgres copy.

## Infrastructure

DuckDB over a local zstd parquet copy of `pmc.passages` (89 GB). Accession scans take minutes; dictionary scans need the combined-prefilter query shape (the current `mine_mentions.py` shape is ~28 h). A Rust tool, tantivy, and DuckDB FTS were benchmarked and not worth building for batch mining. `pmc.passages` has 1.3M duplicate key rows (cdsci-lake#174); the draft models deduplicate.

## Data on onclappc02 (outside the repo)

| Path | Contents |
|---|---|
| `/data/davsean/data/pmc_passages/2026-06/` | Local copy of `lake.pmc.passages` (pmcid, passage_index, section_type, text), 326 files; recipe `../copy_passages.py` |
| `/data/davsean/data/data-citation-corpus/v4.1/` | Make Data Count / DataCite Data Citation Corpus v4.1 (CC0), raw zip + parquet, 10.7M rows; not yet used in the analysis |
| `/data/davsean/data/cfde-reuse/` | Seed table, mention tables, report tables from the inventory |
| `/data/davsean/data/cfde-reuse-sources/` | Every cited NIH/prior-art PDF and HTML, text extracts, quote-verification scripts |

## Open decisions

- Should author overlap with consortium members or repository submitters count as "own" use?
- Should headline numbers use only flagship datasets (C2M2, dbGaP, named series) until repository-linked datasets are checked?
- Should the ~1.6k "Human Microbiome Project reference genome" BioProjects count as HMP datasets?
- Should grant fields from BioProject and GEO be added to the lake's repository tables, so the grant route works?
- Name matching: exact-case rules for ambiguous acronyms (TARGET, ENCODE, SPARC, HMP) plus review.
- Ask the CFDE coordinating center's evaluation team what it already measures.
