# C2M2 and the CFDE DRC registry: what the graph ignores (G1)

Research for the graph expansion round (December 2026). Research and read-only probes
only. Nothing here changes the pipeline.

Evidence labels: **verified** means I ran a probe on 2026-12-09 (commands in the
appendix). **docs** means taken from published documentation. **unverified** means
inferred and not checked.

## TL;DR

- **Today the graph uses C2M2 only through `analytics.c2m2_dataset_ids`**: an ID list
  that sets `in_c2m2` and `c2m2_dcc_id` on `dataset` nodes that papers mention. No
  C2M2 project, collection, term, biosample or subject becomes a node or an edge
  (verified: `graph.refresh()` and migrations 0038–0041 are the only consumers).
- **Fix the loader before building on `c2m2.*`.** `_candidate_member_names()` in
  `sources/c2m2.py` matches TSVs by `endswith(f"{name}.tsv")`, so `project.tsv`
  also matches `collection_defined_by_project.tsv`, `gene.tsv` matches
  `collection_gene.tsv`, and so on. The first match in zip order wins. In every
  latest bundle, at least 8 tables read the wrong file (verified). Result:
  - `c2m2.project` holds 1,124 rows. The bundles hold about 5,500 projects. Even the
    right file fails, because the project TSV uses `id_namespace/local_id` and the
    table definition has no `tsv_columns` mapping.
  - 4DN collections (10,232 experiment sets), biosamples (4,572) and subjects (529),
    IDG collections (74,743) and MW subjects (4,551) are missing.
  - Most term tables (gene, disease, anatomy, phenotype, protein, compound, substance)
    have IDs but few names.

  The association tables (`*_in_*`, `*_disease`, `collection_anatomy`, …) have unique
  names and load correctly. A second, milder issue: rows from older submissions are
  never removed. For example, HuBMAP `file` holds 15.46M rows across three
  submissions, against 2.13M in the latest one.
- **The biggest new edge is dataset → grant through C2M2 projects.** 4DN and SPARC
  name the grant on each project. Through `collection_defined_by_project`, that gives
  9,118 of 10,232 4DN experiment sets and 342 of 388 SPARC dataset DOIs with an NIH
  core project number. That's 107 distinct grants, and 73 are already `grant` nodes,
  all with `cfde=false` because they are data-producer grants, not DCC grants. This
  gives "deposits funded by program X" without needing a paper.
- **Co-use on shared terms is real but driven by anatomy.** Of 533 anatomy terms in
  use, 165 are shared by at least 2 DCCs and 70 by at least 3. Blood, stomach, heart,
  brain, ovary, lung, skin and liver each span 9 DCCs. Disease terms: 249 shared by at
  least 2 DCCs. Assay terms: 17. Gene overlap is mostly IDG × LINCS (7,426 shared
  genes), which tells you about catalog design, not co-use.
- **The DRC registry adds a small, curated layer.**
  - 107 CFDE Workbench publication records (98 PMIDs, 38 flagged `landmark`, 33 tied
    to R03s), each tagged with DCCs. 78 of the PMIDs are already paper nodes.
  - 173 code assets (APIs, ETL, models, playbook metanodes); 35 are GitHub URLs.
  - 55 KG-assertion files (biology: gene/metabolite/anatomy relations), with no
    publication, grant or person entities.
- **CFDE-wide knowledge graphs (Data Distillery KG, gene-centric KG, REVEAL KG) are
  biology graphs.** Linking them through ontology IDs is possible but low value for
  reuse metrics. The one research-object hook is GlyGen's `GLYGEN.CITATION` nodes
  (about 2,088 papers, docs).

## 1. What is loaded (verified 2026-12-09)

`c2m2.*` holds 49 tables. Every row carries `dcc_id` and `submission_date`. Entity and
association tables keep the union of all ingested submissions (36 bundles, 16 DCCs).
Row counts per DCC (`count(*) group by dcc_id`):

| table | total | 4dn | b2ai_voice | cm4ai | exrna | glygen | gtex | hmp | hubmap | idg | kidsfirst | lincs | metabolomics | ncbigeo | scge | sennet | sparc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| file | 19,621,136 | 54,503 | 102,146 | 7 | 377,259 | 2,021 | 665 | 251,136 | 15,460,710 | 75,893 | 1,430,338 | 1,495,871 | 8,385 | 32,119 |  | 154,612 | 175,471 |
| file_in_collection | 13,174,885 | 54,874 |  |  | 395,872 |  | 665 | 36,849 | 12,292,547 | 74,743 |  | 465 |  |  |  | 143,399 | 175,471 |
| file_describes_collection | 10,570,143 |  |  |  |  | 372,601 |  |  | 10,186,329 |  |  |  |  |  |  | 11,213 |  |
| file_describes_biosample | 5,341,695 |  | 955,832 | 18 | 372,601 |  |  | 289,343 |  |  | 2,081,201 | 1,467,229 |  |  |  |  | 175,471 |
| file_describes_subject | 3,884,671 |  |  |  | 373,239 |  |  | 240,632 |  |  | 1,628,831 | 1,466,498 |  |  |  |  | 175,471 |
| biosample | 2,278,610 | **0 (4,572)** | 56,068 | 18 | 14,765 |  | 22,015 | 51,873 | 6,093 |  | 113,923 | 1,466,796 | 479,893 | 49,876 | 1,885 | 6,193 | 9,212 |
| biosample_from_subject | 2,174,683 | 4,572 |  | 18 | 14,906 |  | 22,015 | 49,471 | 6,093 |  | 113,990 | 1,466,796 | 479,893 |  | 1,854 | 5,863 | 9,212 |
| biosample_disease | 1,378,574 |  | 20,117 |  | 3,278 |  |  | 2,531 |  |  | 125,843 | 1,211,094 |  |  15,711 |  |  |  |
| biosample_substance | 860,289 |  |  | 4 |  |  |  |  |  |  |  | 860,285 |  |  |  |  |  |
| collection_compound | 687,321 |  |  |  |  | 670,717 |  |  |  | 16,604 |  |  |  |  |  |  |  |
| collection_defined_by_project | 482,477 | 10,232 |  |  | 148 | 371,697 | 12 | 20,146 | 3,403 | 74,743 |  | 409 |  |  |  | 1,299 | 388 |
| collection | 461,859 | **0 (10,232)** |  |  | 127 | 365,212 | 111 | 20,146 | 9,550 | **0 (74,743)** | 61,298 | 409 |  |  |  | 4,618 | 388 |
| biosample_gene | 363,155 |  |  | 1,042 |  |  |  |  |  |  |  | 361,735 |  |  | 378 |  |  |
| collection_taxonomy | 349,863 |  |  |  |  | 313,335 |  | 6,022 | 8,385 | 18,479 |  | 409 |  |  |  | 3,233 |  |
| collection_protein | 311,087 |  |  |  |  | 311,087 |  |  |  |  |  |  |  |  |  |  |  |
| biosample_in_collection | 170,263 | 4,572 |  |  | 16,126 |  |  | 58,417 | 4,256 |  | 61,298 | 12,002 |  |  |  | 4,380 | 9,212 |
| collection_anatomy | 152,705 |  |  |  | 203 | 14,066 |  |  | 8,372 |  | 125,276 | 179 |  |  |  | 4,609 |  |
| subject_phenotype | 147,282 |  |  |  |  |  |  |  |  |  | 146,617 |  | 665 |  |  |  |  |
| subject_role_taxonomy | 120,770 | 515 |  |  | 8,605 |  | 979 | 7,903 | 385 |  | 41,086 | 1,966 | 4,329 | 49,876 | 36 | 495 | 4,595 |
| subject | 117,560 | **0 (529)** | 1,133 | 2 | 8,584 |  | 979 | 7,903 | 501 |  | 41,086 | 1,966 | **0 (4,551)** | 49,876 | 36 | 897 | 4,597 |
| subject_in_collection | 55,150 | 3,154 |  |  | 9,132 |  |  | 21,563 | 3,403 |  |  | 12,002 |  |  |  | 1,299 | 4,597 |
| subject_disease | 52,382 |  |  | 1 | 1,851 |  |  | 492 |  |  | 47,304 | 197 | 2,537 |  |  |  |  |
| collection_gene | 37,774 |  |  |  |  |  |  |  |  | 37,774 |  |  |  |  |  |  |  |
| collection_in_collection | 35,219 | 7,079 |  |  |  |  | 99 | 20,124 | 6,545 |  |  |  |  |  |  | 1,372 |  |
| subject_race | 31,770 |  | 1,073 | 2 | 1,784 |  |  |  | 421 |  | 28,128 |  |  |  |  | 362 |  |
| phenotype_gene | 26,458 |  |  |  |  |  |  |  |  |  |  |  | 26,458 |  |  |  |  |
| project_in_project | 5,579 | 49 | 6 | 4 | 87 | 991 | 2 | 23 | 25 | 5 | 48 | 16 | 2,894 | 1,145 | 118 | 20 | 146 |
| project | 1,124 | 47* |  |  | 80 | 990* | 2 |  |  | 5 |  |  |  |  |  |  |  |

