# CFDE dataset inventory in NIH repositories, and a first cut at reuse

Worker B, CFDE data-reuse investigation, 2026-12-07. Version 2 adds the MDC Data Citation Corpus as a link source and stores raw internal/external facts, following the lead's decisions (items 2 and 4) of the same day. This document answers Q1 (which CFDE datasets sit in GEO, SRA, BioProject, dbGaP, plus DOIs and resource IDs). It also gives a first cut at Q2 (how papers mention them) and Q3 (co-use), using only pre-extracted link tables. There is no full-text scan yet; Worker A is benchmarking that.

Everything below was computed read-only from `cfde_atlas_dev` (Postgres) and the shared lake. Numbers are verified unless marked *estimate*. The scripts are in `experiments/reuse/`, and the outputs are in `/data/davsean/tmp/reuse/` (1.7 MB).

## TL;DR

- **17 programs**: 15 C2M2 DCCs (Bridge2AI split into CM4AI and Voice) plus MoTrPAC and KOMP2. Those two have DRC assets but no loaded C2M2. The 16th C2M2 submitter, "GEO" (`cfde_registry_dcc:ncbigeo`), is a slice of GEO and not Common Fund data. Its 1,145 GSEs are kept in the seed but flagged `excluded`.
- **The seed table** has 140,116 rows, built four ways. Tier 1, the deposit-grade routes, covers **132,198 program×accession pairs**:
  - **59,458** are in standard repositories (GEO/SRA/BioProject/dbGaP). Most of these are 55k HMP SRA runs and samples.
  - **72,740** are DOIs or resource-specific IDs: 4DN files 54.5k, HuBMAP/SenNet/SPARC DOIs 13.4k, Metabolomics Workbench `ST` 4.2k, LINCS `LDG` 395, exRNA `EXR` 80, SCGE 80.
