# CFDE datasets in NIH and generalist repositories, and scholarly link infrastructure (G3)

Research worker G3, graph expansion round, 2026-12-09. Research and small live probes only; no pipeline code. Scope: NIH domain repositories (GEO, SRA, BioProject, BioSample, dbGaP and others), GREI generalist repositories (Zenodo, Figshare, Dryad, Dataverse, OSF, Mendeley Data, with DataCite as the hub), and scholarly link graphs (DataCite, Make Data Count, Crossref, ScholeXplorer, OpenAlex, Europe PMC, NCBI). Issues #98 (Metabolomics Workbench) and #99 (SPARC/Pennsieve) are already scoped and are not repeated here.

Verification labels: **probe** = verified by a live probe on 2026-12-09 (commands at the end); **docs** = from documentation only; **unverified** = inference.

Program grant lists come from `/data/davsean/tmp/reuse/program_grants.parquet` (402 core project numbers for 17 programs; see `docs/reuse/cfde-dataset-inventory.md` §1). Seed comparisons use `/data/davsean/tmp/reuse/cfde_dataset_seed.parquet`.

## TL;DR

- **The biggest unmined source is dbGaP's public list of approved data access requests (DARs).** Each study page has a "Download list of all approved requesters" TSV: requester, affiliation, project title, approval date, status and research use statements. For the 45 CFDE dbGaP studies in the seed: **4,779 requests, 2,757 people, 937 institutions** (GTEx 3,039; Kids First 1,441 across 37 studies; HMP 137; exRNA 120; HuBMAP 42). It is a direct "who uses CFDE data" measure, and the only one for controlled-access data. GTEx approvals run about 200–300 a year since 2016. Kids First approvals have grown from 4 in 2017 to 243 in 2026. 74% of requester name keys already exist as `person` nodes in the graph. Of 497 external GTEx papers in the graph, 391 have an author whose name key matches a GTEx requester (235 by last author). Name-key collisions inflate this.
- **The graph has no repository-accession datasets.** `graph.nodes` datasets are only `mw:`, `doi:`, `4dn:`, `exrna:` and `lincs:`. GTEx `phs000424` (≈1,250 external papers), GEO series and Kids First `phs` studies are all absent, although `experiments/reuse` already has their mentions. Promoting them into the graph is the largest gain in edge count.
- **BioProject `<Grant>` works through E-utilities.** Search `"U54 DK107977"[GRNT]`, with a space after the activity code. The no-space form finds nothing. Across all programs: 110 program–BioProject pairs, 48 of them not in the seed (4DN alone has 46, 27 new). GTEx and Kids First have 0. GEO, SRA and BioSample have no grant field, and neither do the lake's omicidx tables.
- **DataCite holds whole DCC inventories with creators.** `psc.hubmap` has 9,103 DOIs (C2M2 has 8,398), with 511 distinct creator ORCIDs; `psc.sennet` has 7,170 (C2M2 4,618), with 265 ORCIDs. `datacite.gtex` has 26,858 sample-level DOIs (prefix 10.25491). These are complete deposit inventories with ORCID-keyed people. HuBMAP and SenNet DOIs carry **no** fundingReferences, relatedIdentifiers or usage.
- **Generalist (GREI) repositories add little deposit volume.** A DataCite `fundingReferences.awardNumber` search on program grant serials finds 1,190 DOIs. 718 of them are HuBMAP's own Human Reference Atlas (`psc.hubmap-ref`); the rest are a few dozen per program, mostly Zenodo and Figshare. Native Zenodo, Dryad, Dataverse and OSF searches on grant numbers found nothing that DataCite missed. Zenodo's award vocabulary has no NIH awards.
- **Link graphs mostly duplicate what we have.** These add little:
  - DataCite citation events: SPARC 285 DOIs cited, others under 30.
  - Make Data Count usage: SPARC only.
  - Crossref relations: 13 works for `phs000424.v8.p2`.
  - OpenAlex: 5,125 HuBMAP dataset works, none cited.
  - ScholeXplorer: OpenAIRE-internal IDs, and wrong metadata in one probe.
  - Europe PMC datalinks and BioStudies: they mirror Europe PMC annotations and PMC supplements.

  The Data Citation Corpus, already in use, remains the best link aggregate.

