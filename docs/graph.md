# Graph model (`graph` schema)

A map of the node and edge kinds, built, in progress and planned, is in [`graph-map.html`](graph-map.html).

A clickable map of every source, the links it creates, and their status (built / in progress / planned) is in [`ecosystem-map.html`](ecosystem-map.html). Open it in a browser; it can export a standalone SVG.

One property graph over everything the ETL knows about CFDE's research impact:
awardee papers, the papers that cite them, the grants behind both, the datasets
papers mention (deposit or reuse), and the people and organizations involved.
Issue #87; dataset mentions come from #86.

The graph is built as parquet files (below) and loaded into Postgres as typed tables
`graph.n_<kind>` / `graph.e_<kind>`, with two views over them:

- `graph.nodes(node_id, kind, label, props jsonb)`
- `graph.edges(src, dst, kind, props jsonb)`

`props` is the rest of the kind's columns as JSON; on edges that includes the provenance
slots (`edge_id`, `primary_knowledge_source`, `knowledge_level`, `method`, `evidence`,
...), and an edge has one row per source and method. `load-pg` generates both views
from the LinkML schema (a `UNION ALL` over every kind), so a new kind appears in them
without a migration. The `graph.refresh()` materialized views of migrations 0039–0043
were retired by migration 0045 (#120); `graph.v_authorship`, `graph.v_grant_details`
(read by `flows.ror_match`) and the SQL helpers `graph.person_key()`, `org_name()`,
`org_country()`, `core_project()`, `reporter_org_affiliation()` (used by those views and
`analytics.program_deposits`) remain.

## Graph files

One parquet file per node kind and per edge kind (`cfde_atlas_etl.graph_build`, run by
`flows.graph_files` near the end of `flows.load_all`). DuckDB reads `raw.*` / `analytics.*` from Postgres (read-only)
and runs `sql/graph_build/`: `_macros.sql` (DuckDB ports of `graph.person_key()`,
`org_name()`, `org_country()`, `core_project()`), `shared/*.sql` (ports of
`graph.v_grant_details`, `v_funded_by`, `v_authorship`, `v_affiliation_org`), then
`nodes/<kind>.sql` and `edges/<kind>.sql` in schema order.

### Schema (LinkML)

[`sql/graph_build/cfde_graph.linkml.yaml`](../sql/graph_build/cfde_graph.linkml.yaml) is
the graph's [LinkML](https://linkml.io) schema. Node kinds are classes with
`is_a: Node` (identifier slot `node_id`, `id_prefixes`, an `id_scheme` annotation); edge
kinds are classes with `is_a: Edge` whose `src`/`dst` slots (`biolink:subject` /
`biolink:object`) are ranged on node classes in `slot_usage`, plus the
`EdgeProvenance` mixin. The kind is the class name in snake_case (`PiOf` -> `pi_of`),
columns are the base class's slots, the class's own, then the mixin's, and each slot's
range gives its DuckDB type (`graph_build.TYPES`; enums and node classes are VARCHAR).
Descriptions (a class's `slot_usage` wins over the slot's) become the output README and
the Postgres column comments. An edge kind's key is `unique_keys.edge_key`, default
(src, dst, primary_knowledge_source, method). Biolink mappings: paper ≡
`biolink:Publication`, dataset ≡ `biolink:Dataset`, authored ≡ `biolink:author`,
mentions ≡ `biolink:mentions`; person and org ~ `biolink:Agent` (Biolink has no person
or organization class), grant ~ `schema:Grant` (none in Biolink), and the other
predicates as `related_mappings`.

The build reads the schema as plain YAML and never imports linkml (about 90
dependencies). LinkML tooling lives in the `schema` extra; CI lints the schema:

```bash
uv run --extra schema linkml-lint -c sql/graph_build/linkml-lint.yaml sql/graph_build/cfde_graph.linkml.yaml
uv run --extra schema gen-json-schema sql/graph_build/cfde_graph.linkml.yaml   # or any other generator
```

### Edge provenance

Two routes to the same link (dataset -> grant from C2M2, from a DCC API, or inferred
from the deposit paper's grants) stay separate rows with the same edge kind, so they can
be compared: agreement, coverage, which route finds what. Every edge carries the
Biolink-style `EdgeProvenance` slots:

| slot | values |
|---|---|
| `primary_knowledge_source` | who asserts it: `nih:reporter`, `nih:icite`, `epmc`, `cfde-atlas:dataset_mentions`, `cfde-atlas:inferred`, `cfde:c2m2:<dcc>`, `dcc_api:<program>` (later `datacite`, ...) |
| `knowledge_level` | Biolink enum: `knowledge_assertion` (the source states it), `prediction` (matcher/heuristic), `logical_entailment` (derived), `observation`, `not_provided` |
| `agent_type` | Biolink enum: `automated_agent`, `text_mining_agent`, `manual_agent`, `data_analysis_pipeline`, `computational_model`, `not_provided` |
| `method` | how a match, label or derivation was made (`ror` \| `heuristic`, `heuristic-v1`, `deposit_paper-v1`); null when the source states the edge directly |
| `as_of` | latest `fetched_at` behind the row |
| `evidence` | JSON, when available: mention sentence/raw match, Europe PMC raw grant ids, the derivation path and papers |
| `edge_id` | md5 of the kind and the edge key (src, dst, kind-specific key columns, `primary_knowledge_source`, `method`) |
| `derived_from` | derived edges only: the `edge_id`s they rest on |

Today's edges: RePORTER and iCite links, Europe PMC grant and author lists are
`knowledge_assertion` / `automated_agent`; `affiliated` and `held_by` are `prediction`
(the org is a ROR or heuristic match); `mentions` is `prediction` / `text_mining_agent`
with the label method (`heuristic-v1`). RePORTER's CFDE and citing publication links are
one source (`nih:reporter`), so `funded_by` has one RePORTER row per link.

Derived edges are materialized as rows of their own, never merged into asserted ones.
The one derived kind so far is **`dataset_funded_by`** (dataset -> grant,
`cfde-atlas:inferred`, `logical_entailment`, method `deposit_paper-v1`): a paper that
deposits the dataset (`mentions`, relation `deposit`: asserted links and one label method,
see [#136](#reuse-classifier-136)) acknowledges the grant
(`funded_by`, any source). One row per (dataset, grant); `derived_from` lists every
supporting `mentions` and `funded_by` edge id, `evidence` the path and papers. Asserted
dataset -> grant routes land in the same kind with their own `primary_knowledge_source`
(#117): `cfde:c2m2:<dcc>` (collection -> `collection_defined_by_project` -> the project's
award; 4DN names it in the project name, SPARC in the project id) and `dcc_api:4dn` (the
experiment set's award). A grant with an asserted route has `cfde_data_producer = true`.
`sql/graph/04_route_comparison.sql` cross-tabulates a kind's links as asserted-only /
inferred-only / both, and per route.

Staged sources (#106) are read with `{{staged:<source>}}` in the build SQL, replaced by
the folder of the source's latest run; the manifest lists them under `staged_runs`.
`flows.fourdn` stages the 4DN experiment-set search (one call, about 3,400 released sets)
as `raw/4dn/<date>/experiment_sets.ndjson.gz`.

```
$GRAPH_OUT_DIR/<YYYY-MM-DD>/{nodes,edges}/<kind>.parquet + manifest.json
$GRAPH_OUT_DIR/latest -> <YYYY-MM-DD>     moved only when the checks pass
$GRAPH_OUT_DIR/README.md                  layout, kinds, columns, ids, provenance
```

`GRAPH_OUT_DIR` defaults to `/data/davsean/data/cfde-graph`. Checks: columns and types
match the schema, node ids unique (within and across kinds), edge keys unique,
`knowledge_level` / `agent_type` hold enum values, every edge endpoint is a node of the
declared kind. Edge files keep one row per source and method (`funded_by` from
`nih:reporter` and `epmc` separately), so dedupe on the edge key minus
`primary_knowledge_source` and `method` for one row per link. When several RePORTER
records of a grant share its latest fiscal year, the build takes the lowest
`project_num`.

```bash
uv run python -m cfde_atlas_etl.graph_build build     # build + check + move latest
uv run python -m cfde_atlas_etl.graph_build load-pg   # latest -> graph.n_<kind>, graph.e_<kind>, views
uv run python -m cfde_atlas_etl.graph_build check DIR
```

`load-pg` replaces the typed tables `graph.n_<kind>` / `graph.e_<kind>` in one
transaction (spec descriptions become column comments) and recreates the
`graph.nodes`/`graph.edges` views, which the chat app and MCP server read.

## Nodes

| kind | node_id | from | props |
|---|---|---|---|
| paper | `pmid:<pmid>` (else `epmc:<source>:<id>`) | `analytics.publications`, `raw.icite_citing_pubs`, `raw.epmc_papers`, `analytics.pubsearch_current`, [portal publication lists](#portal-curated-publication-lists-116), [PMC full text](#pmc-full-text-mentions-135) (papers with a full-text edge) | `pub_year`, `cfde_awardee`, `sources` |
| grant | `grant:<core project number>` | `raw.reporter_projects` (CFDE), `raw.reporter_citing_projects`, grant ids on Europe PMC records, C2M2 projects, the 4DN API | `cfde`, `activity_code`, `agency_code`, `organization`, `org_country`, `fiscal_year`, `cfde_data_producer` |
| dataset | `dataset:<identifier>` (`doi:…`, `mw:ST…`, `lincs:LDG-…`, `exrna:…`, `4dn:…`, `gtex:…`, `geo:GSE…`, `dbgap:phs…`, `bioproject:PRJ…`, `sra:SRP…`) | `raw.dataset_mentions`, every dataset-grade C2M2 collection (not GlyGen, IDG, Kids First, HMP), the 4DN API's sets, experiments and GEO/SRA/ENCODE records, CFDE programs' [repository datasets](#repository-datasets-114), every Metabolomics Workbench study and project and every SPARC dataset ([#98, #99](#metabolomics-workbench-and-sparc-deposit-records-98-99)) | `identifier`, `resource`, `in_c2m2`, `c2m2_dcc_id` |
| resource | `resource:<slug>` | the [program and center registry](#cfde-program-and-center-registry-130) (19 programs, Bridge2AI's `cm4ai` / `b2ai_voice`, 5 centers); `raw.dataset_mentions`; repositories (`dbgap`, `geo`, `bioproject`, `sra`) and CFDE programs (C2M2 DCC slug: `gtex`, `kidsfirst`, …) from repository datasets; programs named by [portal publication lists](#portal-curated-publication-lists-116) (`bridge2ai`, `smaht`, `udn`, `h3africa`, …) | `resource_type`, `program`, `homepage`, `drc_asset_types`, `drc_assets` |
| software | `software:github:<owner>/<repo>` (lower-cased) | [GitHub repositories](#github-repositories-131): grant-number topics and CFDE Workbench code assets | `stars`, `forks`, `last_push_at`, `license`, `topics` |
| person | `person:orcid:<ORCID>` when the author or contributor record has one, else `person:name:<last name> <first initial>` | authors (iCite, Europe PMC), RePORTER PIs, dbGaP requesters (name-keyed), dataset contributors | `orcid`, `method` (orcid \| name) |
| org | `org:ror:<id>` when ROR chose a match, else `org:<lower-cased name>` | author affiliations, RePORTER organizations, dbGaP requester institutions, `raw.ror_affiliation_match` (else the dbGaP run's own ROR matches) | `ror_id`, `country` |

## Edges

| kind | src → dst | kind-specific columns (besides the provenance slots) |
|---|---|---|
| cites | citing paper → CFDE awardee paper | — |
| funded_by | paper → grant | — (`primary_knowledge_source` `nih:reporter` \| `epmc`) |
| authored | person → paper | `position`, `n_authors`, `is_last` |
| affiliated | person → org | `paper`, `country` (one edge per paper; `ncbi:dbgap` rows: the requester's institution, `paper` null) |
| pi_of | person → grant | `nih_profile_id` |
| held_by | grant → org | `country` |
| mentions | paper → dataset | `relation` (deposit \| reuse \| mixed \| reference \| unclear), `sections`; also 4DN's own links (`dcc_api:4dn`: `produced_in_pub` = deposit, other `publications_of_set` = reuse); the deposit paper a Metabolomics Workbench or SPARC record names (`dcc_api:metabolomics`, `dcc_api:sparc`, relation `deposit`); the PMC full-text scan (`cdsci:pmc_fulltext`, `regex-v1`, [#135](#pmc-full-text-mentions-135)); the [reuse classifier](#reuse-classifier-136) (`cfde-atlas:reuse_classifier`, `clef-flash-v1`: `use_type`, `relation`, `attribution_probability` and probabilities) |
| hosted_by | dataset → resource | — |
| dataset_funded_by | dataset → grant | asserted by C2M2 / the 4DN API / exRNA / Metabolomics Workbench funding statements, or derived from deposit papers (see [Edge provenance](#edge-provenance)) |
| same_as | name-keyed person → ORCID-keyed person | `n_orcids` (see [People](#people)) |
| part_of | dataset → dataset | 4DN experiment → experiment set, experiment set → GEO/SRA/ENCODE record; GEO series / SRA study → BioProject, SubSeries → SuperSeries (`ncbi:geo`, `ncbi:sra`) |
| attributed_to | dataset → resource (program) | repository dataset → CFDE program, one row per seed route (`method`) |
| created | person → dataset | HuBMAP / SenNet contributors, DataCite creators, exRNA PIs ([DCC deposit records](#dcc-deposit-records-118)), SPARC contributors |
| derived_from | dataset → dataset | HuBMAP / SenNet processing provenance (`evidence.creation_action`); SPARC `IsDerivedFrom` |
| uses | paper → resource | `consortium`; a program's curated publication list includes the paper ([#116](#portal-curated-publication-lists-116)) |
| mentions_resource | paper → resource (program) | `sections`, `names`; the paper's PMC full text names the program ([#135](#pmc-full-text-mentions-135)); the [reuse classifier](#reuse-classifier-136)'s `use_type` / `relation` per pair |
| requested_access | person → dataset (dbGaP study) | `project_title`, `approval_date`, `request_status`, `organization`, `dbgap_version`; one row per published request ([dbGaP requesters](#dbgap-approved-requesters-115)) |
| software_funded_by | software → grant | a repo topic equals the core project number (`github`, method `topic`) ([#131](#github-repositories-131)) |
| software_attributed_to | software → resource (program, center) | the DCC lists the repo as a CFDE Workbench code asset (`cfde:drc`), or derived: the repo's grant is a program or center grant (`program_grant-v1`) |
| resource_funded_by | resource (program, center) → grant | the registry's grants, `evidence.role` dcc \| cfde_engagement \| center ([#130](#cfde-program-and-center-registry-130)) |

## Repository datasets (#114)

CFDE programs' datasets in NIH repositories: dbGaP studies (`dataset:dbgap:phs000424`,
version stripped), GEO series, BioProject and SRA studies. GTEx `phs000424` alone is
about 40% of external reuse papers (docs/reuse/cfde-dataset-inventory.md).

- **Stage** (`scripts/stage_lake.py repo_datasets`, the weekly [lake stage](#pmc-full-text-mentions-135)
  in the cdsci-lake environment; the lake boundary of #106): the seed routes of `experiments/reuse/build_seed.py` over the
  lake (RePORTER, omicidx, Europe PMC annotations, iCite) and atlas C2M2, plus the Data
  Citation Corpus v4.1, written to `<DATA_DIR>/raw/repo_datasets/<date>/` with the lake
  snapshot id and table `snapshot_version`s in the manifest. The build reads only those
  files (`shared/50_repo_datasets.sql`).
- **Nodes**: tier-1, non-excluded seed accessions (the "GEO DCC" slice and the exRNA
  parent-cohort xrefs are excluded), plus one hop of `part_of` partners (the BioProject or
  SuperSeries of a seed GSE/SRP). Papers linked to them are added as `paper` nodes (iCite
  title and year). HMP's C2M2 SRA samples and runs are not mapped to studies.
- **attributed_to** dataset → `resource:<program>`, `method` = seed route: `r1_c2m2`
  (`cfde:c2m2:<dcc>`, knowledge_assertion), `r2_link` (the repository links the accession
  to a program-funded paper), `r3_grant` (program grant number in the record text),
  `r4_dbgap_name` (dbGaP study named for the program); the last three are
  `cfde-atlas:repo_datasets` predictions.
- **mentions** paper → dataset, one row per route: `epmc` (Europe PMC annotations),
  `datacite:mdc` with `method` = the corpus source (`eupmc` text mining, `czi` model), both
  predictions with no relation label; and the repository's own paper links (`ncbi:geo`,
  `ncbi:bioproject`, `ncbi:sra`; omicidx `publication_accession_linkage`) as
  `knowledge_assertion` with relation `deposit`, so they also feed `dataset_funded_by`
  (deposit_paper-v1).
- **part_of** (`ncbi:geo`, `ncbi:sra`) and **hosted_by** dataset → `resource:<repository>`.

`sql/graph/05_repo_datasets.sql` counts datasets, deposits (accessions collapsed onto
their BioProject) and papers per program × repository × route.

## DCC deposit records (#118)

`flows.dcc_deposits` stages four sources (sequential requests, no credentials):

| staged source | from | rows (2026-12-10) |
|---|---|---|
| `hubmap_entities` | HuBMAP search API, datasets + collections (`search_after` paging; contributor emails and file lists left out) | 11,872 |
| `sennet_entities` | SenNet search API, same | 9,244 |
| `datacite_dcc` | DataCite DOIs of `psc.hubmap`, `psc.sennet`, `datacite.gtex` | 43,131 |
| `exrna` | exRNA Atlas `studiesGrData.json`, one record per analysis (`EXR-…-AN`) | 92 |

```bash
uv run python -m cfde_atlas_etl.flows.dcc_deposits [hubmap sennet datacite exrna]
```

The build (`shared/52_dcc_deposits.sql`) adds:

- **dataset** nodes for every published HuBMAP / SenNet dataset and collection, keyed by
  DOI (`dataset:doi:10.35079/hbm…`, as C2M2 and the mentions are) or, for processed
  datasets without one, by portal id (`dataset:hubmap:HBM…`, `dataset:sennet:SNT…`);
  retracted datasets are left out. exRNA analyses and studies (`dataset:exrna:EXR-…-AN`,
  `…-ST`) and the GEO / dbGaP / BioProject / SRA records they name.
- **created** person → dataset, `knowledge_assertion`: portal contributors
  (`dcc_api:hubmap`, `dcc_api:sennet`), DataCite creators of the portal's published DOIs
  (`datacite`), the exRNA PI (`dcc_api:exrna`, name-keyed). People are ORCID-keyed when
  the record has an ORCID: 732 of 763 people, 375 of them also graph authors.
- **derived_from** dataset → dataset from `immediate_ancestor_ids` (Central Process,
  Multi-Assay Split, Lab Process): roll a processed dataset up to the primary one a paper
  cites.
- **part_of**: HuBMAP dataset → collection, HuBMAP dataset → its dbGaP study (733; the SRA
  experiment is in `evidence`), exRNA analysis → its study and its GEO / dbGaP / SRA
  records. SenNet's search index doesn't list collection members.
- **dataset_funded_by** exRNA analysis → grant (`dcc_api:exrna`, 85 analyses), and
  **mentions** exRNA reference → analysis (relation `deposit`, 28), which also feeds
  `deposit_paper-v1`. exRNA analyses: 70 grant links asserted only, 133 inferred only, 15 both.

GTEx's 26,858 DataCite DOIs are staged but not graph nodes: they are per-file records
(CRAI indexes etc. titled by sample id), not datasets. HuBMAP / SenNet DataCite DOIs carry
no funding or related identifiers.

**Why DataCite lists more DOIs than C2M2** (HuBMAP 9,103 vs 8,155; SenNet 7,170 vs 4,618).
DataCite matches the portals almost exactly: every SenNet DOI is a portal dataset or
collection; HuBMAP adds 152 DOIs the public search index lacks (96 PhenoCycler datasets
of 2026 not yet public, and assay-type "Standard" records). C2M2 is a snapshot: the
HuBMAP and SenNet submissions are dated 2026-09-24/25, and every C2M2 DOI is in the
portal (but 2). The gap is datasets published after the snapshot (HuBMAP 471 since
2026-10-10; SenNet 2,553, all of 2026), HuBMAP's 222 retracted datasets (DOIs stay
registered), 96 HuBMAP Central / Lab Process datasets that have DOIs, and a few
collections (HuBMAP 2, SenNet 3).
## dbGaP approved requesters (#115)

dbGaP publishes, per study, the public list of approved data access requests (study page
→ "Download list of all approved requesters"): requester ("Last, First"), institution,
project title, approval date, status (`approved` = active, `closed`, `expired`,
`rejected`) and the public and technical research use statements. They count
investigators using controlled-access CFDE data without needing a paper (#82).

- **Stage** (`flows.dbgap_requesters`, in `load_all` before the graph build): every
  dbGaP study among the [repository datasets](#repository-datasets-114) (62 studies;
  the latest version from `study.cgi`, then `GetAuthorizedRequestDownload.cgi`, ~2
  requests/s), written as published to `<DATA_DIR>/raw/dbgap_requesters/<date>/`
  (`studies`, `requests`, `ror_matches`). Four Kids First files carry junk before the
  header; `phs002577` answers `study_not_found` (`header_offset` −1 in `studies`).
  Distinct affiliations are matched against ROR after spelling out NIH abbreviations
  (`MED`, `CTR`, `UNIV`, … ROR reads `MED` as an acronym) and decoding HTML entities;
  the previous run's matches are reused when the query string is unchanged.
- **requested_access** person → `dataset:dbgap:phs…`, one row per request
  (`ncbi:dbgap`, knowledge_assertion, manual_agent: a DAC approved it); `evidence` has
  the requester as published and both research use statements.
- **Requesters** are name-keyed `person:name:<last> <first initial>` nodes, like iCite
  authors, so loose identity goes through `same_as`: the requester's institution is an
  **affiliated** edge (`ncbi:dbgap`, `paper` null, ROR or, unmatched, the whole
  lower-cased string), which feeds `institution_overlap-v1` (name + institution).
- `sql/graph/06_dbgap_requests.sql` (requests, requesters, institutions per program
  and year), `07_dbgap_institutions.sql` (top institutions), and
  `08_dbgap_requester_authors.sql` (requesters who author a paper mentioning the same
  study, strict / strict + same org / loose identity) via `scripts.graph_pgq`.

Build 2026-12-10: 4,779 requests (GTEx 3,039, Kids First 1,441, HMP 137, exRNA 120,
HuBMAP 42; 1,942 approved, 2,366 closed, 305 expired, 166 rejected) from 2,564 name-keyed
requesters, +889 person nodes, +379 org nodes, +2,873 `affiliated` rows (2,051 ROR, 822
heuristic). `same_as` gains 244 `orcid_author_record` rows (requester name keys that had
no node before) and 84 `institution_overlap-v1` rows. Requesters who author a paper
mentioning the same study: 250 of 2,564 strict (9.8%), 117 strict with the same
institution, 409 loose (16.0%); GTEx 245 / 394 of 2,232.

Limits: ROR's matcher still makes confident mistakes on company names (`MODERNA
THERAPEUTICS, INC.` → NA Vaccine Institute); the name key collides for common names, so
use `strict_org` or the ORCID route for counts that matter.

## Portal-curated publication lists (#116)

Programs curate "papers using our data". The ID scan can't see most of this reuse (papers
order KOMP mice or cite "LINCS L1000", not an accession), and the lists are ground truth
for the reuse classifier. One staged source per list, `<program>_publications`, with
`records.ndjson.gz` (the list as fetched, whole) and `uses.ndjson.gz` (the edge rows):

```bash
uv run python -m cfde_atlas_etl.flows.portal_publications             # all five
uv run python -m cfde_atlas_etl.flows.portal_publications lincs hubmap # some
```

| list | source | rows → `uses` | `consortium` |
|---|---|---|---|
| `impc` | IMPC publications API, `status = reviewed` only (false positives and pending dropped); evidence: alleles, their projects (KOMP, EUCOMM, …) and the KOMP allele symbols. `komp_allele` = the paper used a KOMP-made allele (symbol contains `(KOMP)`): reports choose loose (all IMPC papers) or strict (`komp_allele`). The API has no production or phenotyping center fields, so there is no center test | paper → `resource:komp2` (KOMP2 is the Common Fund partner; its portal is IMPC's) | `consortiumPaper` |
| `lincs` | LINCS `api/v1/publications`; evidence: activity flags (dataAnalysis, signatureGeneration, …) | paper → `resource:lincs` | `centerPub` |
| `cfde_workbench` | records embedded in `cfde.cloud/info/publications`, one row per DCC tag; evidence: landmark, R03 grant numbers, keywords. Records with no DCC tag (R03- or center-only) give no row | paper → `resource:<dcc slug>` | null |
| `hubmap` | HuBMAP `Publication` entities; evidence: HuBMAP id, collection DOI, number of ancestor entities | paper → `resource:hubmap` | null |
| `kidsfirst` | Kids First portal posts (title and abstract only), matched to Europe PMC by exact normalized title (`method` `epmc_title_exact-v1`, `prediction` / `automated_agent`); `title_matches.ndjson.gz` caches the matches between runs | paper → `resource:kidsfirst` | null |

All edges are `primary_knowledge_source` `dcc_api:<list>`; the lists that give a PMID or
DOI are `knowledge_assertion` / `manual_agent`. A paper without a PMID is looked up in
Europe PMC by DOI and keyed by its PMID or Europe PMC id (`epmc:PPR:…` for preprints);
papers Europe PMC doesn't know are counted in the run's manifest (`dois_looked_up`,
`dois_resolved`) and get no edge. Listed papers become paper nodes (title and year from
the list, else Europe PMC) with source `<list>_publications`; they get no new iCite or
RePORTER enrichment. Resource-level only: HuBMAP's ancestor datasets and IMPC's alleles
stay in `evidence`.

Every list is an optional source in the build (`{{staged?:<list>_publications}}`): a list
whose API fails keeps its previous run (the flow logs the failure and fails only if every
list fails), and a list with no run at all adds no rows (warning in the log, `skipped: no
staged run` in the manifest's `staged_runs`), so one dead API never breaks `load_all`.
IMPC edges also carry `allele_projects` (KOMP, KOMP-CSD, EUCOMM, …).

2026-12-10:

| list | records | papers with an edge | new paper nodes | CFDE-awardee papers | outside |
|---|---|---|---|---|---|
| lincs | 537 | 520 (33 of 48 DOI-only resolved) | 370 | 17 | 295 |
| kidsfirst | 340 | 331 (333 of 340 titles matched) | 216 | 10 | — |
| cfde_workbench | 107 | 64 (80 rows over 19 DCCs; 8 of 9 DOI-only resolved) | 19 | 31 | — |
| hubmap | 16 | 16 | 3 | 3 | — |
| impc (**partial**: page 0 only, 1,000 of 13,551 records; API 503 since) | 1,000 (861 reviewed) | 861 (246 with a KOMP allele) | 860 | — | 816 (237 strict) |

`sql/graph/05_curated_vs_mined_reuse.sql` compares each list with the dataset mentions,
per resource (`mentioned`: the full-text scan finds the paper mentioning one of the
resource's datasets; `any_route`: any `mentions` edge, repository links included):

| list → resource | curated | any_route | mentioned | of those reuse/mixed | scan's reuse/mixed papers | not on the list |
|---|---|---|---|---|---|---|
| lincs → lincs | 520 | 60 | 2 | 0 | 2 | 2 |
| kidsfirst → kidsfirst | 331 | 39 | 0 | 0 | 0 | 0 |
| impc → komp2 | 861 | 0 | 0 | 0 | 0 | 0 |
| hubmap → hubmap | 16 | 8 | 7 | 3 | 10 | 7 |
| cfde_workbench → metabolomics | 8 | 3 | 3 | 0 | 179 | 179 |
| cfde_workbench → 4dn | 3 | 0 | 0 | 0 | 82 | 82 |

The lists and the scan barely overlap: almost every listed paper is invisible to the ID
scan (LINCS 518 of 520, Kids First and IMPC all), and the scan's reuse papers are almost all
missing from the lists. The lists are mostly reuse the scan can't see, not a check on its
labels; only HuBMAP's 7 overlapping papers say anything about label precision.

## Metabolomics Workbench and SPARC deposit records (#98, #99)

Each repository's own record of every deposit: a complete deposit count, depositors and
funders straight from the source, and the deposit paper the depositor names (ground truth
for the heuristic `deposit` label). Two staged sources, polite and cached:

```bash
uv run python -m cfde_atlas_etl.flows.mw_studies   # ~2 min weekly; ~8 min cold
uv run python -m cfde_atlas_etl.flows.pennsieve    # ~3 min
```

| staged file | content | rows (2026-12-10) |
|---|---|---|
| `metabolomics_workbench/studies` | REST summary of every public study + its mwTab header (verbatim and parsed: PROJECT_ID, PR:/ST:INSTITUTE, PR:FUNDING_SOURCE, publication fields), and the DOIs / PMIDs / PMCIDs / NIH award strings found in it. Headers are re-fetched only for new or revised studies (`version`, `revision_no`, `release_date`). | 4,771 |
| `metabolomics_workbench/project_dois` | DataCite DOIs under 10.21228; the title names the project or study | 8,839 |
| `metabolomics_workbench/publications`, `pennsieve/publications` | publication ids as Europe PMC resolves them (PMID, else Europe PMC id) | 114, 149 |
| `metabolomics_workbench/ror` | institute strings matched by ROR's affiliation API (`sources.ror.match`) | 1,048 |
| `pennsieve/datasets` | every public Pennsieve dataset, full Discover JSON, `sparc` flag | 696 (421 SPARC) |
| `*/deposits.parquet` | one row per study / SPARC dataset: the issue's `analytics.mw_deposits` and `analytics.sparc_deposits` | 4,771 / 421 |

`mw_studies/deposits.parquet`: project, project and study DOIs, institute with ROR id and
country, contact, funding statement, NIH core projects and ICs, `funder_class` (`nih`: an
award number parsed; `nih_no_award_id`: NIH or an IC named; `other`; `none_stated`), dates,
license, the paper node ids. `pennsieve/deposits.parquet`: DOI, dates, organization, owner
(ORCID), contributor counts, the NIH SPARC sponsorship flag, publication DOIs by DataCite
relationship type, the IsDescribedBy paper node ids.

The build (`shared/50_deposit_records.sql`) adds, all `knowledge_assertion`:

- **dataset** nodes for every MW study (`dataset:mw:ST…`) and project (`dataset:mw:PR…`),
  every SPARC dataset (`dataset:doi:10.26275/…`) and the DOIs SPARC datasets derive from.
- **mentions**, relation `deposit`: 143 study → paper pairs (103 papers, 139 studies) from
  `dcc_api:metabolomics` and 178 (128 papers, 171 datasets) from `dcc_api:sparc`; they feed
  `deposit_paper-v1`. `method` says how the paper was found (null: the record gives the
  PMID; `doi-epmc` / `pmcid-epmc`: Europe PMC resolved it).
- **dataset_funded_by** MW study → grant from the NIH award numbers in PR:FUNDING_SOURCE
  (`dcc_api:metabolomics`, 1,058 links, 482 studies). For MW studies: 902 links asserted
  only, 3,099 inferred only, 156 both.
- **part_of** MW study → project (4,416; 355 older mwTab headers carry no PROJECT_ID).
- **created** SPARC contributor → dataset (`dcc_api:sparc`, 2,939, 2,121 ORCID-keyed) and
  **derived_from** SPARC dataset → dataset (`IsDerivedFrom`, 49).
- **hosted_by** for all of them (`resource:metabolomics`, `resource:sparc`).

What the records hold (2026-12-10):

- MW: 4,771 studies in 2,848 projects; 3,910 institutes matched to ROR (645 orgs, 58
  countries, 1,426 studies outside the US). Funding: 482 studies name an NIH award, 226
  name NIH without one, 422 other funders, 3,641 none (PR:FUNDING_SOURCE is optional).
  Only 490 studies list a publication, 155 with an id (DOI, PMID or PMCID); free-text
  citations without one aren't matched.
- SPARC: 172 of 421 datasets have an IsDescribedBy paper, 171 resolved; 149 carry the NIH
  SPARC Program sponsorship.
- Against the heuristic labels, at the same (paper, dataset) pair: the full-text scan
  finds 10 of 143 MW pairs (all labeled `deposit`) and 15 of 178 SPARC pairs (7
  `deposit`). Most stated deposit papers aren't open access in Europe PMC or cite the
  project id or DOI rather than the study; roll up through `part_of` before scoring.

Not done: SPARC version DOIs (Pennsieve mints one per version; older ones mentioned in
papers don't join the dataset node) and Pennsieve download metrics.

## CFDE program and center registry (#130)

`src/cfde_atlas_etl/cfde_programs.yaml` is the one list of CFDE-partnered programs: the 19 on
[cfde.cloud/info/dcc](https://cfde.cloud/info/dcc) (checked 2026-12-10) and the 5 centers on
[cfde.cloud/info/centers](https://cfde.cloud/info/centers) (DRC, KC, CWIC, TC, ICC; the sixth
"center", the DCCs, are the programs). Per program: the `resource:<id>` node (the C2M2 DCC
slug where there is one, so existing ids stay), CFDE Workbench name, C2M2 slugs, portals
(KOMP2's is the IMPC portal), grants (`dcc`, `cfde_engagement`) and name variants. The graph,
`program_users` (its ids must be registry ids), `experiments/reuse` and
`scripts/stage_lake.py` (program grant sets, full-text program names) read it. A2CPS, NPH and SMaHT are new:
none has C2M2 or DRC assets yet; their repository datasets appear after the next
`stage_lake.py repo_datasets` run.

`flows.cfde_programs` (in `load_all`) stages the registry with the Workbench's
`current_dccs.tsv` / `current_centers.tsv` and the RePORTER records of the registry grants
(source `cfde_programs`), and warns when the two pages list programs or centers the registry
doesn't have, or drop ones it does (`meta.drift` in the manifest).

Programs also carry `archived`, `last_cf_support_fy` and `data_type` (#151).
Resource columns: `resource_type` (program \| program_component \| center \| repository),
`program`, `homepage`, and the [integration matrix](https://cfde.cloud/data/matrix):
`drc_asset_types` (asset types with at least one live asset in `analytics.drc_dcc_assets`,
which reproduces the matrix's filled cells) and `drc_assets` (counts per type).
`resource_funded_by` (44 edges: 29 dcc, 10 cfde_engagement, 5 center) lets papers and tools
attribute to a center or program through the grants they acknowledge (`funded_by`): e.g. 29
papers acknowledge the DRC's grant, 12 the ICC's, 30 A2CPS's data center, 12 SMaHT's.

## PMC full-text mentions (#135)

Our own scan of the PMC open-access full text (about 8.9M articles in cdsci-lake), for the
identifiers and program names Europe PMC does not annotate (portal ids: Metabolomics Workbench
`ST`/`PR`, 4DN, LINCS `LDG-`, exRNA `EXR-`, HuBMAP `HBM`, SenNet `SNT`, the DCC DOI prefixes).

- **Lake models** (seandavi/cdsci-lake `transform/models/pmc/`, rebuilt per PMC release):
  `pmc.accession_mention` (repository accessions and DCC ids) and `pmc.name_mention` (a
  250-name dictionary), one row per occurrence, with anchors that survive a PMC reload (W3C
  Web Annotation selectors, #106): `pmcid`, `section_type`, `passage_sha` (sha256 of the
  NFC-normalized, whitespace-collapsed passage text, 16 hex), `start`/`end` in that text,
  `exact`/`prefix`/`suffix` (32 characters) and `sentence`, and `quote_sha` (sha256 of `exact`).
- **Stage** (`scripts/stage_lake.py`, `systemd/cfde-atlas-etl-lake.{service,timer}`, Sunday
  01:00 before `load_all`): `repo_datasets` (#114), then `pmc_fulltext_mentions`, the CFDE slice:
  accession mentions of the `repo_datasets` datasets and every DCC portal id, program names of
  `PMC_PROGRAMS` with a `judgment`, and the papers (PMID, DOI, title, year from iCite, license
  from `lake.pmc.documents`). The manifest has the lake snapshot, the PMC release and the
  mention tables' last builds (`lake_ops.run`).
- **Ambiguous acronyms** (SPARC, HMP, LINCS, IDG, Pharos, TCRD, KOMP, SCGE, ERCC, GlyGen,
  NMDR, UDN, Kids First, CHoRUS): the lake matches them case-sensitively; the stage keeps one
  when its sentence has a program context word (`context`) or the paper also has one of the
  program's unambiguous names (`full_name_in_paper`), and never when the sentence has the
  other meaning (`other_meaning`: osteonectin, GROMACS LINCS, ERCC spike-ins, comet assay,
  Glygen Corp tips, ...). Rejected rows stay in the staged file (`no_context`,
  `other_meaning`).
- **Anchor kinds** (#152): every program mention has a `kind`. `name` and `url` are the
  program's own names and web addresses. `umbrella_alias` is a broader resource the program
  is part of: IMPC / International Mouse Phenotyping Consortium / mousephenotype.org for
  KOMP2, and the Connectivity Map / CMap / CLUE for LINCS (kept only with L1000 / clue.io /
  LINCS context, since the 2006 Connectivity Map predates LINCS). An umbrella name never
  counts as the program's full name. `accession` is a DCC portal id that identifies one
  program (MW study/project, 4DN, LINCS LDG, exRNA, HuBMAP, SenNet ids and DOI prefixes);
  Metabolomics Workbench ST/PR ids count only when they are real MW ids (the
  `metabolomics_workbench` staged record), because the pattern also matches DoD grant numbers
  and catalog numbers. Pennsieve DOIs are left out (Pennsieve hosts more than SPARC).
  `mentions_resource` evidence carries the edge's `kinds`. Precision (2026-12-14, 20 random
  judged-in papers per kind, agent read): IMPC full name and URL 20/20; bare IMPC 14/20 before
  it became ambiguous (invasive micropapillary carcinoma), 19/20 after; Connectivity Map
  family 20/20; accessions 6/20 before the MW id check, 20/20 after.
- **CFDE tools** (#153): the same stage writes `tool_mentions.parquet`, one row per tool of
  `CFDE_TOOLS` and paper; `flows.tool_papers` loads it, and `analytics.cfde_tool_use_by_year`
  counts Methods-section papers per tool and year, CFDE awardee papers apart. Not in the graph.
  Lake of 2027-01-01, papers naming the tool in Methods / anywhere, awardee papers excluded:
  Enrichr 10,954 / 13,832, Harmonizome 530 / 1,344, DrugCentral 179 / 413, GlyGen 43 / 155,
  SigCom LINCS 24 / 67, Playbook Workflow Builder 0 / 3, Data Distillery 0 / 1, CFDE Workbench
  0 / 0. "Is it this tool?", random Methods papers read by an AI (Wilson 95%): Enrichr,
  Harmonizome, DrugCentral and GlyGen 25/25 each (0.87-1.00), SigCom LINCS 31/31 (0.89-1.00),
  and all 6 Methods papers of the three platform tools. Before the exclusions Enrichr had 24/25
  (normR's `enrichR()`) and GlyGen 21/25 (Glygen Corp cartridges and tips). This checks the
  name, not use: GlyGen in particular is often described rather than used. Papers that only
  cite a tool's article are missed. Not counted: Reveal and CFDE Cloud Workspace (ordinary
  words), and CFDE Knowledge Center, PerturbSeqr and bio.autorxiv (at most one paper each).
- **Graph**: `mentions` paper → dataset (`cdsci:pmc_fulltext`, `prediction` /
  `text_mining_agent`, method `regex-v1`, no relation label) for datasets that are already
  nodes, and the new kind `mentions_resource` paper → `resource:<program>` for program names.
  `evidence` = `{pmcid, license, n_mentions, anchors}` with up to 10 anchors; an anchor's text
  (`exact`, `prefix`, `suffix`, `sentence`) is filled only when the article is CC BY or CC0
  (#106: NC licenses undecided, author manuscripts, `NO-CC CODE` and ND never); `passage_sha`,
  offsets and `quote_sha` are always there. Paper nodes are added only for papers with one of
  these edges (source `pmc_fulltext`), which is why paper nodes are built after dataset and
  resource nodes.

```bash
cd ~/Documents/git/cdsci-lake && set -a && . ~/Documents/git/cfde-atlas-etl/.env && set +a
CU_OPENALEX_LAKE_BACKEND=postgres uv run python ~/Documents/git/cfde-atlas-etl/scripts/stage_lake.py
uv run python -m cfde_atlas_etl.scripts.graph_pgq --query 09_fulltext_routes   # back in this repo
```

Development build 2026-12-10 (models run on a local copy of the 2026-06 passages; the lake
holds 2026-10): `mentions` gains 7,755 rows (5,515 papers, 3,537 datasets; 4,923 with
publishable text), `mentions_resource` 53,962 (GTEx 32,306, HMP 9,664, LINCS 3,355, KOMP2 2,649,
Metabolomics 1,901, 4DN 1,042, ...; programs are the #130 registry's), and paper nodes go from
35,320 to 78,660 (43,340 known only from the full text, almost all through `mentions_resource`).

Precision of the kept ambiguous mentions, 50 random kept mentions per name, judged by
reading the sentence: SPARC 50/50 (43/50 before the other-meaning list gained osteogenic
marker words), HMP 48, LINCS 50, IDG 50, Pharos 50, TCRD 49, KOMP 50, SCGE 50, ERCC 48,
GlyGen 50, NMDR 50, Kids First 49, CHoRUS 12/12 (all kept). Case alone (the lake
table, no context) for names outside the CFDE slice: ENCODE 50/50; bare MIMIC 27/50 and TARGET
20/50 (SEM "MIMIC models", miRNA mimics, ON-TARGET siRNA, trials), so the lake model matches
them only in full forms (MIMIC-II/III/IV, MIMIC-CXR, Medical Information Mart for Intensive
Care; Therapeutically Applicable Research to Generate Effective Treatments, TARGET
program/initiative/data): MIMIC 50/50, TARGET 49/50 (one rice "TARGET data" assay).

`sql/graph/10_program_use.sql` (#152): by funding group (CFDE R03, other CFDE awardee,
independent), papers that **reuse** a program's data, how many reuse two or more programs, and
papers that **deposit** data into a program's resources. Reuse and deposit are separate
outcomes: a lab putting its own data into Metabolomics Workbench contributes to the program but
doesn't reuse Common Fund data. A (paper, program) pair is reuse when the classifier labels the
program pair reuse/mixed, or a dataset pair whose dataset is the program's (`hosted_by` or
`attributed_to`; attribution yes where asked); deposit the same way with relation deposit, plus
asserted deposit links. Only program resources count; components count as their program.

Build 2027-01-01 (reusing / reusing 2+ / depositing / deposit only):

| group | reusing | reusing 2+ | depositing | deposit only |
|---|---|---|---|---|
| R03 | 56 | 13 (23.2%) | 7 | 6 |
| other CFDE awardee | 42 | 15 (35.7%) | 94 | 90 |
| independent | 36,809 | 616 (1.7%) | 2,875 | 2,690 |

Builds before #162 gave R03 52 / 12, other awardee 39 / 13 and independent 36,843 / 620: about
4,600 full-text papers without a PMID in PMC were in the graph twice, and their mentions didn't
meet their grants.

In the 2026-12-14 build, without umbrella aliases, reuse is R03 49 / 12 and independent 36,268 / 462 (1.3%). Most
"other CFDE awardee" papers deposit rather than reuse: about 140 of them are linked to one
award (the Biomedical Data Commons Workbench OT2), mostly labs that deposited into Metabolomics
Workbench. Compare R03 with independent work for a like-for-like reuse comparison.
About 12% of program-level reuse labels are really mentions (gold-v1, `docs/reuse/classifier.md`;
R03 14 of 14 correct), so the independent reuse counts are somewhat high.

`sql/graph/11_reuse_after_support.sql` (#151): reuse papers published up to and after the
program's last year of Common Fund support, and reuse by kind of data. Build 2027-01-01, programs
whose support has ended (`last_cf_support_fy`) and that have 20 or more reuse papers:

| program | last supported FY | reuse papers | through that year | after it | % after |
|---|---|---|---|---|---|
| HMP | 2015 | 1,923 | 316 | 1,602 | 83.5 |
| GTEx | 2017 | 30,984 | 1,225 | 29,679 | 96.0 |
| LINCS | 2019 | 2,523 | 324 | 2,188 | 87.1 |
| KOMP2 | 2020 | 774 | 282 | 486 | 63.3 |
| GlyGen | 2021 | 41 | 1 | 40 | 97.6 |
| Metabolomics | 2021 | 321 | 73 | 248 | 77.3 |
| exRNA | 2022 | 50 | 23 | 27 | 54.0 |
| IDG | 2023 | 99 | 52 | 47 | 47.5 |
| 4DN | 2024 | 408 | 238 | 168 | 41.4 |
| HuBMAP | 2025 | 225 | 183 | 42 | 18.7 |
| Kids First | 2025 | 151 | 127 | 23 | 15.3 |

By kind of data: sequencing 33,404 papers (GTEx alone 30,984), non-sequencing 3,753, multimodal
atlas 265. Read the share after support with care: it grows with the years since support ended,
papers appear a year or more after the work, and some programs continued on other NIH money
(Kids First moved out of the Common Fund, it did not end). `archived`, `last_cf_support_fy` and
`data_type` are in `cfde_programs.yaml`; each year cites its Congressional Justification rows.
`data_type` is our grouping, not NIH's.

`sql/graph/12_provenance_citation.sql` (#154): of the papers that reuse a program's data, the
share that say **which** data, by a dataset identifier of the program (accession, portal id, DOI,
dbGaP phs number) or a numbered data release (GTEx and IMPC only; the other programs' version
strings are mostly software versions). CFDE-funded and independent papers apart, per year.
Build 2027-01-01, programs with 100 or more independent reuse papers:

| program | independent papers | say which data | CFDE-funded papers | say which data |
|---|---|---|---|---|
| GTEx | 30,924 | 21.9% | 48 | 52.1% |
| LINCS | 2,487 | 6.2% | 30 | 6.7% |
| HMP | 1,921 | 3.4% | 0 | |
| KOMP2 | 763 | 4.7% | 10 | 40.0% |
| 4DN | 375 | 66.7% | 13 | 38.5% |
| Metabolomics | 291 | 60.1% | 9 | 66.7% |
| HuBMAP | 195 | 12.3% | 9 | 11.1% |
| Kids First | 137 | 38.7% | 10 | 80.0% |

- **The CFDE-funded groups are small**; only GTEx and LINCS have 30 papers or more.
- **0% can mean "not measurable".** We recognize few or no identifiers for GlyGen, IDG, Bridge2AI,
  SMaHT and A2CPS, so their zeros say nothing about the papers.
- **4DN and Metabolomics Workbench rates run high**, because a paper can be found through the
  identifier itself: citing one helps it into the denominator.
- Only the scanned full text counts, not supplementary files, so a rate is a floor.

Checked by an AI reading the text, 2027-01-01: identifier hits 30 of 30 cite the program's data;
GTEx release hits 54 of 55 (the miss read another tool's "version 3.0"; release 3 is no longer
matched) and IMPC 19 of 20 (an Ensembl release; now excluded). Of 70 misses read in the full text
(37 GTEx, 12 KOMP2, 11 LINCS, 10 HMP), one cited program identifiers we don't have (HMP
reference-genome BioProjects).

`sql/graph/09_fulltext_routes.sql`: papers mentioning a resource's datasets (hosted_by, or
attributed_to for repository datasets), per route: the full-text scan, Europe PMC annotations
(`epmc`), the Data Citation Corpus (`mdc`), and the #86 Europe PMC search + JATS scan; plus
papers naming the program (`names_program`). Development build:

| resource | papers | fulltext | epmc | mdc | epmc_search_jats | fulltext_only | epmc_only | mdc_only | fulltext_and_epmc | names_program |
|---|---|---|---|---|---|---|---|---|---|---|
| geo | 3,243 | 2,475 | 1,778 | 864 | 0 | 1,183 | 615 | 73 | 1,083 | — |
| gtex | 2,323 | 1,644 | 1,537 | 1,385 | 0 | 619 | 181 | 39 | 897 | 32,306 |
| metabolomics | 2,107 | 1,480 | 114 | 46 | 1,368 | 620 | 43 | 4 | 63 | 1,901 |
| dbgap | 1,925 | 1,344 | 1,319 | 1,267 | 0 | 487 | 95 | 26 | 764 | — |
| 4dn | 1,293 | 1,003 | 597 | 292 | 122 | 470 | 204 | 21 | 371 | 1,042 |
| lincs | 470 | 358 | 268 | 145 | 5 | 150 | 85 | 13 | 170 | 3,355 |
| exrna | 406 | 305 | 248 | 149 | 11 | 118 | 74 | 7 | 157 | 473 |
| hubmap | 396 | 308 | 166 | 36 | 31 | 191 | 69 | 1 | 91 | 623 |
| bioproject | 185 | 152 | 101 | 104 | 0 | 69 | 9 | 1 | 69 | — |
| sennet | 165 | 131 | 67 | 9 | 8 | 87 | 24 | 1 | 40 | 256 |
| hmp | 160 | 127 | 91 | 95 | 0 | 53 | 4 | 4 | 62 | 9,664 |
| komp2 | 110 | 80 | 62 | 31 | 0 | 37 | 25 | 3 | 35 | 2,649 |
| kidsfirst | 95 | 74 | 42 | 35 | 0 | 46 | 5 | 2 | 23 | 280 |
| sparc | 86 | 50 | 4 | 1 | 66 | 16 | 1 | 0 | 3 | 189 |
| idg | 80 | 61 | 51 | 27 | 0 | 23 | 18 | 1 | 33 | 533 |
| scge | 69 | 50 | 37 | 15 | 0 | 25 | 14 | 4 | 22 | 123 |
| motrpac | 53 | 43 | 30 | 10 | 0 | 22 | 8 | 0 | 20 | 234 |
| sra | 40 | 35 | 17 | 21 | 0 | 17 | 1 | 1 | 13 | — |
| glygen | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 1 | 141 |
| b2ai_voice | 1 | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 20 |
| cm4ai | 1 | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 5 |
| bridge2ai | — | — | — | — | — | — | — | — | — | 119 |
| smaht | — | — | — | — | — | — | — | — | — | 27 |
| a2cps | — | — | — | — | — | — | — | — | — | 22 |

The full-text scan finds most of the papers for the DCC portals (Metabolomics 1,480 of 2,107,
4DN 1,003 of 1,293, HuBMAP 308 of 396, SenNet 131 of 165; for Metabolomics 620 of them by no
other route) and adds many repository papers no other route has (GEO 1,183 of 3,243, dbGaP 487
of 1,925). Europe PMC alone still finds some (GEO 615, 4DN 204); not yet checked whether those
are papers outside the OA subset or ids our patterns miss. The Data Citation Corpus adds little
alone. Program names reach far more papers than dataset ids for every program (GTEx 32,306 vs
2,323): naming is not using, so read `mentions_resource` as reach, not reuse.

Limits: OA subset only; ids split by a Unicode hyphen (`EXR‐…`) or across a line in the source
are missed; the sentence is a heuristic (300 characters around the match).

## GitHub repositories (#131)

`flows.github` searches GitHub for every grant the graph cares about: the CFDE awards
(`raw.reporter_projects`), the program and center grants of `cfde_programs.yaml`, and the
`cfde_data_producer` grants of the latest graph build (638 grants on 2026-12-10). Six grants
go in one query (`A OR B OR …`, the search API's limit of five operators), serialized at
~28 queries/min (about 4.5 minutes); a hit is credited to the grants in its topics, name or
description. It also fetches the repos behind the CFDE Workbench (DRC) code assets that are
GitHub URLs (`analytics.drc_code`; GitHub follows renames, so `nih-cfde/playbook-partnership`
is `MaayanLab/Playbook-Workflow-Builder`). Everything lands as staged source `github`:
`repos.ndjson.gz` (repo objects as returned), `grant_hits.ndjson.gz` (grant, repo,
`topic_match`) and `drc_code.ndjson.gz` (the DRC rows used, with the repo's current name).
The `raw.github_*` tables behind `analytics.github_repos` keep only the CFDE awards' repos.
`github` is an optional source (`{{staged?:github}}`): with no staged run the software kinds
are empty; `run.ndjson.gz` holds the run's `as_of`.

```bash
uv run python -m cfde_atlas_etl.flows.github                            # in load_all
uv run python -m cfde_atlas_etl.flows.github --stage-only [GRANT ...]   # staging only, no raw.* writes
```

The build (`shared/54_github.sql`) adds:

- **software** nodes for repos with an edge below (stars, forks, last push, SPDX license, topics).
- **software_funded_by** software → grant when a topic equals the core project number
  (`github`, method `topic`, knowledge_assertion / manual_agent: the owner tagged it). Text
  matches without the topic are staged (`topic_match` false) but give no edge; there were none.
- **software_attributed_to** software → `resource:<program or center>`: `cfde:drc`
  (knowledge_assertion / manual_agent; live assets only; evidence: asset URLs, types, DCC and
  DRC approval flags), and `program_grant-v1` (`cfde-atlas:inferred`, logical_entailment):
  the repo's grant is a `resource_funded_by` grant; `derived_from` lists both edges.

Build 2026-12-10: 230 software nodes; 250 `software_funded_by` (222 repos, 16 grants;
HuBMAP's OT2OD030545 149, SMaHT's UM1DA058230 26, 4DN 14 + 14, ICC 13 (`nih-cfde/programets` is
archived and untagged on purpose), SenNet 10, TC 10);
242 `software_attributed_to` (231 derived over 221 repos, 11 `cfde:drc` over 8 repos and 7
programs). None of the 521 `cfde_data_producer` grants outside the program registry and the
CFDE awards is a topic on any repo. Not done: program-name topics (`hubmap`, `4dn`, `cfde`)
as a weaker prediction route, and paper → software mentions (GitHub URLs in full text).

## Reuse classifier (#136)

`flows.reuse_classifier` asks Cloudflare Clef Flash (a System One decision model, through AI
Gateway) two typed questions per (paper, dataset) and (paper, program) pair with mention text:
the use type (deposit, reuse_analysis, reuse_methods, reuse_background, mention_only, unclear)
and, for datasets linked to a program through a repository route, whether the dataset is the
program's own data. It reads the previous build's `mentions` / `mentions_resource` edges and the
internal text behind them (the staged full-text slice, `raw.dataset_mentions`), and stages
`reuse_classifier/predictions.ndjson.gz` (labels, probabilities, `input_sha`; no text). The
build (`shared/55_reuse_classifier.sql`, optional) adds one row per pair to `mentions` and
`mentions_resource`: `cfde-atlas:reuse_classifier`, `prediction` / `computational_model`,
method `clef-flash-v1`, with `use_type`, `use_type_probability`, `relation` (the coarse class
when its summed probability is >= 0.6, else `unclear`), `relation_probability` and
`attribution_probability`. Rubric, evaluation (coarse accuracy 0.90, 0.98 above the
threshold, on 217 hand-labeled pairs), failure modes and cost ($1.38 per full run):
[docs/reuse/classifier.md](reuse/classifier.md). Counting relations uses ONE label method:
the classifier where it has a row for the pair, heuristic-v1 only where it has none, plus
asserted links (`labeled_mentions()` in the build, which `dataset_funded_by` derives from;
`graph_pgq --label-method` for `sql/graph/`). `load_all` runs it between a files-only build and
the final build (`graph_files(load=False)` → `reuse_classifier` → `graph_files`).

## Size (2026-12-08)

| nodes | | edges | |
|---|---|---|---|
| person | 69,376 | authored | 152,820 |
| paper | 16,133 | affiliated | 142,440 |
| grant | 13,054 | funded_by | 30,732 |
| org | 12,933 | cites | 13,109 |
| dataset | 3,026 | pi_of | 12,947 |
| resource | 7 | held_by | 9,011 |
| | | mentions | 3,437 |
| | | hosted_by | 3,026 |

## Known limits (v1 keys)

- **People** without an ORCID on the author record (all iCite-only authors, RePORTER
  PIs) are keyed by name, so common names collide (`person:name:wang y`) and name
  variants split. See [People](#people) for ORCID keys and `same_as`.
- **Organizations** are ROR organizations (#89) wherever ROR's affiliation matcher
  chose one for the exact affiliation string (`raw.ror_affiliation_match`, filled by
  `flows.ror_match`, most frequent strings first, `ROR_MATCH_LIMIT` per run). Unmatched
  strings fall back to `graph.org_name()`, a heuristic that picks the most
  institution-like comma segment. So one institution can appear both as `org:ror:…` and
  as a heuristic `org:…` node until its strings are all matched. ROR chose a match for
  82% of the first 5,000 strings.
  Strings are sent as `sources.ror.ror_query()` (HTML entities decoded, NIH abbreviations
  such as `MED`, `CTR`, `UNIV` spelled out in all-caps RePORTER / dbGaP strings), and a
  chosen match is dropped when no name of the org (display, alias, acronym) shares a
  specific word with the query (`shares_name`, #127: ROR matched every "… MED …" string
  to College Station Medical Center, "PURDUE UNIVERSITY" to Hue University). Those strings
  fall back to the heuristic with `method` `ror_rejected` on the org and its `affiliated`
  / `held_by` edges.
- **Countries** come from ROR when matched, else `graph.org_country()`: the last
  affiliation segment, with United States detected by name or state + ZIP and a few
  spellings folded.
- **Grant ids** on Europe PMC records are parsed into NIH core project numbers by
  `graph.core_project()`. Non-NIH awards are dropped.
- **Dataset relations** are the `heuristic-v1` keyword labels from #86: a triage
  signal, not a verdict.

## People

Since #113 a person is keyed by ORCID (`person:orcid:<ORCID>`) when the Europe PMC author
record carries a well-formed one, else by name (`person:name:<last name> <first initial>`,
the old key with a `name:` prefix). `authored` and `affiliated` follow the author record,
`pi_of` stays name-keyed. `same_as` edges link a name key to an ORCID key, one row per
method:

| method | primary_knowledge_source | knowledge_level | meaning |
|---|---|---|---|
| `orcid_author_record` | `epmc` | knowledge_assertion | an author record carries the ORCID under that name key (evidence: papers) |
| `coauthor_overlap-v1` | `cfde-atlas:inferred` | prediction | and the two share a coauthor name key (papers with ≤ 50 authors) |
| `institution_overlap-v1` | `cfde-atlas:inferred` | prediction | and they share an org (`affiliated`, or `held_by` of a grant the name is PI of) |

`n_orcids` is the number of ORCIDs a name key links to: 1 means no other ORCID-holder
has that name key. The assertion row says the ORCID person goes by that name, not that
every paper of the name node is theirs, so choose:

- **strict**: ignore `same_as`; every node is a person (ORCIDs never merge, names may
  still collide or split).
- **loose**: merge a name node into its ORCID when `n_orcids = 1`, or also require a
  prediction row to agree.

Build 2026-12-10, against main built from the same data: person nodes 105,164 (all name keys) →
134,477 (48,993 ORCID + 85,484 name; 19,680 name keys disappear because every record
under them has an ORCID). 69,305 of 298,876 `authored` and 66,657 of 286,321 `affiliated`
rows move to ORCID nodes; both gain rows (+451, +276) where two authors of one paper
shared a name key and are now told apart by ORCID. `pi_of` is unchanged but for the
prefix, and every other kind is row-identical. `same_as`: 29,335 `orcid_author_record`
rows over 16,460 name keys (13,388 with `n_orcids = 1`), 18,572 coauthor and 11,269
institution rows; 8,777 name keys have `n_orcids = 1` and a prediction row. Q2 below
moves three reuse papers from self to outside (4dn 1, metabolomics 2) under strict
identity: an author may hold an ORCID on one paper and not the other.

## Graph-pattern queries with DuckPGQ (#88)

`scripts/graph_pgq.py` loads the [graph files](#graph-files) (`<GRAPH_OUT_DIR>/latest`,
or `--build DIR`) into DuckDB, one table per node and edge kind with edges deduped
across sources, declares a SQL/PGQ `PROPERTY GRAPH cfde`, and runs `sql/graph/*.sql`:

```bash
uv run python -m cfde_atlas_etl.scripts.graph_pgq             # all queries
uv run python -m cfde_atlas_etl.scripts.graph_pgq --query 02_outside_reuse
uv run python -m cfde_atlas_etl.scripts.graph_pgq --shell     # REPL with `con`
```

The load takes a few seconds, so building into memory each time is fine.

### Results (2026-12-08)

**Q1, second-generation reach** (`01_second_generation_reach.sql`): CFDE grant →
awardee paper → citing paper → the citing paper's NIH grant → that grant's org. Top
three: R03OD032630 (809 citing papers, 2,266 downstream grants, 273 orgs), U24OD038424
(563 / 1,258 / 230), OT2OD030544 (382 / 1,188 / 209).

**Q2, is reuse by outsiders** (`02_outside_reuse.sql`): papers whose mention reads as
reuse (`reuse` or `mixed`), split by whether an author also wrote a deposit paper for the
same dataset. Strict identity compares person nodes as they are; loose first merges a
name-keyed person into its ORCID person when `same_as` (`orcid_author_record`) says the
name belongs to exactly one ORCID ([People](#people)). Build 2026-12-10 (4DN includes the
`dcc_api:4dn` mention links of #117):

| resource | reuse papers | outside (strict) | self (strict) | outside (loose) | self (loose) | no deposit paper seen |
|---|---|---|---|---|---|---|
| metabolomics | 179 | 27 | 21 | 25 | 23 | 131 |
| 4dn | 100 | 24 | 3 | 23 | 4 | 73 |
| hubmap | 10 | 2 | 1 | 2 | 1 | 7 |
| sparc, exrna, lincs | 7 | 0 | 0 | 0 | 0 | 7 |

Loose identity moves three papers (metabolomics 2, 4dn 1) from outside back to self:
they share a deposit author only through a name key that `same_as` ties to one ORCID.

Most reuse papers cite a dataset whose deposit paper isn't in the corpus (it predates
the identifier, isn't open access, or cites only the portal), so "outside" is a floor.

**Q3, who deposits** (`03_depositor_diversity.sql`): last authors of papers whose
mention reads as a deposit.

| resource | deposit papers | last authors | orgs | countries | non-US share |
|---|---|---|---|---|---|
| metabolomics | 1,212 | 913 | 670 | ~100 | 0.54 |
| 4dn | 57 | 49 | 48 | 14 | 0.35 |
| sparc | 43 | 34 | 29 | 5 | 0.16 |
| hubmap | 10 | 9 | 9 | 1 | 0 |
| exrna / sennet / lincs | 17 | 15 | 16 | 1 | 0 |

The country count is inflated by unparsed affiliation tails until #89.

### Verdict on DuckPGQ

- **Good for exploration.** Path patterns such as Q1's five-hop chain read far better
  than the equivalent join chain, and nothing touches the Postgres the atlas reads.
- **Fragile to use.** We hit four problems in one afternoon:
  - It needs DuckDB 1.3.x. There is no build for 1.4.x, and on 2.x the extension loads
    but its parser hook never fires, so the `graph` extra pins `duckdb>=1.3,<1.4`.
  - A `->` inside a `--` comment is a parse error; the runner strips comments.
  - Several `GRAPH_TABLE`s in one statement trigger an internal assertion, so Q2
    materializes each into a temp table.
  - Every pattern element needs a label, `(a:person)` even when `a` is already bound.
- **Most questions end in SQL anyway.** Negation ("no shared author"), per-paper
  rollups and pivots all happen after `GRAPH_TABLE`.

Recommendation: keep `graph.*` in Postgres as the model, keep the DuckPGQ runner for
ad hoc path exploration, and write production metrics (atlas and CoC numbers) as
plain SQL views over `graph.edges`. Revisit Apache AGE or native SQL/PGQ only if the
atlas chat itself needs path queries.
