# Prior art: measuring research data reuse from the literature

Worker C, CFDE data-reuse investigation, 2026-12-07.

**How to read this.** Each entry gives a one-paragraph summary, what we can
reuse (data, code, schema, rubric), and the link. Verification tags:

- **[verified]**: I read the claim in the primary source (full text, PDF, or
  first-party page) during this session.
- **[secondary]**: the claim comes from a search-engine summary or a
  third-party page; I could not open the primary source (reCAPTCHA or
  Cloudflare blocks from onclappc02). Treat it as unconfirmed.

Reproduction notes are at the end.

---

## 1. Methods for measuring dataset reuse from the literature

### 1.1 Piwowar & Vision 2013, "Data reuse and the open data citation advantage" (PeerJ 1:e175)
They regressed citations for 10,555 studies that created gene expression
microarray data. Studies that deposited data got **9% more citations (95% CI
5–13%)**. Reuse was measured separately by mining **GEO and ArrayExpress
accession numbers in PMC full text**, which gave **9,724 instances of
third-party reuse**. "Third-party" meant that no author last name matched a
depositor name. For every 100 datasets deposited, they estimated about 40
reuse papers by year 2, 100 by year 4, and more than 150 by year 5. A "very
conservative" estimate was that **about 20% of datasets deposited in
2003–2007 were reused at least once**. They also hand-reviewed 138 citations
to data-collection papers, and only **8 (6%; CI 3–11%) were attributions of
data reuse**. **[verified]**
- **Reusable:** (a) the accession-mention + author-name-overlap filter, which
  is our primary-vs-reuse heuristic; (b) the 6% figure as evidence that
  *citing a consortium's flagship paper is weak evidence of data reuse*;
  (c) the Dryad data packages (doi:10.5061/dryad.781pv) as a benchmark.
