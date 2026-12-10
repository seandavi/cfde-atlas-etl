# DCC and portal APIs: relationships each program exposes (G2)

Research for the graph expansion (see [`../graph.md`](../graph.md)). Question: which relationships do the CFDE programs' own portals publish through public APIs that the graph ignores today, and which of them measure deposits, reuse, co-use or ecosystem connectivity?

Probed 2026-12-09 from onclappc02 with anonymous `curl` and low request rates. Raw responses are in `/data/davsean/tmp/graph-research/G2/`. Labels in the "verified?" column:

- **probe**: I fetched the endpoint and counted the records myself.
- **docs**: taken from the portal's documentation or from issues #98 and #99.
- **unverified**: inferred and not checked.

#98 (Metabolomics Workbench mwTab) and #99 (Pennsieve `externalPublications`) are already scoped, so this survey doesn't redo them. Where another portal follows the same pattern, the table says so: "same as #98" means a per-study record from a portal API that names the depositor, grant and publication; "same as #99" means typed dataset→publication links.

## Summary

- The best new sources are **curated "publications using our data" lists**, which the graph has none of:
  - **IMPC/KOMP2**: about 13,500 papers in a public API, each linked to the KOMP alleles it used. Papers are flagged as consortium or outside, and every link is reviewed.
  - **LINCS**: 537 papers, 310 of them by non-center authors, with flags for data analysis, data generation and so on.
  - **4DN**: `publications_of_set` names 24 papers that used experiment sets they didn't produce, plus 120 papers that produced sets.
  - **HuBMAP**: 16 Publication entities with their ancestor datasets.
  - **Kids First**: 340 publication posts, title and abstract only.
- **Gaps in today's graph.**
  - Of the 280 LINCS outside papers with a PMID, 72 are already paper nodes and **none** has a `mentions` edge.
  - None of the first 1,790 IMPC outside papers is in the graph.
- **Usage counts are public for two programs.**
  - Pennsieve (SPARC) serves per-dataset, per-version download counts by origin. Over 2019–2026 that is 173,990 downloads across 538 datasets.
  - 4DN publishes daily Google Analytics `TrackingItem` reports: views per experiment set, and file downloads by country and by experiment type.
- **Same pattern as #98:** exRNA (one JSON file with 92 studies, each with PI, organization, grant, GEO/dbGaP/SRA accession and PMID) and the 4DN experiment sets (award, lab, GEO accession, producing publication).
- **Same pattern as #99:** HuBMAP and SenNet search APIs. Datasets carry DOIs, contributor ORCIDs (190 distinct in HuBMAP, 256 in SenNet), dbGaP and SRA links (HuBMAP only), and dataset→dataset provenance.
- **Cross-program integration:** the Pharos (IDG) data-source list counts targets fed by GTEx (19,241), GlyGen (20,175), IMPC (5,787 phenotypes and 270 clones) and LINCS (980). These are resource→resource edges.
- **No public API reached:**
  - Kids First: dataservice and FHIR time out; Arranger needs a Keycloak token.
  - LINCS Data Portal (`lincsportal.ccs.miami.edu`, `ldp3.cloud`) doesn't resolve.
  - HMP portal: 403/404.
  - CM4AI's FAIRSCAPE: unreachable.
  - MoTrPAC and SCGE: HTML only, consortium papers only.

## Catalogue

### Node kinds