**Bold** cells: zero rows in Postgres; the number in parentheses is the count in the
latest bundle. `*` marks junk rows: names are null because the rows came from
`collection_defined_by_project.tsv`. Projects per latest bundle (from `project.tsv`):
MW 2,891, GEO 1,146, GlyGen 992, SCGE 119, ERCC 78, SPARC 78, 4DN 50, KF 45, HuBMAP 25,
HMP 24, SenNet 21, LINCS 17, b2ai_voice 7, IDG 6, cm4ai 5, GTEx 3 (about 5,500 total).

Term tables (`anatomy` 327, `disease` 1,932, `gene` 5,407, `protein` 198,007, …) are
global and upserted by `id`. Their `dcc_id` is whichever DCC wrote the row last, so
per-DCC term use must come from the association tables. Most names are missing because
of the loader bug; `lake.ontology.terms` covers all 2,024 DOID, 1,618 HP, 490 of 491
UBERON and 97 of 103 OBI IDs in use, so names can come from there.

### Fill rates of the columns that join outward (file, verified)

| DCC | files | `persistent_id` scheme | `dbgap_study_id` | assay / data_type / format |
|---|---|---|---|---|
| hubmap | 15.46M | `drs://drs.hubmapconsortium.org/…` (most), null 2.4M | 96,295 files, 6 phs (phs002268 90k) | 79% / 16% / 79% |
| lincs | 1.50M | null | 0 | 100% / 100% / 100% |
| kidsfirst | 1.43M | `drs://nci-crdc.datacommons.io/dg.4DFC/…` 368k, `drs://data.kidsfirstdrc.org/…` 42k, null 891k | 1,337,899 files, **38 phs** | 97% / 100% / 54% |
| exrna | 377k | null | 0 | 100% |
| hmp | 251k | `drs://drs.hmpdacc.org/…` | 2 (phs000228) | 100% / 100% / 100% |
| sparc | 175k | `sparc.drs:package/<uuid>` | 1 (junk value "SPARC") | 86% / 100% / 99% |
| sennet | 155k | null | 0 | 100% / 98% / 95% |
| b2ai_voice | 102k | null | 0 | 0% / 50% / 50% |
| idg | 76k | S3 URLs (`kmc-idg.s3…`) | 0 | 0% / 0% / 100% |
| 4dn | 54.5k | `https://data.4dnucleome.org/4DNFI…` | 0 | 99% / 78% / 91% |
| ncbigeo | 32k | null | 0 | 94% / 0% / 100% |
| metabolomics | 8.4k | null (local_id holds `ST…`) | 0 | 100% |
| glygen | 2k | `drs://glygen.ccrc.uga.edu/…` | 0 | 94% / 99% / 100% |

The newer C2M2 `file.access_url` column exists in the bundles (seen in SCGE) but isn't
loaded. Not needed for the graph.

### Outward identifiers on collections, projects and subjects (verified)