## Catalogue

### Node kinds

| kind | source (table/API endpoint) | key/ID scheme that joins to existing nodes | coverage (counts, which DCCs) | value for reuse/eval | effort | verified? |
|---|---|---|---|---|---|---|
| `dataset` for dbGaP studies (`dataset:dbgap:phs…`) | seed (`r1_c2m2`, `r4_dbgap_name`), E-utilities `db=gap` | `phs` without version; joins to Europe PMC/MDC mentions in `experiments/reuse` | 45 tier-1 studies with requests: GTEx 2, Kids First 37, HMP 1, exRNA 15, HuBMAP 6 | **High**: GTEx `phs000424` is about 40% of all external reuse papers, and today it isn't a graph node | M (promote existing `seed_mentions`) | probe (graph lacks them) |
| `dataset` for GEO/BioProject/SRA (`dataset:geo:GSE…`, `bioproject:PRJNA…`, `sra:SRP…`) | `lake.omicidx.geo_series`, `.bioproject`, `.sra_study`; seed `r2_link`, `r3_grant` | accession; `pmid:` via `publication_accession_linkage` | seed: 4DN 589 GSE / 575 BP / 472 SRP; HuBMAP 103/198/73; GTEx 55/56/38; SPARC 7/7/5 | **High** for deposits by program-funded labs and co-use with other NIH data (891 strict-external papers also cite a non-seed GSE) | M | probe |
| `dataset` from DCC DataCite clients | DataCite `/dois?client-id=psc.hubmap \| psc.sennet \| datacite.gtex` | DOI → existing `dataset:doi:…` | HuBMAP 9,103; SenNet 7,170; GTEx 26,858 (sample-level); HuBMAP HRA (`psc.hubmap-ref`) 728 | **Med–High**: complete deposit inventory per year, beyond what C2M2 lists (+705 HuBMAP, +2,552 SenNet; *unverified* whether these are retracted or unpublished) | S | probe |
| `person` keyed by ORCID (creators of DCC DOIs) | DataCite `creators[].nameIdentifiers` (ORCID) | `orcid:` matches `props.orcids` on existing persons (Europe PMC) | HuBMAP 709 creator names / 511 ORCIDs; SenNet 297 / 265; Pennsieve in #99 | **High** for depositor diversity, and the first reliable person key outside #99 | S | probe |
| `dataset` (derived/related deposits in generalist repos) | DataCite query on program grant serial in `fundingReferences.awardNumber`, or program name | DOI; `relatedIdentifiers` to paper DOIs | award route, generalist only (all types / Dataset): HuBMAP 87/47, 4DN 159/25, SPARC 52/13, SenNet 37/24, CM4AI 85/28, Kids First 1/0, GTEx 4/0. Name route, concept-level datasets outside DCC clients: GTEx 1,169, HMP 125, LINCS 294, MW 54, HuBMAP 24, 4DN 24, KF 20 | **Med**: reuse outputs (analysis products built on CFDE data) and program-funded software/data | M (needs Zenodo version dedupe and a noise filter) | probe |
| `access_request` (or edge props; see below) | dbGaP `GetAuthorizedRequestDownload.cgi?study_id=<phs.vN.pN>` | requester → `person:<last> <initial>`; affiliation → `org` via `flows.ror_match` | 4,779 requests / 2,757 people / 937 affiliations | **High** (see edges) | S | probe |

### Edge kinds