| kind | source (table/API endpoint) | key/ID scheme that joins to existing nodes | coverage (counts, which DCCs) | value for reuse/eval | effort | verified? |
|---|---|---|---|---|---|---|
| `allele` (KOMP/EUCOMM mouse allele) | IMPC publications API `…/mi/impc/publications/api/publications` → `alleles[]` | `allele:MGI:<acc>`; gene through `gacc` (MGI) | 1,536 of the first 2,000 papers carry alleles; projects KOMP 1,276, EUCOMM 1,174, KOMP-CSD 859, KOMP-Regeneron 284 | **high**: KOMP2 is a Common Fund resource, and this is its unit of reuse | S | probe |
| `dataset` 4DN experiment set | `data.4dnucleome.org/search/?type=ExperimentSetReplicate` | `dataset:4dn:4DNES…`, the scheme `dataset_mentions` already uses | 3,390 released sets | high: the anchor for 4DN deposit and reuse edges | S | probe |
| `dataset` HuBMAP/SenNet dataset | `search.api.hubmapconsortium.org/v3/search`, `search.api.sennetconsortium.org/search` | `dataset:doi:10.35079/HBM…` (HuBMAP), `dataset:doi:10.60586/SNT…` (SenNet) | HuBMAP 11,830 (8,910 with DOI); SenNet 9,228 (7,158 with DOI) | high, with the same pattern as #99 | M | probe |
| `collection` (HuBMAP/SenNet curated set of datasets) | same search APIs, `entity_type=Collection` | `dataset:doi:10.35079/HBM…` | HuBMAP 42, SenNet 16 | med: the citable unit for papers | S | probe |
| `dataset` exRNA study | `exrna-atlas.org/genboreeKB/projects/extracellular-rna-atlas-v2/exat/prjdata/studiesGrData.json` | `dataset:exrna:EXR-…`; also `geo:GSE…`, matching the C2M2 collection `persistent_id` | 92 studies | med: a small DCC, but a complete record | S | probe |
| `dataset` LINCS dataset | `lincsproject.org/LINCS/api/v1/datasets/`, `…/citations` | `dataset:lincs:LDG-…` / `EDS-…` (identifiers.org `lincs.data`) | 350 datasets, 348 citations | med: names, center, PI and release date for LDG nodes the graph already has | S | probe |
| `publication-list` membership (paper flagged by a portal) | the LINCS, 4DN, HuBMAP, IMPC and Kids First lists below | existing `paper` nodes `pmid:` / DOI | see the edges table | **high**: ground truth for reuse labels | S–M | probe |
| `tool` | `lincsproject.org/LINCS/api/v1/tools` (71); LINCS `cannedanalyses` (21) | `tool:<slug>`; could match `analytics.drc_*` code assets (unverified) | LINCS only | med: tool→dataset co-use inside LINCS | S | probe |
| `reagent` (IDG DRGC resource) | Pharos GraphQL `target{drgc_resources{resourceType detailBlob}}` | `reagent:<id in detailBlob>`; links to UniProt targets | per target (GPR156 has 21 genetic constructs); total not counted | low–med: reagent reuse would need RRID or Addgene follow-up | M | probe (per target) |
| `donor` / `sample` (tissue) | HuBMAP/SenNet search (`Donor`, `Sample`, `Source`); GTEx `api/v2/dataset/sample`, `biobank/sample` | `donor:hubmap:HBM…`; GTEx `GTEX-xxxx`; organ codes → UBERON | HuBMAP 516 donors and 5,713 samples; SenNet 1,232 sources and 8,405 samples; GTEx 43,559 v10 samples and 75,534 biobank samples | low for reuse, med for co-use: tissue overlap is also in C2M2 (see G1) | M | probe |
| `dataset_version` | PhysioNet `api/v1/project/published/b2ai-voice/` | `dataset:doi:10.13026/…`, one per version | 6 versions of b2ai-voice | low | S | probe |
| `usage_snapshot` (download/view counts) | Pennsieve `discover/metrics/dataset/downloads/summary`; 4DN `TrackingItem` (`google_analytics`) | dataset id → `dataset:doi:10.26275/…` (Pennsieve) or `4DNES…` (4DN) | Pennsieve 1,600 rows, 538 datasets, 173,990 downloads (2019–2026); 4DN 3,150 daily GA reports | **high** for the eval report (use beyond papers), low for the graph itself: store as props or a fact table, not as nodes | S | probe |

### Edge kinds