| entity | DCC | identifier pattern | count | joins to |
|---|---|---|---|---|
| collection | hubmap | `https://doi.org/10.35079/HBM…` | 8,398 | `dataset:doi:` (already in `c2m2_dataset_ids`) |
| collection | sennet | `https://doi.org/10.60586/SNT…` | 4,618 | `dataset:doi:` (already) |
| collection | sparc | `https://doi.org/10.26275/…` | 388 | `dataset:doi:` (already) |
| collection | lincs | `lincsportal…/datasets/view/EDG-…`, local_id `LDG-…` | 409 | `dataset:lincs:` (already) |
| collection | exrna | `geo:GSE…` 64, `dbgap:phs…` 18 | 82 | GEO / dbGaP (not used) |
| collection | 4dn | `https://data.4dnucleome.org/4DNES…` (bundle only) | 10,232 | `dataset:4dn:4DNES…`; the graph has 391 `4dn:` datasets, but only 212 match C2M2 file IDs, because experiment sets aren't loaded |
| collection | hmp | local_id `hmwgsqcv2_SRS043363` (SRA sample) | 20,146 | SRA (lake `omicidx.sra_sample`) |
| collection | kidsfirst | local_id `BS_…` (one collection per biosample) | 61,298 | none useful |
| collection | glygen | one per protein (`COL_P61364-1_GLY_…`) | 365,212 | UniProt; catalog rows, not datasets |
| project | kidsfirst | `ncbi…/projects/gap/…phs00…` | 44 | dbGaP study |
| project | 4dn | name `1UM1HG011593-01 - Jian Ma` | 42 with a grant | `grant:` (RePORTER) |
| project | sparc | `projectreporter…PROJECTNUM=OT2OD024899` etc. | 65 with a grant | `grant:` |
| project | metabolomics | `http://dx.doi.org/10.21228/…` (project DOIs) | 2,888 | `dataset:doi:` and #98 |
| project | ncbigeo | `NCBIGEO:GSE…` | 1,145 | GEO series: 867 have PMIDs (798 PMIDs, 25 in the graph, **0 CFDE-awardee**). The selection criterion for this "GEO DCC" is unknown (unverified). |
| project | lincs | GEO `GSE70138` etc. | 4 | GEO |
| subject | lincs | `lincsportal…/cells/#/view/LCL-…` | 1,366 | LINCS cell lines → Cellosaurus (unverified) |
| subject | cm4ai | `cellosaurus.org/CVCL_…` | 2 | Cellosaurus |
| biosample | metabolomics | `metabolomicsworkbench.org/…DRCCMetadata.php?Mode=Sample…` | 255,809 | MW sample pages |
| biosample | gtex | GTEx sample IDs (`GTEX-1ICG6-1126-SM-…`) | 22,015 | GTEx / dbGaP phs000424 |

## 2. Node and edge catalogue

Graph sizes on 2026-12-09, for scale: 105k person, 30k paper, 21k org, 18k grant, 3,026
dataset, 7 resource nodes.

### Node kinds

| kind | source (table/API) | key/ID scheme that joins to existing nodes | coverage | value for reuse/eval | effort | verified? |
|---|---|---|---|---|---|---|
| `dataset` (C2M2 collection, dataset grade only) | `c2m2.collection` (after the loader fix), `persistent_id` | `dataset:doi:<doi>`, `dataset:4dn:4DNES…`, `dataset:lincs:LDG-…`, `dataset:exrna:…`, `dataset:mw:ST…` (same keys as today) | about 30k: HuBMAP 9.5k, 4DN 10.2k, SenNet 4.6k, MW 4.4k, LINCS 409, SPARC 388, GTEx 111, exRNA 127. Leave out GlyGen, KF and HMP per-sample collections | **High**: the denominator for "share of datasets ever mentioned", and the anchor for the grant and term edges below | S (the IDs exist in `c2m2_dataset_ids`; today only mentioned ones become nodes) | verified |
| `project` (C2M2 project) | bundle `project.tsv` (not usable in Postgres until the loader fix) | `project:<dcc>:<local_id>`; joins to `grant:` (4DN, SPARC), dbGaP (KF), DOI (MW) | about 5,500 (MW 2,891, GEO 1,146, GlyGen 992, …) | Med: a hub between datasets and grants. Could stay an edge property and not become a node | S after the fix | verified (bundles) |
| `dbgap_study` (or `dataset:dbgap:phs…`) | `c2m2.file.dbgap_study_id`, KF `project.persistent_id`, exRNA collection `dbgap:phs…` | `dataset:dbgap:phs002517` | KF 38 phs (1.34M files), HuBMAP 6, exRNA 18, HMP 1 | **High** for Kids First and HMP, the two programs we can't see by accession (reuse README). Pairs with the dbGaP approved-user request (#82) | S | verified |
| `geo_series` (or `dataset:geo:GSE…`) | GEO DCC `project.tsv` (1,145), exRNA collections (64), LINCS projects (4) | `dataset:geo:GSE…`; lake `omicidx.geo_series.pubmed_id` gives deposit papers | 1,213 GSE | Med for exRNA and LINCS (program data in GEO). **Low/unclear for the GEO DCC set**: none of its 798 PMIDs is a CFDE-awardee paper | S | verified |
| `term` (anatomy / disease / assay / taxon) | association tables plus `lake.ontology.terms` for labels | CURIE: `term:UBERON:0002107`, `term:DOID:…`, `term:OBI:…`, `term:NCBI:txid…` | anatomy 533, disease 2,025, assay 104, taxon 2,536 in use (genes 19,684 and compounds 103,686 are too many and catalog-driven) | Med: needed for co-use-by-topic and paper-topic edges | S | verified |
| `dcc` (extend `resource`) | `c2m2.dcc` (16), DRC DCC UUIDs (19, mapped from the Workbench publication records) | `resource:<slug>`; map `cfde_registry_dcc:*` and DRC UUIDs to the existing slugs | 16 C2M2 DCCs, plus MoTrPAC, KOMP2, SMaHT, UDN, H3Africa in DRC records | Med: today only 7 resource nodes exist, so DCCs with no mentions are invisible | S | verified |
| `code_asset` | `analytics.drc_code` (173) joined to `analytics.drc_dcc_assets` (`asset_url` → DRC `dcc_id` UUID) | `code:<url>`; GitHub URLs → repos (35) | API 36, Models 44, Entity Page 33, PWB metanodes 32, Apps 16, ETL 12; 32 flagged deleted | Low/med: counts DCC software outputs; a repo could link to papers through GitHub mentions in PMC (not probed) | S | verified |
| `drc_file` (C2M2 / XMT / KG assertion / attribute table) | `analytics.drc_files` (383) plus `drc_dcc_assets` | `drcfile:<url>` | C2M2 247, XMT 68, KG 55, attribute 13 | Low: release activity per DCC, not reuse | S | verified |
| biosample / subject / file | `c2m2.biosample`, `subject`, `file` | — | 2.3M / 118k / 19.6M | **Don't make nodes.** Use them as per-dataset rollups (n_biosamples, n_subjects, species, sex, assay mix) in dataset props | — | verified |
| GlyGen citation | DDKG `GLYGEN.CITATION` | PMIDs → `paper:` | about 2,088 | Low/med: papers GlyGen cites as evidence. These are inputs to the resource, not reuse | M | docs |

### Edge kinds