- https://doi.org/10.7717/peerj.175 · PMC3792178. The method paper is
  Piwowar 2011, ASIS&T, "A method to track dataset reuse in biomedicine:
  filtered GEO accession numbers in PubMed Central"
  (https://doi.org/10.1002/meet.14504701450) **[secondary]**.

### 1.2 Kafkas, Kim & McEntyre 2013, "Database citation in full text biomedical articles" (PLOS ONE 8:e63184)
This is the origin of the Europe PMC accession text-mining pipeline
(Whatizit ANA) that produces our `lake.europepmc.annotations`. On ENA,
UniProt and PDBe, text mining doubled the structured database-citation links
that publishers supplied. In manual inspection, **precision was 100%**.
**Recall was 60% for ENA**, 94% for UniProt and 92% for PDB. The paper calls
the pipeline "engineered for high precision … perhaps at the expense of some
recall". Footnotes were not annotated. **[verified]**
- **Reusable:** Europe PMC accession hits are high-precision but
  recall-limited. Expect misses, so we should *not* treat absence from
  `europepmc.annotations` as evidence of non-use. Our own regex pass over
  `pmc.passages` is the recall complement.
- https://doi.org/10.1371/journal.pone.0063184 · PMC3667078

### 1.3 Make Data Count / DataCite **Data Citation Corpus**
This is an open aggregate of (publication DOI, dataset DOI or accession)
pairs from three sources: DataCite Event Data, **CZI** NER over Europe PMC
full text (`source="czi"`), and, from release 4, **5.2 M Europe PMC
text-mined citations** (`source="eupmc"`). Release 4.0 (2025-07-27) holds
**10.7 M records**. Records carry repository, journal, publishedDate, subjects,
affiliations (GEO affiliations reconciled to ROR) and funders. **The corpus
has no field for type of use.** Release 2.0 dropped out-of-scope and
invalid-accession citations, and the documentation warns that false
positives remain. **[verified]** The latest file on Zenodo is v4.1
(2025-08-15), CC0: JSON 1.01 GB, CSV 0.89 GB. **[verified via Zenodo API]**
- **Reusable:** a one-download, CC0 link set. Filter it to CFDE identifiers
  (HuBMAP 10.35079, SenNet 10.60586, Metabolomics Workbench, the C2M2 GSE
  list, phs IDs). Its main value over our lake is the CZI- and
  DataCite-sourced links and the non-PMC publishers. It is *not* a
  use-classification resource.
- Docs: https://makedatacount.org/data-citation/data-citation-corpus-documentation/
- Data: https://zenodo.org/records/16901115 (v4.1) · dashboard https://corpus.datacite.org/

### 1.4 CZI dataset-mention NER (feeds the Data Citation Corpus)
CZI trained a SciBERT NER model with labels like `B-DAT-GEO`. The training
data was a curated subset of Europe PMC annotations covering **44
repositories**, dbGaP, GEO, BioProject, EGA and Metabolights among them. The
model ran over about 5 M Europe PMC full-text papers. Mentions were then
linked through identifiers.org and kept only if the URL returned HTTP 200.
Manual evaluation on 200 held-out papers: **SciBERT P 0.741 / R 0.980 /
F1 0.844**, and a **GPT-2 variant P 0.901 / R 0.852 / F1 0.875**.
**[verified, slide 8 of the Feb 2024 webinar deck]**
- **Reusable:** (a) the **resolve-against-the-registry step**, which we
  already can do: validate GSE/phs/PRJNA candidates against
  `lake.omicidx.*` instead of identifiers.org; (b) realistic P/R targets for
  a learned accession tagger.
- https://zenodo.org/records/10691948 (webinar slides, Istrate, 2024-02-22)

### 1.5 Make Data Count Kaggle competition, "Finding Data References" (2025)
The task was to extract every dataset identifier (DOI or accession) from Europe
PMC OA papers and label each **Primary** ("raw or processed data generated as
part of this paper, specifically for this study") or **Secondary** ("raw or
processed data derived or reused from existing records or published data").
The rerun test set had about 2,600 articles; XML exists for about 75% of the
PDFs. Prize pool was $100k. MDC says it is "assessing how these models can be
put into practice". **[verified: Kaggle data page via r.jina.ai, MDC pages]**
The run dates (June 11 – Sep 9, 2025), the F1 metric on (article, dataset,
type) triples, and the top private score of about 0.80 F1 come from search
summaries only. **[secondary]** The page's example 6 shows label noise: a
standard "datasets presented in this study can be found in…" data
availability statement is labeled *Secondary*.
- **Reusable:** the **Primary/Secondary label definitions** (closest
  published standard to our "deposit statement vs reuse" split); the
  training labels plus open-source winning notebooks as a starting
  classifier; a warning to audit labels before trusting them.
- https://www.kaggle.com/competitions/make-data-count-finding-data-references ·
  https://makedatacount.org/kaggle-competition/

### 1.6 Coleridge Initiative "Show US the Data" (Kaggle 2021) → Democratizing Data
This was NLP to find *named* dataset mentions ("used in their work") in CHORUS
publisher full text. Federal partners included NIH. Scoring was a
Jaccard-based micro-**F0.5**. **[verified, Kaggle overview]** The winning
private scores were about 0.58 F0.5, from 1,610 teams. **[secondary]** The
winning models now run over ScienceDirect and then Scopus in the
**Democratizing Data** platform. Its key lesson is that subject-matter-expert
validation is unavoidable. For the acronym "HERD", **only 8 of 1,308 matches
(0.6%) were true positives**, while the full name "Higher Education Research
and Development Survey" was 100% correct. **[verified, HDSR 2024 "Turning
Visions Into Reality"]**
- **Reusable:** (a) the *alias-list + expert validation* workflow for
  name-based mentions (GTEx, HuBMAP, LINCS, 4DN, Kids First); (b) a direct
  warning for CFDE homographs: **SPARC** is also a protein (osteonectin),
  **HMP** is a common chemical abbreviation, **LINCS** and **4DN** collide
  less. Score full names and acronyms separately. (c) The models live in
  the Coleridge GitHub org.
- https://www.kaggle.com/competitions/coleridgeinitiative-show-us-the-data ·
  https://hdsr.mitpress.mit.edu/pub/os94ml33/release/2

### 1.7 ODDPub (Riedel, Kip & Bobrov 2020, Data Science Journal)
ODDPub is a keyword-category text-mining algorithm, published as an R
package, that flags **Open Data** (field-specific repository, generalist
repository, supplement) and **Open Code** in a paper. On 792 PubMed papers:
Open Data **sensitivity 0.73 / specificity 0.97**, Open Code 0.73 / 1.00.
**[verified]**
- **Reusable:** a cheap detector for *"this paper shares its own data"*. It
  is the right tool to separate data-availability-statement (primary)
  mentions from reuse mentions. Its keyword categories are easy to port to
  SQL/regex over `pmc.passages`.
- https://doi.org/10.5334/dsj-2020-042 · https://github.com/quest-bih/oddpub

### 1.8 DataSeer / PLOS Open Science Indicators
DataSeer runs NLP over full text to flag data sharing, code sharing,
preprints, protocols and registration. The design aimed for at least 85%
accuracy, checked by hand-auditing 100–200 random articles per corpus.
**Data sharing accuracy is 85% for PLOS articles and 81% for the non-PLOS
comparator set.** Data, methods and code are on Figshare. **[verified, PLOS
OSI FAQ]**
- **Reusable:** the *audit protocol* (stratified random 100–200 per corpus,
  report accuracy/sensitivity/specificity) as our validation template.
- https://explore.plos.org/osi-dashboard-faqs

### 1.9 Softcite (software mentions; closest mature *use-type* schema)
The gold-standard coding scheme records `mention_type` (software / algorithm
/ hardware / **database** / web platform / other). Its `software_was_used`
code is "true if the authors used or developed this software and false if
they only considered using the software or simply mentioned its existence".
**[verified]** The machine extractions cover about 24 M OA papers. Each
mention gets six purpose scores: {**used, created, shared**} × {local
mention, whole document}, each 0–1. F-scores are about 0.8. The data is
parquet on Zenodo. **[verified, README/tables.md]**
- **Reusable:** the **used/created/shared × mention/document** design maps
  directly onto our need. *created + shared* = deposit statement, *used* ≠
  *created* = reuse, and *mention only* = none of the three. Document-level
  aggregation fixes the case where a methods sentence says "used" but the
  DAS says "deposited". The softcite-extractions-oa repo has Go/Python
  tooling for the JSONL→parquet conversion.
- https://howisonlab.github.io/softcite-dataset/coding-scheme.html ·
  https://github.com/softcite/softcite-extractions-oa · data https://zenodo.org/records/15149379

### 1.10 Data-use typologies (qualitative)
- **Pasquetto, Borgman & Wofford 2019 (HDSR 1(2)).** Separates *use* (by the
  creators) from *reuse* (by others). Reuse runs on a continuum from
  **background/comparative** (ground-truthing, comparison) to
  **foreground** (the data is the focus of a new analysis). Integrative
  reuse often needs the creators' tacit knowledge, which is the "data
  creators' advantage". **[verified, HDSR full text]**
  https://hdsr.mitpress.mit.edu/pub/jduhd7og/release/7
- **Lafia et al. 2023, "How and why do researchers reference data?" (Data
  Science Journal, doi:10.5334/dsj-2023-010).** A typology of data
  references with **features** (access, actions, locations, styles, types)
  and **functions** (critique, describe, illustrate, interact, legitimize).
  It was coded on 30 ICPSR-citing papers. **[verified, arXiv abstract]** The
  action codes run along a citing → mentioning → using continuum.
  **[secondary, snippet of the PDF]** https://arxiv.org/abs/2302.08477
- **Lafia et al. 2021, "Detecting informal data references".** A sentence
  classifier tuned for recall (0.99), with ICPSR staff reviewing the
  candidates. **[secondary]** https://doi.org/10.7302/1671
- **SciCite (Cohan et al. 2019).** Three citation intents (background /
  method / result comparison), 11,020 labeled contexts. This is for
  paper-to-paper citations, but it is a ready-made "method" vs "background"
  signal. **[secondary]** https://huggingface.co/datasets/allenai/scicite
- **Reusable:** a defensible rubric for our "how is it used" axis (see §5).

### 1.11 Repository-side links (NCBI)
- **GEO.** Series records carry submitter-supplied PubMed citations, which are
  the *primary* paper (this is what `omicidx.publication_accession_linkage`
  holds). NCBI also keeps a separate citation listing that splits papers
  *about* GEO submissions from **third-party usage**. **[secondary: NCBI
  pages are reCAPTCHA-blocked from this host]** GEO's NAR 23-year update
  (2024, doi:10.1093/nar/gkad965) reportedly cites more than 31,000
  third-party papers, about one per seven submissions. **[secondary;
  numbers not confirmed]**
- **dbGaP.** Users must cite the study accession (phs#) and link to the study
  page. **[verified, dbGaP FAQ]** Approved users file annual progress
  reports listing publications, and approved projects' research-use
  statements appear on public study pages. **[secondary]** I found no public
  bulk export of annual-report publications. This is an open question, and
  NIH OSP/dbGaP may hold it.
- **Reusable:** repository links = primary or deposit papers. Text-mined
  mentions minus repository links ≈ candidate reuse. This is the
  Piwowar-style subtraction, done with tables we already have.

### 1.12 Large-scale omics reuse studies
- **Munteanu, …, Mangul, Bostan 2024 (ECCO conference abstract).** Covers
  5,547,235 PMC OA papers (2001–2024), of which **276,642 mention omics
  datasets** (GEO, SRA) by regex. Papers are classified primary/secondary by
  **publication date vs dataset release date**, validated at 97.6% / 97.4%
  accuracy. The abstract reports "58% of the publications reused" data,
  though the denominator is ambiguous: about 400k "omics-focused" papers. It
  also proposes a normalized reusability index, with ≥56% of datasets
  reused at least once. **[verified, abstract PDF]** Code is at
  https://github.com/bioinformatics-lab-utm/reusability_omics_data (exists
  per GitHub search, not inspected). This is a conference abstract, not
  peer-reviewed.
- **Perez-Riverol et al. 2019, "Quantifying the impact of public omics data"
  (Nat Commun 10:3512).** OmicsDI metrics: citations, **reanalyses** (both
  independent-lab and resource reanalyses such as Expression Atlas),
  downloads, views, and knowledge-base connections. As of March 2019:
  12,162 datasets with at least one reanalysis and 58,054 with at least one
  citation. Each reanalyzed dataset is reanalyzed 2.3 times on average.
  **[verified]** https://doi.org/10.1038/s41467-019-11461-w
- **Milham et al. 2018 (Nat Commun 9:2818).** INDI brain-imaging case
  study: **913 publications that "explicitly used" INDI data**, found by
  Google Scholar full-text search and then vetted. Google Scholar found 50
  ABIDE papers that a PubMed title/abstract search missed. **[verified]**
  Lesson: full-text search beats title/abstract search for reuse.
  https://doi.org/10.1038/s41467-018-04976-1
- **Reusable:** release-date-vs-publication-date as a cheap
  primary/secondary feature. It needs GEO/SRA release dates, which
  `omicidx.geo_series` / `sra_study` have. Also the reanalysis concept for
  derived deposits (a GSE built from another GSE).

---

## 2. CFDE / Common Fund–specific evidence of reuse

| Program | What exists | Tag |
|---|---|---|
| **CFDE overall** | The **CoC Working Group Final Report (2022)** says "The chief metric of success for the CFDE is discovery", meaning investigators using CF data for new purposes. Rec 1.3 is to track "publications resulting from DCC collaborations or CFDE data users". Rec 7.1 is to track "publications for data repositories akin to RePORTER grant tracking" and to use "data set specific DOIs or other reference annotations" to find where CFDE datasets are used. | verified |
| CFDE / C2M2 | Charbonneau et al. 2022 GigaScience (giac105): the GTEx portal "sees over 15,000 users a month" and "has enabled hundreds of published studies" reusing GTEx data. No method or count is given. | verified |
| **GTEx** | NHGRI Director's Report (Feb 2017): **>220 papers using GTEx data, mostly from non-consortium members**, plotted as portal vs dbGaP × consortium vs non-consortium; >9,000 registered users; 48,826 expression profiles downloaded. The method is not described. | verified (slide) |
| **All CF programs** | Common Fund "Program Publications" pages (GTEx, Kids First, …) are "automated on a monthly schedule based on acknowledgement of NIH Common Fund award numbers … not an exhaustive or error-free account". These are **grant-acknowledgment** lists (consortium output), not reuse. | verified |
| **SPARC** | Milora et al. 2026 (Bioelectron Med, PMC13488270): **711 research articles citing SPARC Phase 1 grants**, built from an iSearch/iCite grant portfolio, plus portal downloads from Google Analytics/Pennsieve. This is again grant-based, not dataset-reuse-based. | verified |
| **HuBMAP** | Asks users to "cite each HuBMAP dataset used, by including the dataset DOI". The HRA paper (Nat Methods 2025, PMC11978508) gives **87,310 unique portal users, Jan 2021–Dec 2023**, which is web traffic, not reuse. | verified |
| **HMP** | No permission needed. The FAQ asks users to "cite the HMP consortium papers", so reuse mostly shows up as flagship-paper citations or SRA/phs000228 accessions. | verified |
| **4DN** | The portal has a curated "4DN data re-use" page: "Selected external publications that make use of 4DN data". It is a hand-picked positive set. | verified (page exists; contents are JS-rendered) |
| **LINCS** | MaayanLab/LINCS-Publications-Report is a notebook counting internal (center) vs external publications "using LINCS tools". | verified (README) |
| **Kids First** | Asks for dbGaP accession acknowledgment. The publication list is grant-based, as above. | secondary |
| **Metabolomics Workbench** | Assigns study DOIs (ST IDs). I found no published reuse analysis. | secondary |
| **NIH GREI** | GREI CoC WG report (2025): GREI repositories adopted DataCite + Make Data Count for usage (views/downloads) and data citations. The WG recommends tying metrics to "real-world user stories" and that NIH "consider a mechanism for how datasets are cited and referenced in publications". | verified |

**Bottom line:** I found **no published, method-documented measurement of
literature reuse for any CFDE dataset**, and none of co-use across CF
programs. Program reporting falls into three kinds: grant-acknowledgment
portfolios (iSearch/iCite), web analytics, and curated showcase lists. The
2022 CoC report explicitly asks for what this project is building.
(Absence-of-evidence claim: based on the searches listed below, not
exhaustive.)

---

## 3. Co-use / data integration

- **Yu & Romero 2024, "Does the use of unusual combinations of datasets
  contribute to greater scientific impact?" (PNAS 121:e2402802121).** Uses
  ICPSR's curated paper→dataset bibliography: more than 30,000 papers and
  more than 5,000 datasets. Papers using multiple datasets get more
  citations. **Atypicality** of a paper's dataset combination is measured
  with the **Rao–Stirling diversity index** (range 0.25–0.92) and predicts
  impact beyond topic atypicality. Combining datasets is rare. **[verified]**
  https://doi.org/10.1073/pnas.2402802121 · PMC11474085
- **Hemphill et al. 2024, MICA dataset (Sci Data 11:442).** 10,605 ICPSR
  studies × 94,755 publications (1963–2022), with curation histories and
  usage stats. One publication row can list multiple studies, which is the
  substrate for co-use networks. **[verified]**
  https://doi.org/10.1038/s41597-024-03303-2
- **Lafia et al. 2022 (QSS, "Subdivisions and crossroads").** Community
  detection on the ICPSR dataset co-citation network. **[secondary]**
  https://doi.org/10.1162/qss_a_00209
- **Reusable:** paper × dataset incidence matrix → (a) **co-use counts**
  (bipartite projection: datasets linked by shared papers); (b)
  **Rao–Stirling** with distance = 1 − cosine similarity of dataset
  "profiles" (here, CFDE program or data type); (c) community detection on
  the projected graph. The ICPSR bibliography is curated, so their papers
  are true uses. Ours are mined mentions, so restrict co-use to mentions
  classified as *use* before projecting, or deposit statements listing
  several accessions will inflate co-use.

---

## 4. Tooling at scale: engines and reported precision/recall

| System | Engine | Scale | Reported accuracy | Tag |
|---|---|---|---|---|
| Europe PMC ANA (Whatizit) | dictionary/regex + checks | all EPMC OA | P 100% (manual), R 60% ENA / 94% UniProt / 92% PDB | verified |
| CZI (Data Citation Corpus) | SciBERT NER + identifiers.org resolve | ~5 M EPMC papers, 44 repos | P 0.74 / R 0.98 (SciBERT); P 0.90 / R 0.85 (GPT-2) | verified |
| Softcite | Grobid-based NER + purpose classifier | ~24 M OA PDFs | F ≈ 0.8 | verified |
| ODDPub | keyword categories (R) | any | Sens 0.73 / Spec 0.97 (open data) | verified |
| DataSeer (PLOS OSI) | NLP + repository matching | PLOS + comparator | 85% / 81% accuracy (data sharing) | verified |
| Coleridge winners / Democratizing Data | transformer extraction + alias match + SME review | Scopus subset | ~0.58 F0.5 (Kaggle); acronym precision can be 0.6% | mixed |
| MDC Kaggle 2025 winners | LLM/NER + Primary/Secondary classifier | ~2.6k test papers | ~0.80 F1 (top) | secondary |
| Munteanu/Mangul | regex + release-date rule | 5.5 M PMC OA | 97.6% / 97.4% primary/secondary accuracy | verified (abstract) |

Pattern: **accession regex + resolve-against-registry** gives high precision
almost for free. Recall is the weak side (footnotes, supplements, ranges like
"GSE1234–GSE1240", tables). **Name mentions** need alias lists and human
validation, and acronym homographs are the main failure mode.

---

## 5. What to borrow

1. **Mention-role rubric.** Combine MDC's Primary/Secondary, Softcite's
   used/created/shared, and Pasquetto's background/foreground into one
   label set per (paper, dataset) pair:
   - `deposit`: the paper generated and shared the data (DAS or
     "deposited under"). ODDPub keywords and the MDC "Primary" definition
     apply.
   - `reuse-analysis`: the data is the object of analysis (foreground).
   - `reuse-methods`: the data is used to build or benchmark a method,
     tool or resource.
   - `reuse-background`: comparison, validation or lookup (background).
   - `mention`: named or cited, no evidence of use.
   Score at both mention and document level (the Softcite design), and let
   the document level decide.
2. **Primary-vs-reuse heuristics, cheapest first:** (a) repository link
   (`omicidx.publication_accession_linkage`) ⇒ deposit paper; (b) paper
   date ≤ dataset release date ⇒ deposit (Munteanu); (c) author-surname
   overlap with submitters ⇒ self-use (Piwowar & Vision); (d) section type,
   where DAS or ACK_FUND sections lean deposit and METHODS/RESULTS lean use;
   (e) an LLM/classifier only for the residue.
3. **Two-channel detection.** Channel A is accessions (GSE/phs/PRJNA/ST/
   DOI prefixes) resolved against `lake.omicidx.*` and C2M2. This is
   high-precision and borrows the CZI resolve step. Channel B is program
   names with an alias list, scored separately for full name vs acronym and
   gated on SME/LLM review (Democratizing Data's HERD lesson; watch SPARC
   and HMP).
4. **Pull in the Data Citation Corpus v4.1** (2 GB, CC0) as a second source
   of links. Run a set difference against our Europe PMC annotations to
   measure what each channel misses.
5. **Validation protocol.** Hand-audit 100–200 random pairs per stratum
   (PLOS OSI), report P/R/accuracy, and use 4DN's "data re-use" page and
   the MDC Kaggle labels as external positive sets.
6. **Do not count flagship-paper citations as reuse.** Only 6% were reuse
   in Piwowar & Vision's sample. Use them only as a candidate pool for
   HMP/GTEx, where the program asks for consortium-paper citation.
7. **Co-use metrics.** Use the paper × dataset incidence on *use*-labeled
   pairs only. Report pairwise co-use counts across CFDE programs and
   CFDE × non-CFDE NIH repositories, plus Rao–Stirling atypicality
   (Yu & Romero) if we want an impact angle.
8. **Frame the output against the 2022 CFDE CoC report**, which names data
   reuse as "the chief metric of success" and asks for RePORTER-like
   publication tracking (Recs 1.3, 7.1).

## Open questions

- Is there an internal NIH/dbGaP export of approved-user annual-report
  publications? That would be the gold standard for controlled-access reuse
  (Kids First, GTEx, HMP phs000228).
- Has the GEO third-party citation listing (the "31,000 papers" figure) been
  published as a download? It could serve as ground truth for GEO-based
  CFDE datasets. I could not reach the NCBI pages from this host.
- What licenses and quality do the MDC Kaggle 2025 winning models have? MDC
  says it is still assessing them for deployment.

## Reproduction notes

- Full texts were fetched from the Europe PMC REST API (no reCAPTCHA):
  `curl -s https://www.ebi.ac.uk/europepmc/webservices/rest/<PMCID>/fullTextXML`
  for PMC3792178, PMC3667078, PMC11474085, PMC6053414, PMC6683138, PMC9677336,
  PMC11978508, PMC13488270. Tags were stripped and the text grepped.
- PDFs (CZI webinar, GREI report, CFDE CoC WG report at
  https://dpcpsi.nih.gov/sites/default/files/Day2-1225PM-Final-Report-CFDE-CoC-WG-HorwitzWilder_.pdf,
  NHGRI Feb-2017 Director's Report p.61, Munteanu abstract) were parsed with
  `uvx --from pypdf`.
- Kaggle, HDSR and other Cloudflare-blocked pages were fetched through
  `https://r.jina.ai/<url>`.
- Zenodo versions: `curl -s "https://zenodo.org/api/records/16546069/versions?size=20"`.
- Scratch is in `/data/davsean/tmp/c_prior/` (~5 MB). I did not write to the
  lake. One read-only lake query (PMC10767856 in `pmc.passages`) returned 0
  rows; it was not followed up.