| kind | src → dst | source | join key | coverage | value | effort | verified? |
|---|---|---|---|---|---|---|---|
| `uses_allele` (reuse) | paper → allele | IMPC publications API (`status=reviewed`, `consortiumPaper`) | `pmid` (and PMCID, DOI) → `paper:pmid:`; `grantsList` → `graph.core_project()` | **13,551 papers in total**. Of the first 2,000: 1,837 reviewed, 156 false positives, 49 consortium papers. 1,790 are outside, reviewed papers with a PMID, and **0 of those are in the graph** | **high**: a large, human-reviewed set of external reuse papers for one CF program | S | probe |
| `curated_reuse` (portal-listed user paper) | paper → resource `lincs` | LINCS `api/v1/publications` (`centerPub=0`; flags `dataAnalysis`, `dataGeneration`, `dataIntegration`, `signatureGeneration`, `softwareDevelopment`, `review`) | `pmId` / `doi` | 537 papers: 227 from centers, 310 not. 280 of the outside papers have a PMID; 72 are graph nodes and **0 have a `mentions` edge** | **high**: covers reuse the text scan misses (papers cite "LINCS L1000", not an LDG ID) | S | probe |
| `deposits` (produced in) | paper → 4DN experiment set | 4DN `ExperimentSetReplicate.produced_in_pub` | `ID` = `PMID:` or `doi:` | 2,583 sets → 120 papers (101 with a PMID; 40 in the graph; 15 with `mentions` edges) | high: complete deposit edges for 4DN | S | probe |
| `uses` (portal-curated reuse) | paper → 4DN experiment set | `publications_of_set` minus `produced_in_pub` | same | 140 sets → 24 papers (10 with a PMID; 8 in the graph; 2 with `mentions` edges). Top: PMID:38712201 (55 sets) | high: few, but curated reuse at dataset level | S | probe |
| `described_by` | paper → HuBMAP datasets | HuBMAP `entity_type=Publication` (`publication_doi`, `ancestor_ids`, `immediate_ancestor_ids`, `associated_collection`) | DOI → paper | 16 publications, 6,165 ancestor ids (datasets, samples and donors mixed) | med: mostly consortium papers, so these are deposit edges | S | probe |
| `curated_publication` | paper → resource `kidsfirst` | Kids First WordPress `wp-json/wp/v2/publication` | **title only** (one DOI in 340 posts); needs a title→PMID match through Europe PMC | 340 posts, 2024-02 to 2026-10 | med: no telling whether a post is reuse or a KF-funded paper without matching | M | probe |
| `in_repository` (same-as / mirrored) | dataset → external accession | HuBMAP `dbgap_study_url`, `dbgap_sra_experiment_url`; 4DN `dbxrefs`; exRNA `ExtDBRefs` | `geo:GSE…`, `sra:SRX…`, `dbgap:phs…` → G3's repository nodes | HuBMAP 733 datasets → 7 phs plus SRA experiments; 4DN 196 sets (GEO 159, ENCODE 53, SRA 4); exRNA 89 of 92 (GEO 71, dbGaP 23, SRA 4) | high: connects portal IDs to the GEO/SRA IDs papers actually cite, and closes the gap behind the 17 shared accessions | S | probe |
| `contributed` | person (ORCID) → dataset | HuBMAP and SenNet `contributors[].orcid`; Pennsieve (#99) | ORCID; would make `person` ORCID-keyed for these | HuBMAP 6,743 datasets, 190 ORCIDs; SenNet 6,866 datasets, 256 ORCIDs | high: reliable identity for depositors, so author-overlap checks for "outside reuse" become exact | S | probe |
| `funded_by` | dataset → grant | 4DN `award.name`; exRNA `Grant`; MW `PR:FUNDING_SOURCE` (#98) | `graph.core_project()` | 4DN: 48 awards (41 core projects, 32 already grant nodes); exRNA: 92 studies, 27 core projects (26 already nodes) | med: dataset → grant → PI ties deposits to CF awards without papers | S | probe |
| `produced_by_lab` / `held_by` | dataset → org | 4DN `lab`; exRNA `Organization`; HuBMAP `group_name` | name → ROR (`flows.ror_match`) | 4DN 3,390; exRNA 27 orgs; HuBMAP and SenNet all datasets | med: depositor diversity (#95), as in #98 | S | probe |
| `derived_from` (processing provenance) | dataset → dataset | HuBMAP and SenNet `immediate_ancestor_ids` with `creation_action` ∈ {Central Process, Multi-Assay Split, Lab Process}; GlyGen BCO `io_domain.input_subdomain` | uuid → DOI | HuBMAP: 2,999 Central Process and 2,622 Split; SenNet: 2,070 and 2,062; GlyGen: about 1,486 BCO datasets (sampled 7, all from UniProt, Rhea or PDB) | low for reuse (it is internal processing); use it to roll derived datasets up to the raw dataset a paper cites | S | probe |
| `integrates` (cross-resource) | resource → resource | Pharos GraphQL `dataSourceCounts` | resource slugs | Pharos ← GTEx 19,241 targets, GlyGen 20,175, IMPC Phenotypes 5,787, IMPC Mouse Clones 270, LINCS 980 | **med–high for connectivity**: inter-CFDE co-use at the resource level, which papers don't show | S | probe |
| `analyzes` | tool → LINCS dataset | LINCS `cannedanalyses.datasetAccessionsList`, `toolName` | `LDG-…` | 21 canned analyses | low–med | S | probe |
| `downloaded` (count props) | dataset ← usage | Pennsieve metrics (origins: AWSRequesterPayer 151,876, SPARC 17,609, Unknown 2,980, Discover 1,525); 4DN GA `views_by_experiment_set`, `file_downloads_by_country` | Pennsieve `datasetId`; 4DN `productSku` `/experiment-set-replicates/4DNES…/` | see the node row | high for the eval report | S | probe |
| `has_sample` / `from_donor` | dataset → sample → donor | HuBMAP/SenNet `donor.hubmap_id`, `origin_samples.organ`; GTEx | as in the node row | as in the node row | low for this round (C2M2 already has it, see G1) | M | probe |
| `version_of` | dataset → dataset | PhysioNet versions; Pennsieve `version` (#99) | DOI | b2ai-voice: 6 versions | low | S | probe |

### Programs with nothing usable found

| program | what I tried | result |
|---|---|---|
| Kids First | `kf-api-dataservice.kidsfirstdrc.org/studies`, `kf-api-dataservice.kf-strides.org`, `kf-api-fhir-service…/metadata`, `kf-api-arranger.kf-strides.org` | dataservice and FHIR time out (000). Arranger `/status` answers, but its data needs Keycloak auth. Only the WordPress lists (above) are open. The C2M2 files carry 38 dbGaP phs ids; G3 covers dbGaP. |
| LINCS Data Portal | `lincsportal.ccs.miami.edu`, `ldp.lincsproject.org`, `ldp3.cloud` | no connection (000). The C2M2 `persistent_id`s still point at `lincsportal…/LDG-…`, so those links are dead (unverified in a browser). Use the `lincsproject.org/LINCS/api/v1` endpoints instead. |
| HMP | `portal.hmpdacc.org/api/*`, `drs.hmpdacc.org/ga4gh/drs/v1/objects/<id>` | 403/404 or empty. Its study→SRA links live at NCBI (G3). |
| GTEx | `gtexportal.org/api/v2/openapi.json` (56 paths) | Data, sample and biobank endpoints only; no publications or usage. The reuse signal is the dbGaP phs000424 authorized-requests list, for G3 (the old `GetAuthorizedRequests.cgi` URL now returns 404). |
| MoTrPAC | `motrpac-data.org` JS bundle | No API. Publications are 5 hardcoded consortium DOIs; data access needs a login. |
| SCGE | `scge.mcw.edu/toolkit/data/publications/search` | HTML page with 14 PMIDs (8 on `/search/results/Publication`); no JSON API found. |
| Bridge2AI CM4AI | `n2t.net/ark:59853/…` → `fairscape.net` | redirect works; `fairscape.net` is unreachable from this host. C2M2 has 7 files (ARK and `10.25345` DOIs, which DataCite covers in G3). |
| Bridge2AI Voice | PhysioNet API | versions and DOI only; no approved-user list (it is a registered-access dataset). |
| GlyGen | `api.glygen.org`, `data.glygen.org/ln2data/releases/data/current/jsondb/bcodb/` | BCO provenance (input knowledgebases, GWU and UniProt contributors) only; no reuse signal. |
| SMaHT | not in `c2m2.dcc` | not probed |

## Do next (top 5)

1. **IMPC/KOMP2 publications API → `uses_allele` and a curated reuse set (S).** This is the largest reviewed reuse list of any CF program, and the graph has none of it. One paginated JSON endpoint (`size=1000`, 14 pages, slow: about 60 s per page) returns 13,551 papers. Each has its PMID and PMCID, author affiliations, Europe PMC grant list, `consortiumPaper`, `status` (reviewed / falsePositive / pending) and the KOMP/EUCOMM alleles it used. Keep the reviewed papers. Flag `consortiumPaper=false` papers whose grants don't include KOMP2 cores (U42OD011174, UM1OD023221, …) as external reuse, as `experiments/reuse/report.py` does. This adds a resource the dataset-mention route can't see: papers order mice, they don't cite accessions. Effort S: one raw table, then paper → resource `komp2` edges, with optional `allele` nodes.

2. **LINCS community publications → `curated_reuse` edges and labels (S).** One call returns 537 papers with PMID and DOI, `centerPub` and activity flags. The 310 non-center papers are LINCS's own list of reuse, and none of them has a `mentions` edge, because they cite "LINCS L1000" or CMap, not an LDG ID. Load them as paper → resource `lincs` with `relation` = reuse, and the flags as props. They are also free validation positives for the reuse classifier. While there, take `datasets/` (350) and `citations` (348) to label the existing `lincs:LDG-…` nodes.

3. **4DN experiment-set links: `deposits` and `uses` at dataset level, plus `in_repository` and `funded_by` (S).** One `limit=all` search returns 3,390 sets with `produced_in_pub` (deposit, 2,583 sets → 120 papers), `publications_of_set` (the difference gives 24 curated reuse papers), award (32 of 41 core projects are already grant nodes), lab and GEO/ENCODE/SRA dbxrefs. This is the #98 pattern for 4DN, with no per-record crawl. Also store the daily GA `TrackingItem` reports (views per set, downloads by country) as a usage fact table, aggregated only: `download_tracking` items contain raw client IPs, which must not be stored.

4. **HuBMAP and SenNet search APIs: #99 for two more DCCs (M).** It is ElasticSearch, so a single `size=0` aggregation counts everything, and paging uses `search_after`. Per dataset: DOI, contributor ORCIDs (190 and 256 people), lab group → ROR, dbGaP phs and SRA experiment (HuBMAP 733 datasets), donor and organ, and the `immediate_ancestor_ids` provenance. Roll derived datasets up to the raw dataset before matching mentions. HuBMAP's 16 `Publication` entities give `described_by` edges, and its 42 collections give the citable DOIs. Effort M because of volume (21k datasets) and the uuid→DOI provenance walk. This is what #99's "Later" note asks for.

5. **Public usage counts: the Pennsieve download metrics (S).** One call with a date range returns per-dataset, per-version download counts by origin (SPARC portal, Discover, AWS requester-pays). Queried a month at a time, it gives a monthly series. It is the only per-dataset usage number a CF program publishes openly, apart from 4DN's GA reports. It answers "is data used beyond papers", which the Council of Councils reuse metric needs, and it is a direct add-on to #99, which already crawls the same API.

Runners-up: exRNA `studiesGrData.json` (one file with 92 studies, PI, organization, grant, GEO/dbGaP and PMID: a 30-minute #98 clone, small numbers); the Pharos `integrates` edges (5 rows, S, good for the ecosystem map); Kids First's 340 curated publications (needs title→PMID matching).

## Probe commands

All run 2026-12-09 from `/data/davsean/tmp/graph-research/G2` with `curl -s -A "cfde-atlas-research/0.1"` (shown as `curl -s` below). JSON was read with `python -I`.

```bash
# HuBMAP: entity counts; SenNet: same URL without /v3
curl -s -X POST https://search.api.hubmapconsortium.org/v3/search -H 'Content-Type: application/json' \
  -d '{"size":0,"query":{"match_all":{}},"aggs":{"t":{"terms":{"field":"entity_type.keyword","size":20}}}}'
#  -> Dataset 11830, Sample 5713, Donor 516, Collection 42, Publication 16
#     (SenNet: Dataset 9228, Sample 8405, Source 1232, Collection 16)

# HuBMAP/SenNet dataset field fill and distinct ORCIDs
curl -s -X POST https://search.api.hubmapconsortium.org/v3/search -H 'Content-Type: application/json' -d '{"size":0,"track_total_hits":true,
 "query":{"term":{"entity_type.keyword":"Dataset"}},
 "aggs":{"doi":{"filter":{"exists":{"field":"registered_doi"}}},"dbgap":{"filter":{"exists":{"field":"dbgap_study_url"}}},
 "contrib":{"filter":{"exists":{"field":"contributors.orcid.keyword"}}},"o":{"cardinality":{"field":"contributors.orcid.keyword"}},
 "cat":{"terms":{"field":"creation_action.keyword"}}}}'
#  -> doi 8910, dbgap 733, contrib 6743, orcids 190; Create Dataset Activity 6192, Central Process 2999, Multi-Assay Split 2622, Lab Process 17
#     (SenNet: doi 7158, contrib 6866, orcids 256, dbgap 0)

# HuBMAP Publication entities
curl -s -X POST https://search.api.hubmapconsortium.org/v3/search -H 'Content-Type: application/json' \
  -d '{"size":20,"query":{"term":{"entity_type.keyword":"Publication"}},"_source":["publication_doi","ancestor_ids","immediate_ancestor_ids","associated_collection"]}'
#  -> 16 hits; e.g. {"hubmap_id":"HBM827.DBGV.589","publication_doi":"10.1038/s41467-025-60435-8",
#     "associated_collection":{"registered_doi":"10.35079/HBM992.SKBM.927","contributors":[{"orcid":"0000-0003-2804-127X",...}]}, ...}

# 4DN experiment sets (one call)
curl -s -H 'Accept: application/json' 'https://data.4dnucleome.org/search/?type=ExperimentSetReplicate&status=released&limit=all&field=accession&field=produced_in_pub.ID&field=publications_of_set.ID&field=external_references&field=award.name&field=lab.display_title&field=dbxrefs'
#  -> 3390 sets; produced_in_pub on 2583, publications_of_set on 2632, external_references on 196
#     e.g. {"external_references":[{"ref":"GEO:GSE222304"}],"award":{"name":"1U01HL157989-01"}}
curl -s -H 'Accept: application/json' 'https://data.4dnucleome.org/search/?type=Publication&limit=all&field=ID&field=exp_sets_prod_in_pub.accession'
#  -> 177 publications (153 PMID, 24 DOI); `exp_sets_used_in_pub` and `pubs_using` are empty: compute "used" from publications_of_set

# 4DN usage
curl -s -H 'Accept: application/json' 'https://data.4dnucleome.org/search/?type=TrackingItem&tracking_type=google_analytics&limit=1&frame=object'
#  -> total 3150; reports: views_by_experiment_set, file_downloads_by_country, file_downloads_by_experiment_type, top_files_downloaded, ...
#     (type=TrackingItem&tracking_type=download_tracking holds per-request rows with remote_ip: do not ingest)

# Pennsieve (SPARC) downloads
curl -s 'https://api.pennsieve.io/discover/metrics/dataset/downloads/summary?startDate=2019-01-01&endDate=2026-12-01'
#  -> 1600 rows, e.g. {"datasetId":2,"version":2,"origin":"SPARC","downloads":6}; 538 datasets, 173,990 downloads

# IMPC / KOMP2 publications
curl -s 'https://www.ebi.ac.uk/mi/impc/publications/api/publications?page=0&size=2'
#  -> page.totalElements 13551; {"pmid":"24197666","pmcid":"PMC3890051","consortiumPaper":true,"status":"reviewed","datasource":"manual",
#     "grantsList":[{"grantId":"U42 OD011174",...}],"alleles":[{"acc":"MGI:4363171","geneSymbol":"Crlf3","project":"KOMP",...}], ...}
curl -s 'https://www.ebi.ac.uk/mi/impc/publications/api/publications?size=1000&page=0'   # about 60 s per page, 14 pages
#  (search/findByStatus returns HTTP 500; filter client-side)

# LINCS
curl -s https://lincsproject.org/LINCS/api/v1/publications    # 537; centerPub 0:310 / 1:227; pmId on 487
curl -s https://lincsproject.org/LINCS/api/v1/datasets/       # 350; {"datasetid":"EDS-1001","centerfullname":...,"principalinvestigator":"Cyril Benes",...}
curl -s https://lincsproject.org/LINCS/api/v1/citations       # 348
curl -s https://lincsproject.org/LINCS/api/v1/tools           # 71
curl -s https://lincsproject.org/LINCS/api/v1/cannedanalyses  # 21; {"datasetAccessionsList":"LDG-1241, LDG-1242, ...","toolName":"GR Browser"}

# exRNA
curl -s https://exrna-atlas.org/genboreeKB/projects/extracellular-rna-atlas-v2/exat/prjdata/studiesGrData.json
#  -> 92 studies; {"StudyID":"EXR-KWANG120171115-ST","Grant":"1U01HL126496-01","PI":"Kai Wang","Organization":"Institute for Systems Biology",
#     "ExtDBRefs":"<a href=…acc=GSE199507>GEO: GSE199507</a>","Reference":"" ...}; Reference (PMID) on 28

# Kids First
curl -s -D - 'https://kidsfirstdrc.org/wp-json/wp/v2/publication?per_page=100&page=1'   # x-wp-total: 340 (title + abstract, no ids)
curl -s -m 15 'https://kf-api-dataservice.kidsfirstdrc.org/studies?limit=1'            # 000 (timeout)
curl -s https://kf-api-arranger.kf-strides.org/status                                  # 200, names keycloak + ES; data needs a token

# Pharos (IDG)
curl -s -X POST https://pharos-api.ncats.io/graphql -H 'Content-Type: application/json' \
  -d '{"query":"{ dataSourceCounts { dataSource targetCount } }"}'
#  -> 83 sources incl. GlyGen 20175, GTEx 19241, IMPC Phenotypes 5787, IMPC Mouse Clones 270, LINCS 980
curl -s -X POST https://pharos-api.ncats.io/graphql -H 'Content-Type: application/json' \
  -d '{"query":"{ target(q:{sym:\"GPR156\"}){ drgc_resources { resourceType } } }"}'   # 21 x "Genetic Construct"

# GTEx, GlyGen, PhysioNet
curl -s https://gtexportal.org/api/v2/openapi.json            # 56 paths; no publications or usage
curl -s https://gtexportal.org/api/v2/metadata/dataset        # releases with dbgapId (phs000424.v7.p2, ...)
curl -s https://data.glygen.org/ln2data/releases/data/current/jsondb/bcodb/GLY_000001.json   # BCO; provenance_domain.contributors, io_domain inputs
curl -s https://physionet.org/api/v1/project/published/b2ai-voice/       # 6 versions; …/1.1/ -> doi 10.13026/249v-w155, funding

# Overlap with the graph (Postgres, read-only)
psql "$DATABASE_URL" -Atc "with p as (select distinct 'pmid:'||x id from unnest(string_to_array('<pmids>',',')) x)
  select count(*), count(n.node_id), count(distinct e.src) from p left join graph.nodes n on n.node_id=p.id
  left join graph.edges e on e.src=p.id and e.kind='mentions'"
#  -> LINCS non-center 280 / 72 / 0; IMPC (first 2,000) 1790 / 0 / 0; 4DN produced 101 / 40 / 15; 4DN used 10 / 8 / 2
```