| kind | src → dst | source | join key | coverage | value | effort | verified? |
|---|---|---|---|---|---|---|---|
| `produced_by` (dataset → grant) | dataset → grant | `collection_defined_by_project` + `project.tsv` grant regex | NIH core project number → `grant:` | 4DN 9,118 sets → 42 grants; SPARC 342 DOIs → 65 project rows; 107 distinct grants, 73 already nodes | **High**: deposit attribution without a paper; separates "program data" from "data deposited by a program-funded lab" (the 20% attribution error in the reuse README); enables "reuse by grant" rollups | S | verified |
| `part_of` (dataset → project → project) | collection → project, project → project | `collection_defined_by_project`, `project_in_project` | C2M2 keys | 482k / 5.6k rows | Med: rolls mention counts up to sub-programs (HuBMAP TMCs, SenNet TDAs, SPARC consortia) | S | verified |
| `contains` (dataset → dataset) | collection → collection | `collection_in_collection` | C2M2 keys | 35k (HMP 20k, 4DN 7k, HuBMAP 6.5k, SenNet 1.4k) | **High for 4DN**: maps the file and experiment IDs papers cite (4DNFI/4DNEX) to the experiment set, so mentions roll up. Med elsewhere | S | verified |
| `about` (dataset → term) | collection → anatomy / disease / taxon / assay | `collection_anatomy`, `collection_disease`, `collection_taxonomy`, file `assay_type` via `file_in_collection` | CURIE | anatomy 152k, disease 2k, taxon 350k rows (mostly catalog collections); assay needs a file → collection rollup | Med: lets "datasets on liver" be compared across DCCs, and paper topic ↔ dataset topic | M (the file rollup is 13M rows) | verified |
| `dcc_covers` (resource → term, aggregate) | dcc → term with n_biosamples/n_files | union of all association tables | CURIE | 139k (dcc, term) pairs; anatomy 165 terms shared by at least 2 DCCs | **Med/high for an integration map**: the "who could be co-used with whom" baseline to compare with observed co-use (46 papers) | S | verified |
| `topic` (paper → term) | paper → disease (MeSH) | `lake.pubtator3.disease_annotation` + `lake.ontology.xrefs` DOID→MeSH | MeSH ↔ DOID (1,712 of 2,024 C2M2 DOIDs have a MeSH xref) | 22,343 of the 24,412 graph papers with PubTator disease annotations hit at least one C2M2 disease term (1,502 terms) | Med/low: near-universal hits mean it must be restricted to specific terms (drop `cancer`, `disease`) to discriminate | M | verified |
| `in_repository` (dataset → GEO/SRA/dbGaP) | collection/project → GSE / SRS / phs | exRNA, LINCS, HMP (SRS in local_id), KF (phs) | accessions; lake `omicidx` | 64 GSE + 18 phs (exRNA), 4 GSE (LINCS), 20k SRS (HMP), 44 phs (KF) | **High for HMP/KF/exRNA**: brings their reuse into the existing GEO/SRA/dbGaP mention routes | S | verified |
| `landmark_of` / `about_program` (paper → resource) | paper → dcc | CFDE Workbench publications (`cfde.cloud/info/publications`, records embedded in the page) | PMID / DOI; DRC DCC UUID → slug | 107 records, 98 PMIDs (78 already paper nodes, 67 CFDE-awardee), 38 landmark, 33 R03 | **High**: HMP and others ask users to cite consortium papers, so citations of these are the reuse signal for them. Small, curated | S | verified |
| `has_code` (resource → code_asset → repo) | dcc → code_asset | `drc_dcc_assets` + `drc_code` | asset URL | 173 assets, 35 GitHub | Low/med | S | verified |
| `released` (resource → drc_file) | dcc → C2M2/XMT/KG files with dates | `drc_dcc_assets.last_modified_at` | asset URL | 383 files | Low: a release-cadence metric for DCCs | S | verified |
| KG assertion edges (gene–metabolite, marker gene–cell type, …) | bio entity → bio entity | DRC KG-assertion files / DDKG | HGNC/ENSEMBL/UBERON/CL/PUBCHEM | MW 60,788 edges, HuBMAP 1,234; GTEx and ERCC at the GB scale | **Low** for reuse metrics: no publication, grant or person entities (checked MW and HuBMAP files) | L | verified (2 files) + docs |

### Cross-DCC term overlap (verified)

Terms in use, from the association tables (biosample, subject and collection links plus
`file.assay_type` and `data_type`):

| facet | distinct terms | in ≥2 DCCs | in ≥3 DCCs |
|---|---|---|---|
| gene | 19,684 | 7,588 | 342 |
| disease | 2,025 | 249 | 55 |
| anatomy | 533 | 165 | 70 |
| compound | 103,686 | 45 | 0 |
| phenotype | 1,618 | 35 | 0 |
| taxon | 2,536 | 28 | 7 |
| data_type | 49 | 26 | 10 |
| assay | 104 | 17 | 5 |

Top shared terms:

- **Anatomy** (9 DCCs each): blood, stomach, heart, brain, ovary, lung, skin of body,
  liver.
- **Disease:** obesity `DOID:9970` (5 DCCs: exRNA, HMP, IDG, MW, GEO); Alzheimer's,
  Parkinson's, bipolar disorder, lung cancer, cancer, liver disease and ulcerative
  colitis (4 each).
- **Assay:** bulk RNA-seq `OBI:0001271` (5 DCCs: 4DN, HMP, LINCS, GEO, SPARC);
  scRNA-seq `OBI:0002631` (4: 4DN, HuBMAP, GEO, SenNet); LC-MS (HuBMAP, MW, SenNet).
- **Taxon:** human (14 DCCs), mouse (7), rat, fly, zebrafish, chicken and pig (3 each).

Top DCC pairs by shared anatomy, disease, assay, taxon, gene and compound terms:

| DCC pair | shared terms |
|---|---|
| IDG + LINCS | 7,426 (genes) |
| cm4ai + IDG | 510 |
| cm4ai + LINCS | 330 |
| IDG + MW | 138 |
| IDG + GEO | 86 |
| exRNA + MW, GlyGen + MW | 52 each |

Gene and compound overlaps reflect catalog design (IDG covers the druggable genome),
not overlapping samples. For co-use, use anatomy, disease and assay.

## 3. DRC registry (verified)

- `analytics.drc_dcc_assets` (556 rows, 143 flagged deleted) maps every asset URL to a
  DRC DCC UUID: LINCS 112, SPARC 78, MW 51, KF 51, ExRNA 45, HuBMAP 37, GlyGen 35, IDG
  26, GTEx 24, 4DN 22, SCGE 18, SenNet 17, MoTrPAC 15, Bridge2AI 14, HMP 8, KOMP2 2, one
  unmapped. UUID → label comes from the Workbench publication records; the mapping is
  in the appendix probe.
- `analytics.drc_code` (173): `has_openapi_spec` on 22 APIs, `smartapi_url` on 6. ETL
  (12/12) and PWB metanodes (22/32) point to GitHub (`nih-cfde/playbook-partnership/…`).
- `analytics.drc_files` (383): C2M2 247 (32 GB), KG assertions 55 (12 GB), XMT 68
  (4.9 GB), attribute tables 13 (42 GB, mostly LINCS signatures).