| kind | src → dst | source (table/API endpoint) | key/ID scheme | coverage | value for reuse/eval | effort | verified? |
|---|---|---|---|---|---|---|---|
| `requested_access` | person → dataset (dbGaP) | dbGaP approved-requesters TSV per study (columns: Requestor, Affiliation, Project, Date of approval, Request status, Public and Technical Research Use Statements) | name key as `person:`; phs | GTEx 3,039 (2,386 people, 854 orgs, 2011–2026); Kids First 1,441 (345 people, 175 orgs); HMP 137; exRNA 120; HuBMAP 42 | **High**: a direct, complete count of controlled-access users per year and institution, independent of publication. Validates the "external" rule (79% of external GTEx papers in the graph share an author name with a requester). Project titles and research use statements state the intended use. | S | probe |
| `affiliated` (source `dbgap_dar`) | person → org | same | affiliation string → ROR | 937 affiliations | Med: institution and country reach of data users | S | probe |
| `mentions` (extended to repository accessions) | paper → dataset (dbGaP/GEO/BP/SRA) | `/data/davsean/tmp/reuse/seed_mentions.parquet` (Europe PMC + MDC + full text) | pmid; accession | 4,114 papers mention a tier-1 seed; GTEx `phs000424` 1,251 external (default rule) | **High**: brings the main reuse result into the graph | M | probe (missing from `graph.edges`) |
| `deposits` (repository-declared) | paper → dataset (GEO/BP/SRA) | `lake.omicidx.publication_accession_linkage` (GEO `pubmed_id`, BioProject publications, SRA study): 324,676 BP / 239,336 GSE / 152,714 SRP rows | pmid; accession | program slice = seed `r2_link` counts above | **High**: the repository-asserted primary citation is a ground-truth deposit label, as in #98/#99 | S | probe |
| `funded_by` | dataset (BioProject) → grant | E-utilities `esearch db=bioproject term="ACT ICnnnnnn"[GRNT]` (BioProject `<Grant>`) | core project number; tokenized with a space | 110 program–BioProject pairs, 48 not in seed. 4DN 46 (27 new), SCGE 13, exRNA 13, LINCS 7, MW 6, KOMP2 5, SPARC 5, HMP 4, CM4AI 5, HuBMAP 3, SenNet 3, IDG 3, MoTrPAC 3. GTEx and Kids First 0. | **Med**: the only grant field in NCBI repositories. Also the route for finding data from CFDE R03 reuse awards (*unverified*) | S (API) / M (add `<Grant>` to omicidx in cdsci-lake; an open decision in `docs/reuse/README.md`) | probe |
| `funded_by` | dataset (DataCite DOI) → grant | DataCite `fundingReferences.awardNumber:*<serial>*` | serial (IC+6 digits) → core project | 1,190 distinct DOIs (718 HRA) | Med: funding links for HRA and generalist deposits; HuBMAP and SenNet data DOIs carry none | S | probe |
| `submitted_by` | dataset (GSE/BioProject) → org | `omicidx.geo_series.contact.institute` (all 303,085 GSE); BioProject `Submission/Organization` (E-utilities XML; not in omicidx) | institute string → ROR | every GSE | Med: depositor diversity for GEO deposits by program labs | S | probe (field present) |
| `part_of` | GSE → BioProject, GSE → SRP, SubSeries → SuperSeries | `omicidx.geo_series.bioprojects`, `.sra_studies`, `.relation` (SuperSeries of: 60,635) | accessions | 275,163 GSEs with a BioProject | Med: deduplicates one deposit seen under three IDs, which co-use counts need | S | probe |
| `reanalysis_of` | dataset → dataset (GEO) | `omicidx.geo_series.relation` "Reanalysis of: GSM…/GSE…" (56,817 links from 794 series) | GSM→GSE via `geo_series.sample_id` | 19 series reanalyze CFDE seed GSEs (4DN 10 series of 16 GSEs; GTEx 6; LINCS, MW, KOMP2 1 each) | Low–Med: explicit reuse, but small | S | probe |
| `contributed` | person (ORCID) → dataset | DataCite creators of DCC DOIs | ORCID | HuBMAP 511 ORCIDs; SenNet 265 | **High** for depositors; pairs with #99 | S | probe |
| `cites` (DataCite events) | paper/dataset → dataset | DataCite `/dois/<doi>` `relationships.citations` (`has-citations=1` to list) | DOI | SPARC 285 DOIs cited by 214 DOIs (76 of them other Pennsieve DOIs); MassIVE 129; MW 23; HuBMAP 18; SenNet 7; GTEx 0 | Low: sparse, and largely within the Data Citation Corpus already | S | probe |
| `usage` (MDC COUNTER) | dataset props | DataCite `viewCount`, `downloadCount` | DOI | Pennsieve 363 with views, 330 with downloads; HuBMAP, SenNet, MW, GTEx 0 | Low (SPARC only; #99 covers SPARC) | S | probe |
| `related` (relatedIdentifiers) | dataset → paper/dataset | DataCite `relatedIdentifiers` on generalist deposits | DOI | in award hits: References 104, IsSupplementTo 88, IsSupplementedBy 75, IsDerivedFrom 33, Cites 26 (versions dominate: 1,403) | Low–Med: links derived deposits to papers | S | probe |
| `describes` (dbGaP selected publications) | paper → dataset (dbGaP) | `GetReference.cgi?study_id=<phs.v.p>&study_key=<key>` | PMID | GTEx 9 papers | Low–Med: deposit-paper labels for dbGaP studies | S | probe |
| `mentions` via PubMed Secondary Source ID | paper → dataset | E-utilities `db=pubmed term=<acc>[si]` (PubMed DataBankList) | pmid | `phs000424*[si]` 26; `GEO/GSE92742[si]` 3 | Low | S | probe |
| `mentions` via Crossref relations | paper → dataset | Crossref `/works?filter=relation.object:<id>` | DOI | `phs000424.v8.p2` 13 works; SPARC DOIs 0; `GSE92742` 0 | Low | S | probe |
| Scholix links | paper ↔ dataset | ScholeXplorer `/v3/Links?sourcePid=` | OpenAIRE IDs, sometimes DOI/ENA | SPARC DOI 6 and 1; HuBMAP 0; MW 0; GSE/phs 0; PRJNA43021 1, with the wrong title | Low: noisy and duplicative | S | probe |
| OpenAlex dataset works | dataset node props | OpenAlex `/works?filter=doi_starts_with:<prefix>` | DOI | HuBMAP 5,125 datasets, 0 cited; SenNet 5,608 (5 cited); Pennsieve 222 (9 cited); MassIVE 4,619 (35 cited) | Low | S | probe |
| Europe PMC datalinks / BioStudies | paper → dataset | `/MED/<pmid>/datalinks`; BioStudies search | — | same text-mined accessions as annotations; BioStudies hits are `S-EPMC` supplements | Low (already used) | — | probe |
| Zenodo community membership | dataset → program | Zenodo `/api/communities/<slug>/records` | DOI | `sparc` 10, `hra` 41, `hra-data` 3, `motrpac` 2, `bridge2ai-voice` 2; none for hubmap, 4dn, sennet, cfde, gtex, kidsfirst | Low | S | probe |
| dbGaP acknowledgement statement | text pattern for `pmc.name_mention` | `GetStudyAttribution.cgi?study_id=<phs.v.p>` | — | GTEx and Kids First statements fetched; each names the program and lists grants/contracts (GTEx: HHSN268201000029C, MH090941, …) | Med: a high-precision full-text pattern for papers that cite the program but not the accession | S | probe |

## Deposits found per repository and route, five programs

Distinct accessions or DOIs. Seed routes are from `cfde_dataset_seed.parquet` (tier 1, not excluded). The other routes were probed on 2026-12-09.

| route | HuBMAP | SPARC | 4DN | Kids First | GTEx |
|---|---|---|---|---|---|
| C2M2 (`r1_c2m2`) | 8,398 DOIs + 6 phs | 388 DOIs | 54,503 files | 44 KF studies + 37 phs | — |
| Repository-declared paper links (`r2_link`): GEO / BioProject / SRA | 103 / 198 / 73 | 7 / 7 / 5 | 589 / 575 / 472 | — | 55 / 56 / 38 |
| Grant text in omicidx (`r3_grant`) | — | — | 17 / 17 / 17 | — | — |
| **BioProject `<Grant>` (E-utilities)** | 3 (0 in seed) | 5 (5 in seed) | 46 (19 in seed) | 0 | 0 |
| dbGaP study name (`r4`) | — | — | — | 19 | 2 |
| **DCC DataCite client** | 9,103 (`psc.hubmap`) + 728 HRA | 1,187 Pennsieve, all orgs (421 SPARC per #99) | none found (*unverified*) | none | 26,858 sample DOIs (`datacite.gtex`) |
| **DataCite award number, generalist repos** (all / Dataset) | 87 / 47 | 52 / 13 | 159 / 25 | 1 / 0 | 4 / 0 |
| **DataCite name mention, concept datasets outside DCC clients** | 24 | name too ambiguous | 24 | 20 | 1,169 |
| Zenodo community | `hra` 41, `hra-data` 3 | `sparc` 10 | — | — | — |
| **dbGaP approved requests (users, not deposits)** | 42 | n/a | n/a | 1,441 | 3,039 |

Reading: for portal programs (HuBMAP, SenNet, SPARC) the DCC's DataCite client is the deposit inventory. For 4DN and program-funded labs the NCBI routes are, and BioProject `<Grant>` adds a modest set the paper links miss. For dbGaP programs (GTEx, Kids First, HMP) the deposit count is small and fixed, but the access-request list measures use. Generalist repositories hold program-funded side products (software, figures, HRA objects) and some derived data. They are not where CFDE primary data lives.

## Do next (ranked)

1. **dbGaP approved requesters → `requested_access` edges.** One HTTP GET per study (resolve the latest version via the `study.cgi` redirect, then `GetAuthorizedRequestDownload.cgi`). The 45 studies took a few minutes at 2 req/s. The result is a complete, dated, institution-attributed count of controlled-access users for GTEx, Kids First, HMP, exRNA and HuBMAP. Papers can't give this, and it answers the Council of Councils' "number of investigators using CF data" directly. Land the TSVs whole as `raw.dbgap_access_requests` (program, phs, version, requester, affiliation, project, approval date, status, both research-use statements). Match affiliations through `flows.ror_match`, and requesters to `person` by name key, later by eRA/ORCID where possible. Caveats:
   - The download has one approval date per request; the HTML page has both initial and last.
   - Four Kids First files start with a "Cloud Service Administrator / Data steward" header prefix, which must be stripped.
   - The research-use text is long, so store it in raw and keep it out of edge props.
   - Weekly refresh; the files are small (GTEx is 7 MB).

2. **Put repository-accession datasets (dbGaP, GEO, BioProject, SRA) into the graph.** The reuse experiment already has the seed (59,458 standard-repository pairs), the mentions (Europe PMC, MDC, full text) and the per-(paper, program) facts, but `graph.nodes` only has portal IDs and DOIs. So the graph cannot see GTEx, which is the bulk of external reuse. Add `dataset:dbgap:`, `dataset:geo:`, `dataset:bioproject:` and `dataset:sra:` nodes. Add `mentions` edges from `seed_mentions`, and `deposits` edges from `omicidx.publication_accession_linkage`: the repository's own primary citation is a ground-truth deposit label, the same use #98/#99 make of MW and Pennsieve publications. Add `part_of` edges (GSE → BioProject → SRP, SubSeries → SuperSeries) so one deposit isn't counted three times. This builds on the existing pipeline and needs no new source.

3. **Harvest the DCC DataCite clients (HuBMAP, SenNet, GTEx; Pennsieve is #99).** Cursor-page `/dois?client-id=…&affiliation=true` (9k + 7k + 27k records). This gives the full DOI inventory by publication year, including DOIs C2M2 doesn't list (705 for HuBMAP, 2,552 for SenNet; why is *unverified*). It also gives `contributed` edges from ORCID-keyed creators: 511 ORCIDs for HuBMAP and 265 for SenNet, a depositor-diversity metric with real person identity. Affiliations are plain strings without ROR IDs, so they go through `ror_match`. Skip usage and citations for these clients: DataCite has none for HuBMAP, SenNet or GTEx.

4. **Add `<Grant>` and submitter org to BioProject in cdsci-lake, and a GEO submitter-institute edge.** The E-utilities `GRNT` field works (`"U54 DK107977"[GRNT]`) and found 110 program BioProjects, 48 not in the seed. Doing it in the lake parser rather than by API makes the grant route corpus-wide. That includes grants outside the program list, such as the CFDE R03/R25 reuse awards, whose deposits would show reuse producing new data (*unverified* until run). This settles the open decision in `docs/reuse/README.md` ("Should grant fields from BioProject and GEO be added to the lake's repository tables"): BioProject yes, GEO has no grant field. `geo_series.contact.institute` is already in the lake and gives `submitted_by` edges for every GSE at no cost.

5. **Generalist-repository derived deposits through DataCite.** Search DataCite by program grant serial (`fundingReferences.awardNumber:*OD026663*`) and by program name. Restrict to `resource-type-id=dataset`, drop Zenodo version DOIs (`NOT relatedIdentifiers.relationType:IsVersionOf`) and drop the DCC's own clients. That yields about 1,170 GTEx-derived datasets, plus small sets for other programs (HMP 125, LINCS 294, MW 54). They are reuse outputs: summary statistics, models and reproducibility packages built on CFDE data. Their `relatedIdentifiers` (IsSupplementTo/References) link them to papers. Worth a `derived_from_program` edge with method `datacite-name` and a precision check on a sample before counting: name matches are noisy (SPARC is unusable by name), and `figshare.ars` "Additional file" records duplicate journal supplements. Ignore native Zenodo, Figshare, Dryad, Dataverse and OSF searches. They found nothing DataCite didn't (one Figshare `:funding:` search returned 3 vs DataCite's 1 for U2CHL138346; *worth one more check* if this is built).

Not recommended: ScholeXplorer, Crossref relations, OpenAlex dataset citations, Europe PMC datalinks, BioStudies, Zenodo communities, DataCite citation events outside SPARC, and PubMed `[si]`. Each was probed and adds little beyond the Data Citation Corpus and Europe PMC annotations already in use. One exception: dbGaP acknowledgement statements are a cheap, high-precision text pattern for the full-text mining (`pmc.name_mention`).

## Probe commands

The scripts are in `docs/graph-research/probes/g3/` and ran from `/data/davsean/tmp/graph-research/g3/` with `uv run --no-project --with duckdb python -I <script>`. Outputs (parquet/json) are kept there. Rate: ≤3 req/s to NCBI, ≤2 req/s to DataCite, no API keys.

```bash
E=https://eutils.ncbi.nlm.nih.gov/entrez/eutils
# BioProject grant field (note the space); GEO/SRA/BioSample have no grant field (einfo)
curl -s "$E/einfo.fcgi?db=bioproject&retmode=json"            # lists GRNT:Grant ID, FUND:Funding Agency
curl -s "$E/esearch.fcgi?db=bioproject&retmode=json&term=%22U54%20DK107977%22%5BGRNT%5D"   # 2 hits
curl -s "$E/esearch.fcgi?db=bioproject&retmode=json&term=U54DK107977%5BGRNT%5D"           # 0 hits
python -I bp_grants.py && python -I bp_acc.py                 # per-program counts, overlap with seed

# PubMed Secondary Source ID
curl -s "$E/esearch.fcgi?db=pubmed&retmode=json&term=phs000424*%5Bsi%5D"                  # 26

# dbGaP approved requesters (one study)
G=https://www.ncbi.nlm.nih.gov/projects/gap/cgi-bin
curl -sL -o /dev/null -w '%{url_effective}\n' "$G/study.cgi?study_id=phs001110"           # -> .v4.p1
curl -s "$G/GetAuthorizedRequestDownload.cgi?study_id=phs000424.v11.p2" | head            # TSV, 2,826 rows (v10.p2)
curl -s "$G/GetReference.cgi?study_id=phs000424.v11.p2&study_key=7055&page_number=1"      # selected publications
curl -s "$G/GetStudyAttribution.cgi?study_id=phs000424.v11.p2"                            # acknowledgement text
python -I dbgap_dars.py                                        # all 45 CFDE studies -> dl/dar_<phs>.tsv

# DataCite
curl -s -G https://api.datacite.org/dois --data-urlencode 'query=fundingReferences.awardNumber:*DK107977*'
curl -s "https://api.datacite.org/prefixes/10.25491"           # -> datacite.gtex
curl -s "https://api.datacite.org/dois?client-id=psc.hubmap&has-citations=1&page%5Bsize%5D=0"
python -I datacite_grants.py    # award-number route per program
python -I datacite_clients.py   # per-client totals, citations, views, relations, ORCID
python -I dc_cited.py && python -I dc_cit_detail.py   # citation events
python -I dc_names.py           # program-name route
python -I dc_creators.py        # creators/ORCIDs for psc.hubmap, psc.sennet

# Zenodo
curl -s "https://zenodo.org/api/communities/sparc/records?size=1"     # 10
curl -s -G https://zenodo.org/api/awards --data-urlencode q=OD026663  # 0 (no NIH awards)

# Link graphs
curl -s -G https://api.scholexplorer.openaire.eu/v3/Links --data-urlencode sourcePid=10.26275/dely-fzwx
curl -s -G https://api.crossref.org/works --data-urlencode filter=relation.object:phs000424.v8.p2
curl -s -G https://api.openalex.org/works --data-urlencode 'filter=doi_starts_with:10.35079,cited_by_count:>0'
curl -s "https://www.ebi.ac.uk/europepmc/webservices/rest/MED/23715323/datalinks?format=json"
```

Lake queries (from `~/Documents/git/cdsci-lake`, `CU_OPENALEX_LAKE_BACKEND=postgres uv run python /data/davsean/tmp/lakeq.py "<sql>"`):

```sql
-- GEO relation types (Reanalysis of / SuperSeries of / BioProject / SRA)
select split_part(r,':',1) rel, count(*) from (select unnest(relation) r from lake.omicidx.geo_series) group by 1 order by 2 desc;
-- repository-declared paper links
select source, accession_type, count(*), count(distinct pmid) from lake.omicidx.publication_accession_linkage group by all;
-- GEO series that reanalyze CFDE seed GSEs (GSM -> GSE via geo_series.sample_id)
with seed as (select distinct program, accession from '/data/davsean/tmp/reuse/cfde_dataset_seed.parquet'
              where accession like 'GSE%' and tier=1 and not coalesce(excluded,false)),
re as (select accession re_gse, regexp_extract(r,'(GS[EM]\d+)',1) tgt
       from (select accession, unnest(relation) r from lake.omicidx.geo_series) where r like 'Reanalysis of%'),
gsm as (select g.accession gse, unnest(g.sample_id) gsm from lake.omicidx.geo_series g join seed s on s.accession=g.accession)
select s.program, count(distinct re.re_gse) reanalysis_series, count(distinct coalesce(gsm.gse, re.tgt)) seed_gse_reused
from re left join gsm on gsm.gsm=re.tgt join seed s on s.accession=coalesce(gsm.gse, re.tgt) group by 1;
```

Graph checks (Postgres, read-only): `select split_part(node_id,':',2), count(*) from graph.nodes where kind='dataset' group by 1` returns only `mw`, `doi`, `4dn`, `exrna` and `lincs`. Requester name keys (`person:<last> <first initial>`) matched 1,910 of 2,564 `person` nodes.