- **The routes barely overlap.** C2M2 (r1) and repository-side paper links (r2_link) share only 17 accessions. C2M2 lists portal IDs and DOIs, while program-funded labs deposit in GEO/SRA under their own accessions. No single route is an inventory.
- **No structured grant field exists in omicidx GEO/SRA/BioProject.** The BioProject `<Grant>` element is not loaded. Grant numbers in free text tie only 51 accessions to programs (r3_grant).
- **Reuse links now come from 3 sources.** These are Europe PMC annotations, repository paper links, and the DataCite/MDC Data Citation Corpus v4.1 (added in v2). In total, 4,114 papers mention a tier-1 seed.
  - **MDC overlaps Europe PMC heavily but adds 648 papers.** Its main contribution is 145 papers citing Metabolomics Workbench `ST` IDs, which Europe PMC doesn't annotate.
  - **"External" is now derived from stored facts** (user decision 2). Each (paper, program) pair records its grant overlap, CFDE grants, repository link and OpenAlex author overlap.
  - **External papers by rule**: **3,197** with no program grant (the default rule), 3,067 under v1 (also not the deposit paper and no CFDE grant), and **2,325** under the strict rule (also no author overlap with the program's small papers).
  - **GTEx `phs000424` is about 40% of these**: 1,251 papers under the default rule and 945 under strict. Next are LINCS GSE92742 (124/115), GTEx-lab GSE33000 (103/98) and 4DN GSE87112 (60/44).
  - **Trend**: external papers rose from about 30/yr in 2015 to a peak of 491/yr (default) or 372/yr (strict) in 2022, then about 330–400/yr.
- **Hand-labeled sample**: 45 external mentions (24 secondary analysis, 2 methods/benchmark, 4 background, 2 deposit statements, 13 not locatable in `lake.pmc.passages`). Of the 32 with text, 6 attach to a GEO deposit that a program-funded lab made but that is not program data. Attribution through r2_link is the weak point, not the mention type.
- **Co-use is rare in link tables.** 46 papers mention unambiguous tier-1 seeds from 2 programs, and 1 paper from 5. The top pair is 4DN+GTEx (21). Co-use with non-CFDE NIH data is common: of 2,326 strict-external papers, 891 also cite a non-seed GEO series and 56 a non-seed dbGaP study.

## 1. What counts as a CFDE program

These are Common Fund programs that run, or ran, a data coordinating center in CFDE. The list comes from `c2m2.dcc` (16 submitters) and `analytics.drc_dcc_assets` (DRC S3 folders add MoTrPAC and KOMP2). Definitions are in `experiments/reuse/programs.py`.

The **program grant set** is used to tell a program's own papers from other papers. It contains Common Fund (OD-funded, per `lake.reporter.projects.funding_ics`) projects whose title matches the program regex, expanded to every OD-funded project under the same program FOAs (RFA-*/OTA-*). Several exclusions keep it clean:

- **CFDE ecosystem FOAs** (`config.yaml`) are excluded, so the R03 reuse awards don't leak in.
- **DP1/DP2/DP5 awards** are excluded. They share RFA-RM FOAs with exRNA, and without this rule 30+ New Innovator awards would join exRNA.
- **CFDE R03/R25 awards** in `analytics.core_projects` are excluded. They fund reuse, so their papers are classed `cfde_funded`.
- **Two supplement-only title matches** are excluded: P51RR000166 (SPARC) and P41GM108569 (HuBMAP).
- **The CFDE engagement awards** (OT2/U24/U54) in `analytics.core_projects` are mapped by title and added (`cfde_core`).

| program | C2M2 DCC | grants | by title | via FOA | CFDE core | papers (publink) |
|---|---|---|---|---|---|---|
| 4DN | 4dn | 46 | 11 | 45 | 1 | 970 |
| Bridge2AI-CM4AI | cm4ai | 4 | 1 | 4 | 0 | 184 |
| Bridge2AI-Voice | b2ai_voice | 4 | 1 | 4 | 0 | 184 |
| exRNA | exrna | 62 | 34 | 59 | 0 | 827 |
| GlyGen | glygen | 2 | 2 | 1 | 1 | 23 |
| GTEx | gtex | 26 | 9 | 22 | 1 | 395 |
| HMP | hmp | 9 | 4 | 9 | 0 | 242 |
| HuBMAP | hubmap | 41 | 16 | 40 | 2 | 526 |
| IDG | idg | 22 | 10 | 20 | 1 | 240 |
| Kids First | kidsfirst | 13 | 9 | 12 | 1 | 53 |
| KOMP2 | — | 15 | 9 | 15 | 0 | 484 |
| LINCS | lincs | 13 | 5 | 12 | 1 | 413 |
| Metabolomics | metabolomics | 15 | 5 | 14 | 0 | 1,068 |
| MoTrPAC | — (etl#76) | 31 | 22 | 31 | 1 | 133 |
| SCGE | scge | 49 | 14 | 47 | 0 | 336 |
| SenNet | sennet | 23 | 4 | 23 | 0 | 324 |
| SPARC | sparc | 27 | 8 | 25 | 1 | 200 |

Total: 402 grants and 6,044 distinct papers (`program_grants.parquet`, `program_pmids.parquet`). Bridge2AI's two DCCs share the same 4 OTA-21-008 awards, so their paper sets are identical. Merge them when reporting by program. The full list of core project numbers is in `program_grants.parquet` (columns `program, core_project_num, how`).

## 2. Seed table `cfde_dataset_seed`

Columns: `program, repository, accession, accession_type, route, evidence, tier, excluded`. Path: `/data/davsean/tmp/reuse/cfde_dataset_seed.parquet`.

| route | how | tier |
|---|---|---|
| r1_c2m2 | IDs in DCC-submitted C2M2 (`c2m2.collection/file/project/biosample`; SQL in `build_seed.py`) | 1 |
| r2_link | `omicidx.publication_accession_linkage` for program-funded papers. Umbrella accessions linked to >10 papers are dropped; this removes RefSeq projects such as PRJNA33175, which is linked to 13k papers. | 1 |
| r2_epmc | Europe PMC annotations (geo/bioproject/dbgap/ega/arrayexpress/SRA/data DOIs) found in program-funded papers | 2 (includes data those papers *reused*) |
| r3_grant | program grant number in GEO/BioProject/SRA free text | 1 |
| r3_name | strict program name in that text | 2 |
| r4_dbgap_name | dbGaP study name matches program, via E-utilities (`dbgap_flagship.py` → `dbgap_flagship.tsv`) | 1 |

### r1 counts (verified against the earlier A/B/C classification)

| C2M2 ID | distinct | earlier | note |
|---|---|---|---|
| DOIs: HuBMAP / SenNet / SPARC / CM4AI | 8,398 / 4,618 / 388 / 2 | same | 13,406 total |
| dbGaP phs: Kids First / HuBMAP / HMP | 37 / 6 / 1 | KF 38 | 38 was distinct strings with versions |
| exRNA xrefs: GEO GSE / dbGaP phs | 46 / 18 | 84 collections | 3 parent cohorts excluded (below) |
| GEO-DCC GSE | 1,145 | 1,129 | also takes GSE from `biosample.project_local_id`; excluded |
| HMP SRA samples / runs | 2,416 SRS / 52,922 SRR | 12,718 SRS collections | several collections per SRS |
| MW `ST` / LINCS `LDG` / 4DN `4DNFI` / exRNA `EXR` / KF `SD_` / SCGE experiments | 4,232 / 395 / 54,503 / 80 / 44 / 80 | 4,232 / 409 / 54,503 / 80 / — / small | 14 LINCS collections are not `LDG-` |

### Tier-1 accessions in NIH repositories, by program

| program | GEO | SRA | BioProject | dbGaP | non-repository IDs (r1) |
|---|---|---|---|---|---|
| 4DN | 594 | 477 | 580 | 0 | 54,503 files |
| exRNA | 200 | 86 | 170 | 15 | 80 EXR |
| GTEx | 55 | 38 | 56 | 2 (phs000424, phs001746) | — |
| HMP | 5 | 55,361 | 56 | 1 (phs000228) | — |
| HuBMAP | 103 | 73 | 198 | 6 | 8,398 DOIs |
| IDG | 26 | 16 | 26 | 0 | — |
| Kids First | 0 | 0 | 0 | 37 | 44 SD_ studies |
| KOMP2 | 81 | 57 | 76 | 0 | — |
| LINCS | 122 | 81 | 120 | 0 | 395 LDG |
| Metabolomics | 95 | 74 | 97 | 0 | 4,232 ST |
| MoTrPAC | 22 | 16 | 18 | 0 | — |
| SCGE | 58 | 49 | 58 | 0 | 80 experiments |
| SenNet | 83 | 64 | 79 | 0 | 4,618 DOIs |
| SPARC | 7 | 5 | 7 | 0 | 388 DOIs |
| Bridge2AI (each) / GlyGen | 1 | 1 | 1 | 0 | CM4AI 2 DOIs |

The full program × repository × route pivot is in `report.py` output (`/data/davsean/tmp/reuse/report.md`). Tier-2 candidates add many more accessions. The largest groups:
- **HMP r3_name**: 1,619 BioProjects and 1,275 SRA studies that say "Human Microbiome Project". Of these, 1,542 are genome projects, mostly titled "Reference genome for the Human Microbiome Project". They are real HMP deposits and worth promoting to tier 1.
- **GTEx r3_name**: 259 GEO series. Many of these *compare against* GTEx rather than being GTEx data.

### Route overlap (distinct program+accession pairs)

| routes | shared |
|---|---|
| r2_epmc ∩ r2_link | 612 |
| r2_link ∩ r3_name | 62 |
| r1 ∩ r2_epmc | 52 |
| r2_link ∩ r3_grant | 37 |
| r1 ∩ r4 | 22 (Kids First 19, exRNA 2, HMP 1) |
| r1 ∩ r2_link | **17** |

Each route finds a different population. C2M2 (r1) holds the portal and DOI layer. r2_link holds GEO/SRA deposits by program-funded labs, which C2M2 almost never lists. r4 confirms the dbGaP flagships.

### r4: dbGaP flagships, checked against dbGaP study names (E-utilities, 2026-12-07)

- **GTEx**: phs000424 "Genotype-Tissue Expression (GTEx)" and phs001746 (eGTEx epigenetic atlas).
- **HMP**: phs000228 "HMP Core Microbiome Sampling Protocol A".
- **Kids First**: 19 studies named "GMKF"/"Kids First" (all 19 also in C2M2, which lists 37).
- **exRNA**: phs001258 and phs001759.
- **No dbGaP study is named for** MoTrPAC, HuBMAP, SenNet, 4DN, SCGE or Bridge2AI.
- **phs001749 is "Genetics of CAKUT", not MoTrPAC.** An earlier guess had it as MoTrPAC; it was dropped.
- **Three exRNA xrefs are parent cohorts** and are excluded from the analysis (`EXCLUDE_SEEDS`): phs000007 Framingham, phs001692 LIFE and phs001695 UCSF CRH. Counting them would credit all Framingham reuse to exRNA.
- **The six HuBMAP phs in C2M2** did not resolve with a `[Study ID]` E-utilities search and are unverified.

### r3: repository-side grant metadata

- **omicidx has no structured grant or funding columns** for `geo_series`, `sra_study` (attribute tags are ENA dates, bioproject and contacts) or `bioproject` (no `<Grant>`).
- **The fallback is a regex** for `[A-Z]\d{2}[A-Z]{2}\d{6}` over title/summary/design/description, joined to the program grant set. It found 51 accessions: 4DN 51 (17 per repository), LINCS 5 and IDG 3.
- **Recommendation**: load BioProject `<Grant GrantId>` and GEO's grant line into omicidx. NCBI has these fields, and they would make r3 a real route.

## 3. Q2: first cut of reuse from link tables

### Link sources (`seed_mentions.parquet`, column `src`)

- **`epmc`**: `lake.europepmc.annotations` (snapshot 2026-06-23), normalized: GSE upper case, `phs` without version, DOIs lower case, SRA from the `gen`/`metagenomics` databases.
- **`repo_link`**: `lake.omicidx.publication_accession_linkage`.
- **`mdc`**: DataCite/MDC Data Citation Corpus v4.1 (`/data/davsean/data/data-citation-corpus/v4.1/`, CC0).
  - IDs are normalized the same way (`mdc_route.py` → `mdc_matches.parquet`).
  - Publication DOIs are mapped to PMIDs through `lake.icite.metadata`. 34,202 seed matches (12,222 publication DOIs); 163 rows (117 DOIs) have no PMID (`mdc_unmapped.parquet`), 108 of them bioRxiv/Research Square/protocols.io.
  - MDC's own sources are `eupmc`, `czi` (CZI's model-based extraction) and `datacite`.

Tier-1 papers by source combination:

| sources | papers | default-external |
|---|---|---|
| epmc + mdc | 1,675 | 1,546 |
| epmc only | 1,077 | 1,026 |
| repo_link only | 836 | 110 |
| mdc only | 577 | 541 |
| epmc + repo_link | 335 | 42 |
| epmc + mdc + repo_link | 175 | 22 |
| mdc + repo_link | 76 | 12 |

What MDC adds, by program (tier-1 papers):

| program | epmc | mdc | both | mdc only | epmc only |
|---|---|---|---|---|---|
| GTEx | 1,538 | 1,385 | 1,218 | 167 | 320 |
| Metabolomics | 114 | 190 | 36 | **154** | 78 |
| 4DN | 598 | 292 | 174 | 118 | 424 |
| HMP | 98 | 167 | 85 | 82 | 13 |
| LINCS | 268 | 145 | 98 | 47 | 170 |
| exRNA | 249 | 149 | 118 | 31 | 131 |
| HuBMAP | 170 | 40 | 30 | 10 | 140 |
| all | 3,359 | 2,523 | 1,875 | 648 | 1,484 |

Notes on the sources:
- **MDC is a large overlap but not a substitute.** It covers 56% of Europe PMC's tier-1 papers.
- **MDC-only gains:**
  - Metabolomics Workbench `ST` study IDs: 145 papers. Europe PMC doesn't mine `ST` IDs, so before MDC this resource had no ID-level reuse route.
  - GTEx `phs000424`: 107 papers.
  - HMP SRA samples: 64 papers.
- **Europe PMC is still the bigger source** for GEO-heavy programs (4DN, HuBMAP, SenNet, LINCS).

### Internal vs external: raw facts, derived flag (user decision 2)

`facts.py` writes `paper_program_facts.parquet`, one row per (pmid, program) for every mention paper. Columns:
- `program_grants`: program core projects on the paper (RePORTER publink).
- `other_program_grants`
- `cfde_core_projects`
- `repo_linked`
- OpenAlex author facts (`paper_authors.py`; 24,076 of 25,685 PMIDs found in OpenAlex; about 9 min):
  - `n_authors`
  - `author_overlap_n`: paper authors who also wrote another paper of the program.
  - `author_overlap_n_small`: the same, counting only program papers with ≤30 authors, because consortium mega-papers otherwise make thousands of people "internal".
  - `first_last_overlap`
- `external_default` = no program grant.

`report.py <outdir> <rule>` derives the flag. The rules are:
- **default**: no program grant (user default).
- **v1**: default, plus not the paper the repository lists for that accession, plus no CFDE ecosystem or other-program grant. This is the first-cut rule.
- **strict**: v1, plus `author_overlap_n_small = 0`.

Among the 3,316 no-grant tier-1 pairs, 3,075 are in OpenAlex. Of those, 1,013 share an author with the program's papers, 860 share one with its small (≤30-author) papers, and 595 have that author in first or last position. Author IDs come from OpenAlex disambiguation, and errors there go both ways.

### External papers per program, by rule (tier 1, distinct papers)

| program | all mention papers | default | v1 | strict |
|---|---|---|---|---|
| GTEx | 1,719 | 1,583 | 1,546 | 1,185 |
| 4DN | 805 | 536 | 499 | 329 |
| LINCS | 326 | 256 | 248 | 229 |
| Metabolomics | 294 | 208 | 192 | 123 |
| exRNA | 300 | 190 | 182 | 163 |
| HMP | 208 | 162 | 157 | 110 |
| HuBMAP | 215 | 153 | 140 | 120 |
| SenNet | 96 | 47 | 40 | 38 |
| Kids First | 49 | 43 | 42 | 23 |
| IDG | 61 | 39 | 36 | 28 |
| KOMP2 | 87 | 36 | 32 | 24 |
| SPARC | 36 | 25 | 25 | 9 |
| MoTrPAC | 36 | 19 | 17 | 17 |
| SCGE | 54 | 19 | 17 | 13 |
| Bridge2AI / GlyGen | 1 | 0 | 0 | 0 |
| **all (distinct)** | **4,114** | **3,197** | **3,067** | **2,325** |

How the rules play out:
- **Author overlap moves the most for SPARC, Kids First, 4DN and Metabolomics.** Those programs are mostly cited by their own community. For Kids First, this catches the data-generator problem found in the sample (phs002161).
- **How each program is cited:**
  - GTEx is almost entirely `phs000424`.
  - SPARC is the only program reused by DOI.
  - HuBMAP DOIs appear in 4 papers and SenNet DOIs in 1.
  - LINCS `LDG`, 4DN `4DNFI`, exRNA `EXR` and Kids First `SD_` IDs appear in neither Europe PMC nor MDC, so they need Worker A's full-text scan.

### Top tier-1 datasets by external papers (default / strict)

| program | accession | default | strict | years |
|---|---|---|---|---|
| GTEx | phs000424 | 1,251 | 945 | 2013–2026 |
| LINCS | GSE92742 (CMap L1000 phase I) | 124 | 115 | 2017–2026 |
| GTEx* | GSE33000 | 103 | 98 | 2014–2026 |
| 4DN | GSE87112 | 60 | 44 | 2017–2026 |
| GTEx* | GSE50244 | 33 | 20 | 2014–2024 |
| HuBMAP | GSE164378 | 33 | 29 | 2022–2026 |
| GTEx* | GSE50398 | 30 | 22 | 2014–2025 |
| 4DN | GSE120508 | 27 | 21 | 2019–2026 |
| GTEx* | GSE36025 | 26 | 19 | 2013–2026 |
| HMP | PRJNA48479 | 25 | 18 | 2017–2025 |
| 4DN | GSE112013 | 25 | 22 | 2020–2026 |
| HMP | phs000228 | 22 | — | 2012–2026 |

\* These are r2_link seeds: deposits by labs holding a GTEx-FOA grant, not GTEx consortium data. GSE50244 (Fadista islets) was confirmed in the sample. The others are likely the same case but are unchecked. The full top-25 lists are in `report-default.md` and `report-strict.md`.

### Trend: external papers per year (tier 1)

| year | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| default, excl. phs000424 | 28 | 35 | 61 | 96 | 153 | 199 | 255 | 326 | 242 | 206 | 221 |
| default, phs000424 | 4 | 20 | 51 | 74 | 102 | 161 | 195 | 168 | 161 | 128 | 145 |
| strict, all | 14 | 27 | 71 | 118 | 153 | 243 | 327 | 372 | 310 | 269 | 284 |

2026 is partial. Two patterns are unverified:
- **The 2022 peak and the later dip** in non-GTEx reuse appeared only after MDC was added. With Europe PMC alone, the series kept rising (v1: 171 → 209 from 2022 to 2025). The dip is *possibly* a coverage artifact of MDC's CZI extraction rather than a real decline.
- **GTEx citations by `phs`** peaked in 2021. *Possibly* more papers now cite the GTEx portal or version instead.

### Hand-labeled sample (45 external mentions)

`sample_passages.py` draws 3 per program and 6 for GTEx, seeded, from external tier-1 mentions that have a PMCID. It pulls the matching passages from `lake.pmc.passages`. The labels are in `experiments/reuse/mention_sample_labels.tsv`.

| label | n |
|---|---|
| secondary_analysis (data downloaded and analyzed) | 24 |
| methods_benchmark (example or benchmark dataset for a tool) | 2 |
| background_mention (review table, editorial) | 4 |
| deposit_statement (authors' own data) | 2 |
| unclear: accession not in lake PMC text | 13 |

Findings from the sample:
- **When the text is present, "external" mostly means real secondary analysis** (24 of 32). The passages sit in METHODS, data-availability (SUPPL) and TABLE sections.
- **"External" still contains some deposits** (2 of 32). For example, Kids First phs002161 is the cohort PIs' own WGS. Those authors hold no Kids First grant in RePORTER, because Kids First X01s fund sequencing, not the investigators. Grant-based "own" detection misses consortium members.
- **Attribution is the bigger error** (6 of 32, `seed_is_program_data = no`). In each case, an r2_link GEO series from a program-funded lab is not program data: GTEx-FOA lab deposits, an LVAD heart microarray under exRNA, and the HPRC pangenome under HuBMAP. *Estimate*: about 20% of r2_link-attributed external mentions are of this kind. Flagship seeds (phs000424, GSE92742, phs000228, Kids First phs, SPARC DOIs) were all correct.
- **13 of 45 (29%) could not be found in `lake.pmc.passages`.** Either the paper is not in the lake's PMC set, or the ID sits in a link target or reference element that Europe PMC mines but BioC text lacks. Overall, 2,397 of 3,226 PMCIDs with tier-1 Europe PMC mentions (74%) are in `lake.pmc.documents`.
- **Cost**: one pmcid lookup on `lake.pmc.passages` takes about 73 s. A literal 45-PMCID `IN` list took 18 min. An `IN (subquery)` forced a full scan and was killed at 50 min. For passage pulls at scale, use Worker A's engine, not row lookups.

### Proposed labeling rubric (for a Cloudflare Clef / System One classifier; not built)

Unit: one (paper, accession) pair. Input: the passages that contain the ID plus their `section_type`, along with the paper title. Pick one label:

1. **deposit**: the authors generated and deposited these data ("data reported in this paper", "have been deposited", "accession number for the data reported"). Tie-breaker: the passage says "deposited" or "generated in this study".
2. **secondary_analysis**: data downloaded or obtained and analyzed toward the paper's own biological question ("were obtained from", "downloaded", "we used", eQTL lookup). This includes portal lookups, recorded as a separate `light_use` flag when only summary statistics or a lookup are used.
3. **methods_benchmark**: used to develop, train, test or demo a method or tool ("as an example", "benchmark", "to evaluate our method").
4. **integration/co-use flag**, orthogonal to labels 1–3: the passage names 2 or more datasets that are analyzed together. Record the other IDs.
5. **background_mention**: cited without analysis (review tables, related-work, editorial summary, "is available from").
6. **unclear**: not enough text.

Decision cues for the model:
- **Section**: METHODS and SUPPL lean toward use or deposit. INTRO, DISCUSS and review TABLE lean toward background.
- **Verb**: "deposited" signals deposit; "obtained" or "downloaded" signals use.
- **Article type**: is the paper a review?
- **Authorship**: does the author list overlap the repository submitter or contact (`geo_series.contact`, `contributor`)? That signals deposit.

A second, separate decision should check that the seed really is the program's data. Inputs: the GEO or BioProject title and summary, plus the program description. This catches the r2_link attribution errors above.

## 4. Q3: co-use

Seeds claimed by more than one program are dropped here: 240 tier-1 accessions, mostly GEO series from papers that cite both HuBMAP and SenNet grants. "External" below uses the strict rule.

| papers mentioning unambiguous tier-1 seeds from | papers | all mentions external (strict) | (default) |
|---|---|---|---|
| 1 program | 3,945 | 2,227 | 3,073 |
| 2 programs | 46 | 30 | 44 |
| 5 programs | 1 | 1 | 1 |

Top pairs (papers, strict-external): 4DN+GTEx 21 (15), GTEx+LINCS 5 (5), 4DN+exRNA 3 (2), GTEx+HuBMAP 3 (2), GTEx+Kids First 3 (0). The rest have 1 each.

Co-use with non-CFDE NIH datasets (Europe PMC, same paper), among 2,326 strict-external seed papers:
- **891 also mention a non-seed GEO series.** Under the default rule it is 1,160 of all 4,115 seed papers.
- **56 mention a non-seed dbGaP study.** Top: phs000467, phs001648 and phs001265 (3 each).

Nearly every dbGaP co-use goes through GTEx, the only heavily phs-cited program. Cross-program co-use is close to invisible in link tables because most programs aren't cited by repository ID. Expect full-text name and portal matching to raise it a lot.

## 5. Coverage limits

- **Europe PMC annotations cover only the open-access full-text subset.** Non-OA papers and abstracts-only papers are missed entirely. 26% of annotated PMCIDs are not in `lake.pmc.documents`, so passage-level checks lose them too.
- **The repository-link bias.** GEO `pubmed_id` lists are submitter-provided and almost all are the generating paper: 1,418 of 1,418 r2_link GEO links appear in GEO's own list, and 97.6% are within 3 years of submission. So r2_link finds deposits by program-funded labs. That is broader than "program datasets", which is the attribution issue above. It is also narrower, because labs that deposit without listing the paper are missed.
- **IDs versus DOIs versus portals.** Most programs are reused by portal or name, not by repository ID or DOI. "HuBMAP" appears in about 580 papers (earlier session), against 133 external tier-1 papers here. Resource IDs (ST, LDG, 4DNFI, EXR, SD_) are not mined by Europe PMC.
- **MoTrPAC and KOMP2 have no C2M2.** MoTrPAC's load fails (etl#76), and neither has a named dbGaP study. Both are seeded only through r2 and r3.
- **Grant-based "own" detection misses** consortium members funded by other grants, and data generators whose sequencing was program-funded without a named grant (Kids First X01). RePORTER publink is also incomplete for recent papers.
- **The program grant set is heuristic** (title regex plus FOA expansion). The FOA expansion could still pull in a non-program award under a shared RFA-RM FOA. Spot checks found the DP2 and supplement cases, which are now excluded.
- **The GTEx dominance is a citation habit.** GTEx is cited by `phs000424`, so totals across programs mostly measure GTEx. Always report GTEx separately.

## Reproduce

```bash
W=<this worktree>; export ATLAS_URL=<cfde_atlas_dev DATABASE_URL from ~/Documents/git/cfde-atlas-etl/.env>
OUT=/data/davsean/tmp/reuse
cp $W/experiments/reuse/dbgap_flagship.tsv $OUT/      # or: python3 -I $W/experiments/reuse/dbgap_flagship.py > $OUT/dbgap_flagship.tsv
cd ~/Documents/git/cdsci-lake
CU_OPENALEX_LAKE_BACKEND=postgres uv run --with pyyaml python $W/experiments/reuse/build_seed.py $OUT   # ~2.5 min
uv run --with duckdb python $W/experiments/reuse/mdc_route.py $OUT                                     # <1 min, local MDC parquet
CU_OPENALEX_LAKE_BACKEND=postgres uv run python $W/experiments/reuse/mentions.py $OUT                  # ~1 min
CU_OPENALEX_LAKE_BACKEND=postgres uv run python $W/experiments/reuse/paper_authors.py $OUT             # ~9 min
CU_OPENALEX_LAKE_BACKEND=postgres uv run python $W/experiments/reuse/facts.py $OUT                     # seconds
CU_OPENALEX_LAKE_BACKEND=postgres uv run python $W/experiments/reuse/sample_passages.py $OUT 3         # ~18 min
for r in default v1 strict; do uv run --with duckdb python $W/experiments/reuse/report.py $OUT $r > $OUT/report-$r.md; done
```

The dbGaP name search was run on 2026-12-07, and NCBI results can drift. The hand-labeled sample was drawn under the v1 rule before MDC was added. A re-run of `sample_passages.py` now draws from the MDC-augmented mentions, so its sample will differ.

Outputs in `/data/davsean/tmp/reuse/`:
- Parquet: `cfde_dataset_seed`, `program_grants`, `program_pmids`, `cfde_pmids`, `mdc_matches`, `mdc_unmapped`, `seed_mentions`, `paper_authors`, `paper_program_facts`, `paper_nonseed`, `mention_sample_passages`.
- `report-{default,v1,strict}.md`, `sample.txt`, `dbgap_flagship.tsv`.
- Scratch scripts in `scratch/`.

**Shaping for cdsci-lake (decision 4).** Each step is a single SQL statement over named inputs and could become a `transform/models/<schema>/<table>.sql` model. Two are corpus-wide and belong in the lake:
- `mdc_route` without the seed join, as `mdc.citations`.
- `paper_authors`, already an OpenAlex view.

The CFDE-specific steps (`build_seed`, `facts`) would be what cfde-atlas-etl pulls.

## Open questions

1. Which external rule is the headline? Default (no program grant) is the user decision. Strict (v1 plus no author overlap with the program's ≤30-author papers) is closer to "someone else reused it" and is 27% lower. The 30-author cutoff and the first/last-author variant are still choices to make.
2. Should r2_link seeds be promoted to "program dataset" only after a check, either the second classifier decision above or a manual pass? Or should we report flagship-only numbers (C2M2 + dbGaP + named series) as the headline?
3. Should HMP's r3_name BioProjects (about 1.6k "Human Microbiome Project" reference genomes) be promoted to tier 1?
4. Would someone add BioProject `<Grant>` and GEO grant text to omicidx, so the repository-side grant route becomes real?