- KG-assertion file format (HuBMAP and MW 2024-05-08 zips): `<SAB>.<Type>.nodes.csv`
  (UUID, label, type, xref columns such as HGNC/ENSEMBL/UBERON/CL/PUBCHEM/MONDO/DOID)
  and `<SAB>.edges.csv` (source, target, relation, SAB, evidence_class, dcc). MW:
  9,627 metabolites, 1,061 genes, 307 disease/phenotype, 76 anatomy; edges `produces`
  48,455, `causally_influences` 7,354, `correlated_with_condition` 4,979. The `PUBMED`
  xref is filled on 3 of 9,627 metabolite nodes.

## 4. CFDE-wide knowledge graphs

| KG | what it is | node/edge types | link to our graph | verdict |
|---|---|---|---|---|
| Data Distillery KG (DDKG; nih-cfde/data-distillery, release 2025-08-29; bioRxiv 2025.08.11.666099) | UBKG/UMLS-based Neo4j: Concept and Code nodes, edges carry an SAB per source | DCC SABs: 4DN (dataset → file → loop), ERCC (RBP, regulatory elements), GlyGen (glycoproteins, `GLYGEN.CITATION` about 2,088), GTEx (expression, eQTL, coexpression), HuBMAP (marker genes), IDG (compound–protein, compound–disease), KF (gene variant bins, cohorts, patients), LINCS (drug → genes), MoTrPAC, MW, SPARC (SCKAN) | ontology CURIEs only; no grants, people or study accessions; 12 4DN dataset nodes | Low: link only via `term` nodes if we build them (docs) |
| Gene-centric CFDE KG (maayanlab.cloud/gene-kg) | serializations per DCC, e.g. LINCS drug–gene 8,942 nodes / 225,509 edges (2022) | gene, drug, tissue | genes | Low (docs) |
| CFDE Knowledge Center REVEAL KG (cfdeknowledge.org) | gene sets from CFDE datasets linked to traits (PIGEAN) | gene set → trait | gene sets name CFDE datasets (unverified whether they carry dataset IDs) | Low/med: could show "dataset used in a KC inference", a kind of internal reuse. Unverified |
| CFDE Workbench entity search (`cfde.cloud/data/processed/entity/kg_assertion`, `dcc_asset`) | browser over the same DRC assets and KG assertions | — | same as `analytics.drc_*` | Covered by `drc_*` |

## 5. Do next (ranked)

1. **Fix the C2M2 loader, then re-ingest.** Two small changes in
   `src/cfde_atlas_etl/sources/c2m2.py`:
   - In `_candidate_member_names`, match the basename exactly
     (`n.rsplit("/", 1)[-1] == target`).
   - Give the `project` table `tsv_columns=("id_namespace", "local_id", …)`.

   Optionally, add a "latest submission only" view, or delete superseded rows, so
   counts stop accumulating. Everything below depends on correct project, collection
   and term rows. Today 4DN experiment sets, IDG collections and every DCC's projects
   are missing or junk. The fix is about 5 lines plus a forced re-ingest of the 16
   latest bundles (`raw.c2m2_bundles` skips bundles whose sha matches, so it needs a
   status reset).

2. **Add `dataset → grant` (`produced_by`) edges and promote all dataset-grade C2M2
   collections to `dataset` nodes.** 4DN (9,118 sets → 42 grants) and SPARC (342 DOIs →
   65 projects) name their data-producer grants. Of the 107 grants, 73 are already
   graph nodes but marked `cfde=false`, so the graph currently can't tell that these
   labs are CFDE data producers. Two things follow:
   - The reuse rule ("external = no grant from that program") can use the dataset's
     own producing grant instead of a program-wide grant list.
   - "Deposits per grant" can be counted without papers.

   Making every dataset-grade collection a node (about 30k, not only the 3,026 that
   are mentioned) gives the denominator: what share of each DCC's datasets has ever
   been mentioned. HuBMAP, SenNet and the other DCCs have no project → grant link in
   C2M2; #98 (MW `FUNDING_SOURCE`) and #99 (SPARC Discover) cover two more.

3. **Add `in_repository` edges for HMP, Kids First and exRNA.** These programs are hard
   to see because reusers cite repository accessions, not portal IDs:
   - Kids First: 44 projects with dbGaP phs, and 38 phs on 1.34M files.
   - HMP: 20,146 collections keyed by SRA sample (`SRS…`).
   - exRNA: 64 GEO series and 18 dbGaP studies on collections.

   Making these `dataset:dbgap:` / `dataset:geo:` / SRA keys lets the existing GEO,
   SRA and dbGaP mention routes (Europe PMC, Data Citation Corpus, the PMC full-text
   scan) count them. HMP SRS → SRP/BioProject goes through lake `omicidx.sra_sample`.
   Leave out the GEO-DCC's 1,145 GSEs until someone learns why they were chosen; none
   of their PMIDs is a CFDE-awardee paper.

4. **Ingest the CFDE Workbench publication records as `paper → resource` edges
   (`landmark_of`).** There are 107 curated records (98 PMIDs, 38 landmark, 33 R03),
   each tagged with DCCs. 78 are already paper nodes, but nothing links them to the
   DCC. This is the "cite the consortium paper" route the reuse README says HMP needs.
   Citers of a landmark paper are already in `cites` edges once the paper is in the
   awardee set, so this edge turns existing citations into per-DCC reuse. It's one
   HTTP fetch of `https://cfde.cloud/info/publications`; the records are embedded JSON
   (`dccs`, `r03s`, `centers`, `landmark`). The same records map the DRC DCC UUIDs used
   in `analytics.drc_*`. A proper JSON endpoint may exist (unverified).

5. **Add `term` nodes for anatomy, disease and assay, with `dcc_covers`
   (resource → term) and `about` (dataset → term) edges.** This is the integration map:
   - 165 anatomy terms span at least 2 DCCs; 70 span at least 3; 8 organs span 9.
   - 249 disease terms span at least 2 DCCs; RNA-seq and scRNA-seq assays span 4–5.

   Comparing this "could be co-used" map with observed co-use (46 papers across two
   programs) gives a concrete integration gap for the Council of Councils. Labels come
   from `lake.ontology.terms`. Paper → disease `topic` edges via PubTator3 and DOID→MeSH
   are possible, but 92% of annotated papers hit some C2M2 disease term, so restrict
   them to specific terms before using them.

Not recommended now:
- biosample, subject and file nodes (millions of rows, no reuse signal; use them as
  dataset rollup props);
- KG-assertion and DDKG import (biology, no research-object entities);
- `code_asset` nodes (small, low reuse signal; revisit if GitHub-mention mining
  happens).

