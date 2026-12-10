# Graph expansion research (December 2026)

Which node and edge kinds the graph (`docs/graph.md`) ignores, and which are worth mining to measure CFDE data reuse, deposits, co-use and connectivity. Three research rounds, live probes on 2026-12-09:

| Document | Covers |
|---|---|
| [c2m2-and-drc.md](c2m2-and-drc.md) | C2M2 entities, associations, ontology terms, cross-DCC overlap; DRC asset registry; CFDE knowledge graphs. Found the loader bug #103. |
| [portal-apis.md](portal-apis.md) | Public APIs of each Common Fund program: publication lists, provenance, contributors, usage |
| [repositories-and-links.md](repositories-and-links.md) | NIH repositories (dbGaP, GEO, BioProject, SRA), GREI generalist repositories via DataCite, scholarly link services; probe scripts in `probes/g3/` |

All new edges follow the provenance model (primary knowledge source, knowledge level, agent type): the same meaning gets one edge kind, whichever route produced it, so routes can be compared (e.g. dataset → grant from C2M2 vs. via the deposit paper). New sources are files-first (#106).

## Ranked plan

Tier 1: high value for reuse/deposit measurement, small to medium effort.

| # | Add | Edges | Source | Why | Effort |
|---|---|---|---|---|---|
| 1 | Repository datasets: dbGaP `phs`, GEO series, BioProject, SRA | paper → dataset `mentions`; paper → dataset `deposit` from the repository's own paper links; dataset → dataset `part_of` (GSE ↔ BioProject ↔ SRA) | `experiments/reuse` seeds and mentions, `lake.omicidx.publication_accession_linkage`, C2M2 | GTEx `phs000424` is about 40% of external reuse papers and isn't a node today | M |
| 2 | dbGaP approved requesters | person → dataset `requested_access` (date, institution, research-use statement) | dbGaP per-study approved-requesters TSV (public): 4,779 requests for 45 CFDE studies | Counts investigators using controlled-access data without needing a paper (#82) | S |
| 3 | Portal-curated publication lists | paper → dataset/program `uses` (knowledge source = the DCC) | IMPC/KOMP2 API (13,551 papers, reviewed, consortium flag), LINCS publications API (537; 310 external), CFDE Workbench publications (107), HuBMAP (16), Kids First (340, title match needed) | Reuse the ID scan can't see; ground truth for the reuse classifier | S each |
| 4 | Dataset → grant from producers | dataset → grant `funded_by` (asserted) | C2M2 project grants (4DN 9,118 experiment sets, SPARC 342 DOIs → 107 grants); 4DN experiment-set search (producing paper, grant, lab, GEO) | Deposit attribution without a paper; the comparison against the deposit-paper route | S–M, after #103 |
| 5 | DCC deposit records | dataset → paper `described_by`/`derived_from`; person → dataset `created` (ORCID); dataset → dataset `derived_from` | #98 Metabolomics Workbench, #99 SPARC/Pennsieve (+ download counts), HuBMAP/SenNet entity APIs, DataCite clients (HuBMAP 9,103 DOIs / 511 ORCIDs; SenNet 7,170 / 265; GTEx 26,858 sample DOIs), exRNA study JSON (92) | Complete deposit counts from the source of truth | M |

Tier 2: useful, after tier 1.

| # | Add | Notes |
|---|---|---|
| 6 | Ontology term nodes (anatomy, disease, assay) with DCC → term and dataset → term coverage | Map of where co-use could happen (165 anatomy terms shared by ≥ 2 DCCs) vs. the 46 papers that co-use; labels from `lake.ontology` |
| 7 | Portal / web property nodes; dataset → portal | From C2M2 URLs (inventory in the #103 PR); attach GA4 usage to portal nodes |
| 8 | BioProject grant field + submitter org; GEO submitter institute | In the lake (omicidx). BioProject `[GRNT]` needs the spaced form (`U54 DK107977`): 110 program BioProjects, 48 new. GEO/SRA/BioSample have no grant field. |
| 9 | Resource → resource `draws_from` | IDG Pharos counts from GTEx, GlyGen, IMPC, LINCS |
| 10 | Derived datasets in generalist repositories | DataCite award-number search (1,190 DOIs, 718 HuBMAP HRA) and name search (~1,170 GTEx-derived); precision check first |

Not worth building now: biosample/subject/file nodes (keep as per-dataset counts), DRC KG assertion files and the Data Distillery KG (biology only), ScholeXplorer, Crossref relations, OpenAlex dataset citations, Europe PMC datalinks, BioStudies, Zenodo communities. The dbGaP acknowledgement statement is a cheap, precise pattern for the full-text scan.

## Prerequisite: person identity

Tier 1 items 2 and 5 add people from dbGaP requesters (name + institution) and DataCite creators (ORCID). Today `person:` is last name + first initial, which collides (requester-to-author overlap of 79% is inflated by that). Before counting people, key persons by ORCID where known, keep name keys as a fallback, and add `same_as` edges with match method, so the evaluation can choose strict or loose identity.

## Unchecked

Why DataCite lists more HuBMAP/SenNet DOIs than C2M2; whether 4DN has a DataCite client; whether the BioProject grant route finds data from the CFDE R03 reuse awards; Figshare's funding search (3 hits vs DataCite's 1 for one Kids First grant).