## Appendix: probe commands

Setup:
`cd ~/Documents/git/cfde-atlas-etl && set -a && . ./.env && set +a`.
Scratch directory: `/data/davsean/tmp/graph-research/g1/`.

```bash
# Row counts per table and DCC (about 50 s)
q=$(psql "$DATABASE_URL" -Atc "select string_agg(format('select %L t, dcc_id, count(*) n, count(distinct submission_date) subs from c2m2.%I group by 2', table_name, table_name), ' union all ') from information_schema.tables where table_schema='c2m2' and table_name<>'dcc'")
psql "$DATABASE_URL" -Atc "copy ($q) to stdout with csv header" > counts.csv

# Rows accumulate across submissions
psql "$DATABASE_URL" -Atc "select dcc_id, submission_date, count(*) from c2m2.file where dcc_id='cfde_registry_dcc:hubmap' group by 1,2"

# File persistent_id scheme and dbGaP fill
psql "$DATABASE_URL" -Atc "select split_part(dcc_id,':',2), split_part(dbgap_study_id,'.',1), count(*) from c2m2.file where dbgap_study_id is not null group by 1,2"

# Latest bundle per DCC
psql "$DATABASE_URL" -Atc "select distinct on (dcc_id) dcc_abbreviation||' '||bundle_url from raw.c2m2_bundles where status='ok' order by dcc_id, submission_date desc" > latest.txt

# Loader bug: 4DN collection.tsv has 10,232 rows, Postgres has 0
curl -sS -o b.zip https://cfde-drc.s3.amazonaws.com/4DN/C2M2/2025-12-15/251215_4dn_c2m2_submission.zip && unzip -q b.zip
wc -l */collection.tsv
psql "$DATABASE_URL" -Atc "select count(*) from c2m2.collection where id_namespace like '%4dnucleome%'"

# Graph grant overlap for C2M2 project grants (grants.txt from project.tsv regex
# (?<![A-Z0-9])\d?([A-Z][A-Z0-9]\d\s?[A-Z]{2}\d{6}))
psql "$DATABASE_URL" -Atc "select count(*), count(n.node_id) from unnest(string_to_array('<comma list>', ',')) g left join graph.nodes n on n.node_id='grant:'||g"

# GEO-DCC series → PMIDs (lake), then graph overlap
cd ~/Documents/git/cdsci-lake && CU_OPENALEX_LAKE_BACKEND=postgres uv run python /data/davsean/tmp/lakeq.py \
  "copy (with g as (select * from read_csv('geo_gses.txt', header=false, columns={'acc':'varchar'})) select s.accession, unnest(s.pubmed_id)::varchar pmid from g join lake.omicidx.geo_series s on s.accession=g.acc) to 'geo_gse_pmid.csv' (header)"

# Ontology coverage and DOID→MeSH
uv run python /data/davsean/tmp/lakeq.py "with c as (select * from read_csv('terms.txt', header=false, columns={'id':'varchar'})) select split_part(c.id,':',1), count(distinct c.id), count(distinct t.curie), count(distinct x.curie) from c left join lake.ontology.terms t on t.curie=c.id left join (select curie from lake.ontology.xrefs where upper(xref) like 'MESH:%') x on x.curie=c.id group by 1"

# DRC assets
psql "$DATABASE_URL" -c "select a.asset_kind, a.asset_type, count(*), count(d.asset_url) from analytics.drc_assets a left join analytics.drc_dcc_assets d on d.asset_url=a.link group by 1,2"
curl -sS -o hubmap.zip "https://cfde-drc.s3.amazonaws.com/HuBMAP/KG%20Assertions/2024-05-08/HuBMAP.zip"
curl -sS -o mw.zip "https://cfde-drc.s3.amazonaws.com/Metabolomics/KG%20Assertions/2024-05-08/MW.zip"

# Workbench publication records (embedded JSON: dccs, r03s, centers, landmark, pmid, doi)
curl -sSL -o pubs.html https://cfde.cloud/info/publications
```

Reading single TSVs out of large remote bundles without downloading them (HTTP range
requests over the zip central directory):

```python
# rzip.py URL OUTDIR member...   (members matched by exact basename)
import io, os, sys, urllib.request, zipfile
class R(io.RawIOBase):
    def __init__(s, url):
        s.url, s.pos = url, 0
        s.size = int(urllib.request.urlopen(urllib.request.Request(url, method="HEAD")).headers["Content-Length"])
    def seekable(s): return True
    def readable(s): return True
    def tell(s): return s.pos
    def seek(s, off, wh=0):
        s.pos = off if wh == 0 else s.pos + off if wh == 1 else s.size + off
        return s.pos
    def readinto(s, b):
        if s.pos >= s.size: return 0
        n = min(len(b), s.size - s.pos)
        d = urllib.request.urlopen(urllib.request.Request(s.url, headers={"Range": f"bytes={s.pos}-{s.pos+n-1}"})).read()
        b[:len(d)] = d; s.pos += len(d); return len(d)
url, out, *want = sys.argv[1:]
z = zipfile.ZipFile(io.BufferedReader(R(url), 1 << 20))
for i in z.infolist():
    if os.path.basename(i.filename) in want:
        open(os.path.join(out, os.path.basename(i.filename)), "wb").write(z.read(i))
```

To reproduce the loader-bug scan, run `_candidate_member_names` logic over
`zipfile.ZipFile(...).namelist()` for each URL in `latest.txt` and flag tables whose
first match isn't `<table>.tsv`. Every latest bundle has at least 8 such tables; 4DN,
IDG and MW also lose `collection` and/or `subject`/`biosample`, and GEO loses
`project`.

## Portal URLs in C2M2 (verified 2026-12-09, after the #103 re-ingest)

Every URL-valued column in `c2m2.*`, from the re-ingested latest bundles (one per DCC;
`file.access_url` and `biosample.biofluid` are loaded since migration 0043). Rows are
current Postgres counts; the counts in sections 1 and 2 predate the loader fix. "Resolves
to" comes from one `curl -L` per pattern on 2026-12-09 from onclappc02. The probe SQL is
at the end of this section.

### Columns that hold URLs

| column | rows with a URL or CURIE | what it is |
|---|---|---|
| `file.access_url` | 15.94M of 16.11M | where the bytes are: DRS, HTTPS download, `s3://`, `gs://`, `ftp://`, or (HuBMAP, SenNet) the dataset DOI |
| `file.persistent_id` | 0.68M | 4DN portal file page, KF CRDC DRS, SPARC `sparc.drs:`, IDG S3 JSON, cm4ai DOI/ARK. Empty in the latest HuBMAP, HMP and GlyGen bundles (the older HuBMAP `drs://drs.hubmapconsortium.org/…` values are gone with the superseded rows) |
| `collection.persistent_id` | 49.7k URLs + CURIEs | dataset DOIs (HuBMAP, SenNet, SPARC), 4DN experiment-set pages, LINCS dataset pages, IDG pages, exRNA `geo:`/`dbgap:`/`bioproject:` CURIEs |
| `project.persistent_id` | 4,139 URLs + 1,145 CURIEs | MW project DOIs, GlyGen array pages, KF dbGaP study pages, SPARC RePORTER links, SCGE study pages, GEO-DCC `NCBIGEO:GSE…` |
| `biosample.persistent_id` | 483k | MW sample pages (477k), 4DN biosample pages, SCGE record pages |
| `subject.persistent_id` | 1,933 | LINCS cell-line pages, 4DN, SCGE models, Cellosaurus |
| `dcc.dcc_url` | 16 | DCC homepages |
| `file.dbgap_study_id` | 71.9k (HuBMAP) | a dbGaP study-page URL instead of a `phs` accession |
| `file.local_id`, `collection.local_id` | GTEx 665 + 111, IDG 70 | GTEx uses its `gs://` paths as IDs; IDG uses S3 URLs |
| `id_namespace.id`, `*_id_namespace` | — | namespace URIs (`tag:…`, `https://data.4dnucleome.org`); identifiers, not pages |

### Hosts and patterns per DCC

| DCC | column | host / pattern | rows | resolves to |
|---|---|---|---|---|
| hubmap | collection `persistent_id`, file `access_url` | `doi.org/10.35079/HBM…` | 8,155 collections; all 12.07M files point at their dataset DOI | DOI → **portal dataset page** `portal.hubmapconsortium.org/browse/dataset/<uuid>` |
| sennet | collection `persistent_id`, file `access_url` | `doi.org/10.60586/SNT…` | 4,618; 154,612 files | DOI → **portal dataset page** `data.sennetconsortium.org/dataset?uuid=…` |
| sparc | collection `persistent_id` | `doi.org/10.26275/…` | 388 | DOI → **portal dataset page** `sparc.science/datasets/<n>/version/<v>` |
| sparc | file `access_url` / `persistent_id` | `services.scicrunch.io/ga4gh/drs/v1/objects/<uuid>` / `sparc.drs:package/<uuid>` | 175,471 | DRS (sample: 500 after redirect) |
| sparc | project | `projectreporter.nih.gov/reporterapi.cfm?PROJECTNUM=…` 71; `sparc.science/about/consortia/…` 5 | 78 | RePORTER (grant); `projectreporter.nih.gov` didn't resolve from onclappc02 |
| 4dn | collection / file / biosample / subject `persistent_id` | `data.4dnucleome.org/<4DNES…/4DNFI…/4DNBS…/4DNSR…>` | 10,232 / 54,503 / 4,572 / 529 | **portal pages** (`/experiment-set-replicates/4DNES…/`, `/files-fastq/4DNFI…/`) |
| 4dn | file `access_url` | `drs://data.4dnucleome.org/4DNFI…` | 54,503 | DRS JSON (200) |
| metabolomics | project `persistent_id` | `dx.doi.org/10.21228/…` | 2,890 | DOI → **portal project page** `…/DRCCMetadata.php?Mode=Project&ProjectID=PR…` |
| metabolomics | biosample `persistent_id` | `metabolomicsworkbench.org/data/DRCCMetadata.php?Mode=Sample…` | 476,563 | portal sample page |
| metabolomics | file `access_url` | `metabolomicsworkbench.org/studydownload/ST….zip` | 8,366 | **download** (`application/zip`) |
| lincs | collection / subject `persistent_id` | `lincsportal.ccs.miami.edu/datasets/view/EDG-…`, `/cells/#/view/LCL-…` | 409 / 1,366 | **host times out** (portal likely retired; unverified) |
| lincs | file `access_url` | `drs://drs.lincs-dcic.org/<md5>` 1.45M; `s3.amazonaws.com/lincs-dcic/…` 41k; `synapse.org` 7 | 1.50M | DRS JSON (200); S3 downloads |
| lincs | project | `ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE…` 4; `clue.io`, `maayanlab.cloud/sigcom-lincs`, `lincsproject.org`, `synapse.org` | 17 | GEO, tool and homepage links |
| glygen | project `persistent_id` | `glygen.org/glygenarray/public/AD…` | 989 | **GlyGen array repository page** (200) |
| glygen | file `access_url` | `drs://glygen.ccrc.uga.edu/<n>` 1,897; `drs://dsapi.glygen.org/drs/GLY_…` 124 | 2,021 | `glygen.ccrc.uga.edu` times out; `dsapi.glygen.org` DRS JSON (200) |
| idg | collection `persistent_id` | `druggablegenome.net/cfde_idg_…collection_…` 25,867; bare UUIDs and `<gene>_associations` 48,876 | 74,743 | sample **404** |
| idg | file `persistent_id`, `local_id` | `kmc-idg.s3[.us-east-2].amazonaws.com/{ismms/harmonizome,ismms/drugmonizome,unm/tcrd,unm/drugcentral}/…`; `maayanlab-public.s3…` | 75.9k | S3 JSON downloads (200) |
| kidsfirst | file `persistent_id` | `drs://nci-crdc.datacommons.io/dg.4DFC/<uuid>` | 370,371 | CRDC DRS JSON (200) |
| kidsfirst | file `access_url` | `s3://` buckets: `kf-study-us-east-1-prd-sd-<study>`, `kf-strides-…`, `cds-<n>-phs002517-…`, `opendata-chop-…`, `kf-seq-data-<center>` (about 70 buckets) | 1.36M | cloud buckets; names embed the KF study ID (`sd-…`) and sometimes the dbGaP `phs` |
| kidsfirst | project `persistent_id` | `ncbi.nlm.nih.gov/projects/gap/cgi-bin/study.cgi?study_id=phs…` | 44 | **dbGaP study page** (200) |
| hmp | file `access_url` | `s3://hmpdcc/{ihmp,hmp1,…}/…` | 251,134 | S3 bucket; paths embed BioProject and SRS IDs |
| exrna | collection `persistent_id` | `geo:GSE…` 65, `dbgap:phs…` 18, `bioproject:PRJ…` 3 (some lists) | 82 | repository CURIEs |
| exrna | file `access_url` | `ftps.genboree.org/exRNA-atlas/…` | 336,426 | **host times out** |
| ncbigeo | project `persistent_id` | `NCBIGEO:GSE…` | 1,145 | CURIE |
| ncbigeo | file `access_url` | `ftp.ncbi.nlm.nih.gov/geo/{samples,series}/…` 17,420; `sra-pub-run-odp.s3.amazonaws.com/sra/SRR…` 14,699 | 32,119 | downloads |
| gtex | file `access_url`, `local_id`; collection `local_id` | `gs://adult-gtex/…`, `gs://egtex/…` | 665 files, 111 collections | GCS buckets; collection `persistent_id` is a bare UUID |
| scge | project / biosample / subject `persistent_id` | `scge.mcw.edu/toolkit/data/{experiments,models}/…` | 119 / 1,885 / 36 | **portal study/experiment pages** (200) |
| b2ai_voice | project, file `access_url` | `physionet.org/content/b2ai-voice/`, `synapse.org/b2ai_voice_adult`, `b2ai-voice.org`; `physionet.org/files/…?download` 152 | 5 + 152 | **PhysioNet dataset page** (200, redirects to the current version); downloads |
| cm4ai | file | `doi.org/10.18130/…` (UVA Dataverse), `n2t.net/ark:59853/…` (→ `fairscape.net`), `ftp://massive-ftp.ucsd.edu/…`, `ncbi…/bioproject/…` | 9 | DOI, ARK, MassIVE, BioProject |
| all 16 | `dcc.dcc_url` | homepages: `hubmapconsortium.org`, `sennetconsortium.org`, `sparc.science`, `gtexportal.org/home/`, `metabolomicsworkbench.org`, `dcic.4dnucleome.org`, `lincsproject.org`, `glygen.org`, `druggablegenome.net`, `kidsfirstdrc.org`, `hmpdacc.org`, `exrna-atlas.org`, `ncbi.nlm.nih.gov/geo/`, `scge.mcw.edu`, `b2ai-voice.org`, `cm4ai.org` | 16 | homepages |

Takeaways:

- **Dataset landing pages exist for 8 DCCs**: HuBMAP, SenNet and SPARC through dataset
  DOIs; MW through project DOIs; 4DN, SCGE and GlyGen (arrays) through direct portal
  URLs; Bridge2AI voice through PhysioNet. That's about 27k dataset-grade pages.
- **The portal host is often not the `dcc_url` host**: HuBMAP `portal.hubmapconsortium.org`
  vs `hubmapconsortium.org`, SenNet `data.sennetconsortium.org` vs
  `sennetconsortium.org`, 4DN `data.4dnucleome.org` vs `dcic.4dnucleome.org`. GA4
  properties may sit on either.
- **HuBMAP and SenNet put the dataset DOI in `file.access_url`**, so files roll up to their
  dataset without `file_in_collection`.
- **DRS is file-level and uneven**: 4DN, LINCS, CRDC (KF) and `dsapi.glygen.org` answer;
  `glygen.ccrc.uga.edu` times out; SPARC's DRS returned 500. Treat DRS as a file
  attribute, not a link target.
- **Dead or retired hosts**: `lincsportal.ccs.miami.edu` (409 LINCS dataset pages),
  `ftps.genboree.org` (exRNA files), `projectreporter.nih.gov` (SPARC grant links, unresolvable from onclappc02;
  the project number is still parseable from the query string). IDG's `druggablegenome.net`
  collection URLs 404.
- **Bucket names and paths embed accessions** (KF `phs…`/`sd-…`, HMP `PRJNA…/SRS…`, GEO
  `GSE…/GSM…`, SRA `SRR…`): another route to the repository edges in "Do next" #3.

### GA4 match

**No match possible yet: `raw.ga_properties` has 0 rows** (and `raw.ga_reports` 0). The
GA flow reads `raw/manual-ga-properties.yaml`, which doesn't exist; only the `.example`
does (placeholder `gtexportal.org`). When properties are listed, join
`ga_properties.hostname` to the portal node below by normalized host (lowercase, drop
`www.`). The hosts worth asking DCCs about, by dataset pages behind them:
`portal.hubmapconsortium.org` (8.2k), `data.4dnucleome.org` (10.2k sets + 54k files),
`data.sennetconsortium.org` (4.6k), `metabolomicsworkbench.org` (2.9k projects),
`glygen.org` (989 arrays), `sparc.science` (388), `scge.mcw.edu` (119),
`physionet.org` (b2ai voice), plus the 16 `dcc_url` homepages.

### Proposed node and edge kinds

| kind | src → dst | key | coverage | notes |
|---|---|---|---|---|
| node `portal` | — | `portal:<host>` (lowercase, no `www.`) | about 25: the 16 `dcc_url` hosts plus the dataset-page hosts above (`portal.hubmapconsortium.org`, `data.sennetconsortium.org`, `data.4dnucleome.org`, `physionet.org`, …) | props: `url_templates[]` (e.g. `/browse/dataset/{uuid}`), `role` (`homepage` / `dataset_pages` / `download`), `ga4_property_id` when known, `alive` (last probe status). Leave out DRS, S3/GCS and FTP hosts (file-level, several dead) |
| edge `operated_by` | portal → resource (DCC) | host → DCC slug | about 25 | `dcc_url` gives 16 directly; the dataset-page hosts map by the DCC whose rows use them |
| edge `landing_page` | dataset → portal | `props.url`: the page URL (DOI target or `persistent_id`); `props.via`: `doi` / `persistent_id` | about 27k: 4DN 10,232, HuBMAP 8,155, SenNet 4,618, MW 2,890, GlyGen 989, SPARC 388, SCGE 119, b2ai_voice 1 (LINCS 409 point at a dead host: keep with `alive=false` or skip) | lets page-level GA reports (`pagePath`) join a dataset, e.g. HuBMAP `/browse/dataset/<uuid>`, SPARC `/datasets/<n>`. Host-only edges need no HTTP; storing the resolved URL for DOI datasets needs about 13k polite redirect lookups (or DataCite `url` metadata in bulk) |

Probe for the tables above (run against the dev DB):

```sql
-- one row per (column, DCC, scheme, host, first two path segments with IDs masked)
with v as (
  select 'file.access_url' col, dcc_id, access_url u from c2m2.file where access_url is not null
  union all select 'collection.persistent_id', dcc_id, persistent_id from c2m2.collection where persistent_id is not null
  -- … the same for file/project/biosample/subject persistent_id, dcc.dcc_url,
  --     file.dbgap_study_id, and file/collection local_id where local_id ~ '://'
)
select col, split_part(dcc_id, ':', 2) dcc,
       lower(substring(u from '^([a-zA-Z][a-zA-Z0-9+./-]*):')) scheme,
       lower(substring(u from '^[a-zA-Z][a-zA-Z0-9+.-]*://([^/?#]+)')) host,
       count(*), min(u)
from v group by 1, 2, 3, 4 order by 1, 2, 5 desc;
```
