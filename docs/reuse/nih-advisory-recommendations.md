# What NIH's advisory bodies asked for, and how the CFDE data-reuse evaluation answers it

**Purpose.** This note shows the CFDE program office and the Council of Councils that our data-reuse evaluation answers questions that NIH's own advisory bodies, strategic plans and policies have already asked. Each entry below gives the source, the verbatim recommendation, and one line on what our pipeline delivers against it. A crosswalk table at the end summarizes the mapping.

**Method.** I used primary sources only: Council of Councils (CoC) working-group reports, CoC minutes, concept-clearance slides and one-pagers on dpcpsi.nih.gov, NIH strategic plans, NIH Guide notices, and ODSS and Common Fund pages. Every PDF and HTML file cited here is saved under `/data/davsean/tmp/coc/`. Text was extracted with `pypdf` (`/data/davsean/tmp/coc_pdf2txt.py`), which writes a `.txt` next to each PDF with a `[pN]` marker for each PDF page. Every blockquote below was checked mechanically against that extracted text, after normalizing whitespace and line-break hyphens. Page numbers are **PDF page numbers** (the `[pN]` markers). Where a document prints its own page numbers that differ, I say so.

**Retrieved 2026-12-07.** One host blocked this machine: `acd.od.nih.gov` returned a Cloudflare 403, and `r.jina.ai` was blocked there too. The ACD DIWG report therefore comes from the Internet Archive copy of the same NIH URL (see §13).

## Our pipeline: deliverables referenced below

Status is as of 2026-12-07. "Built" means merged on `main` of this repo and runnable. "In progress" means a worker on the reuse investigation is producing it now. "Planned" means a lead decision or an issue exists, but no code yet.

| Code | Deliverable | Where | Status |
|---|---|---|---|
| **D1** | Program publication tracking: papers that acknowledge CFDE grants (RePORTER + iCite), forward citations and the grants that fund the citing papers, and the reproducible Common Fund "PPST" Europe PMC search with Awardee / User / Broader Influence tiers | `flows.publications`, `flows.citing_*`, `flows.pubsearch_run`; `docs/pubsearch/SPEC.md` | built |
| **D2** | Inventory of CFDE datasets in NIH and other repositories: GEO/SRA/BioProject/dbGaP accessions, dataset DOIs, and resource IDs per program, from C2M2/DRC metadata and from the programs' own papers | C2M2 + DRC ingest built (`flows.c2m2`, `flows.drc`); the inventory itself is worker B's `docs/reuse/cfde-dataset-inventory.md` | in progress |
| **D3** | Corpus-wide mining of accessions and program/resource names in PMC open-access full text, with section context (Methods, Data availability, References, ...) | worker A benchmark (`experiments/pmc_text/`), worker B first cut from Europe PMC annotations; output planned as cdsci-lake tables | in progress |
| **D4** | Deposit-vs-reuse classification of each mention: own deposit statement / secondary analysis / methods or benchmark use / background mention | labeling rubric (worker B); classifier planned (Cloudflare Clef decision model) | in progress (rubric), planned (classifier) |
| **D5** | External vs internal reuse: raw grant-overlap and author-overlap facts per (paper, program), with "external" as a derived, configurable flag | lead decision 2026-12-07 | planned |
| **D6** | Co-use: papers that use datasets from two or more CFDE programs, or a CFDE dataset together with other NIH datasets | worker B first cut | in progress |
| **D7** | dbGaP approved-user publication lists for CFDE dbGaP studies, as ground truth for controlled-access reuse | [etl#82](https://github.com/seandavi/cfde-atlas-etl/issues/82) | planned |
| **D8** | Portal usage: GA4 page views, geography and traffic sources per CFDE web property; GitHub activity for CFDE code | `flows.ga`, `flows.github` | built |
| **D9** | Evidence sentences: the exact sentence of full text behind each hit, which can be turned into use cases | `flows.pubsearch_evidence` (built for pubsearch hits); D3/D4 carry section and snippet for reuse hits | built (pubsearch), in progress (reuse) |

Known limits that apply to everything below: D3 covers PMC open-access full text only, so counts are lower bounds. Reuse is mostly cited by accession or portal name, not by dataset DOI (see the common brief: about 85% of DOI-prefix hits were the authors' own data-availability statements). MoTrPAC C2M2 currently fails to load (etl#76).

---

## 1. CFDE Council of Councils Working Group, Final Report (May 2022)

- **Body:** Council of Councils, CFDE Working Group (co-chairs Rick Horwitz and Elizabeth Wilder). Charged in May 2021. The Council accepted the report in May 2022, and the NIH Director approved it on June 7, 2022 (per the WG page).
- **URL:** https://dpcpsi.nih.gov/sites/default/files/Day2-1225PM-Final-Report-CFDE-CoC-WG-HorwitzWilder_.pdf (NIH also hosts a mirror at `beta.nih.gov/sites/default/files/migrated_media/2026-09/...`)
- **WG page (charge, history):** https://dpcpsi.nih.gov/council/working-groups/cfde
- **Local:** `cfde_wg_2022.pdf`, text `wg.txt`; WG page `cfde_wg_page.html`
- **Local text:** `wg.txt`

Executive summary (p3), the success criterion the whole evaluation is built to measure:

> The driving objective behind the CFDE is to foster scientific discovery through the reuse of data. The chief metric of success for the CFDE is discovery: if the CFDE is successful, in five years, many investigators will be using Common Fund data for new discoveries and new purposes.

**Answer:** D3 + D5 count distinct papers and investigators outside the programs that reuse each program's data, by year. This is the "many investigators … new purposes" number, measured at the five-year mark (2027).

Recommendation 1.2 (p7):

> Recommendation 1.2: Continued attention must be devoted to incentivizing data generators, infrastructure engineers, and CFDE data/tool users to ensure a healthy, sustainable ecosystem.

> For example, the CFDE should encourage and train users to cite CFDE data and tools in their publications.

**Answer:** D2 + D3 measure *how* users cite CFDE data today: by accession, dataset DOI, portal name or paper. That gives DCCs an evidence base for citation guidance.

Recommendation 1.3 (p7):

> Recommendation 1.3: The CFDE should both enable and encourage data users, demonstrating utility through publications and use cases.

> For example, tracking and highlighting publications resulting from DCC collaborations or CFDE data users would help to establish utilization and provide a means for recruitment and training.

**Answer:** D1 tracks publications from DCCs and awardees (built). D3 + D5 add data users who never acknowledge a CFDE grant. D9 supplies the sentences for highlights.

Recommendation 2.5 (p9):

> Recommendation 2.5: Show the usefulness of the data and what users can do with them through powerful use cases.

**Answer:** The D4 "secondary analysis" and "methods/benchmark" classes, with D9 evidence sentences, give a ranked list of real use cases, each pinned to a paper.

Recommendation 4.4 (p12):

> Recommendation 4.4: Assess the user base in the data ecosystem to assess the impact of the training and identify groups that are not currently being served by the training.

**Answer:** D5 (external reusers, their grants and institutions via RePORTER on citing papers) plus D8 (GA4 geography and traffic) describe who uses the data. D1 `citing_grants` already identifies the institutes that fund downstream work.

Recommendation 5.1 (p12–13):

> Recommendation 5.1: The CFDE should use uniform metrics across data sets to assess the appropriate level of availability.

> If usage metrics indicate little to no usage of such data, the data could be moved to cheaper, less available modes of storage.

**Answer:** One pipeline (D2 → D3 → D4) applied identically to every program yields per-dataset reuse counts that are comparable across programs. That is the "uniform metric" input to sustainability decisions.

Recommendation 7.1 (p16):

> Recommendation 7.1: The CFDE should incorporate metrics used by other NIH activities to evaluate funding allocation to data resources.

> NCBI has used metrics for evaluating their data resources for many years. Tracking publications for data repositories akin to RePORTER grant tracking could help pinpoint where data sets are used. Additionally, data set specific DOIs or other reference annotations could help determine when CFDE data sets are in use in newer applications or used in a publication.

**Answer:** This is the closest match to what we are building. D3 is "publication tracking for data repositories akin to RePORTER", keyed on accessions and other reference annotations. D2 measures how far dataset DOIs reach today. Finding so far: DOIs mostly appear in the depositors' own papers.

Recommendation 7.2 (p16):

> Recommendation 7.2: The CFDE should leverage NCBI and other NIH data resources as long-term repositories for Common Fund data and tools.

**Answer:** D2 records which CFDE datasets already sit in GEO/SRA/BioProject/dbGaP. Those accessions are also what makes D3 reuse tracking possible.

Background session notes (Appendix, p29), from the WG's session with ODSS and NCBI:

> NCBI evaluates funding allocation to data resources based on usage metrics of the resources.

## 2. CoC votes on the WG report (May 2022) and the CFDE Phase 2 concept (Sept 2022)

- **May 19–20, 2022 minutes:** https://dpcpsi.nih.gov/sites/default/files/2024-06/Council-of-Councils-May-2022-Meeting-Minutes-508_signed.pdf (agenda: https://dpcpsi.nih.gov/council/may-19-20-2022-agenda). Local `coc_may2022_minutes.pdf`.
- **Sept 8–9, 2022 minutes:** https://dpcpsi.nih.gov/sites/default/files/Sept-2022-Council-minutes-Combined-12.5.22_508_final_signed2.pdf (agenda: https://dpcpsi.nih.gov/council/september-8-9-2022-agenda). Local `coc_sept2022_minutes.pdf`.
- **Phase 2 concept slides (Kinsinger):** https://dpcpsi.nih.gov/sites/default/files/Day-2-1230PM-CF-Concept-CFDE-Kinsinger-508.pdf, local `cfde_concept_2022_kinsinger.pdf`.
- **Phase 2 concept one-pager:** https://dpcpsi.nih.gov/sites/default/files/Day-2-1230PM-CF-Concept-CFDE-Kinsinger-onepager-508.pdf, local `cfde_concept_2022_onepager.pdf`.
- **Local text:** `coc_may2022_minutes.txt`, `coc_sept2022_minutes.txt`, `cfde_concept_2022_kinsinger.txt`, `cfde_concept_2022_onepager.txt`

May 2022 minutes (p20–21): the WG summary as recorded, and the vote.

> The chief metric of success for the CFDE is discovery—if the CFDE is successful, in 5 years investigators will be using Common Fund data for new discoveries and purposes.

> A motion for concurrence with the Working Group Report on the CFDE was forwarded and seconded. The motion passed with one abstention.

Phase 2 one-pager (p1): the program goal NIH adopted.

> CFDE’s driving focus is to foster scientific discovery through (re)use of data generated by the Common Fund (CF) programs.

> CFDE will be considered a success if many investigators use CF data for new discoveries and purposes.

Phase 2 slides: the success metrics attached to each initiative.

> The chief metric of success is discovery: If the CFDE is successful, in five years many investigators will be using Common Fund data for new discoveries and new purposes.

(p3, "CFDE CoC Working Group – Key Observations and Recommendations")

> Success Metric: Uptake of trainings, growth in the number of investigators using CF data and resources

(p13, Training and Outreach)

> Pilot Projects Enhancing Utility of Common Fund Data (Outreach): Promote the reuse of datasets and resources from multiple CF programs (5x)

(p13)

> Success Metric: Cohesive program with an annual evaluation process to drive continuous improvement

(p14, Integration & Coordination Center)

Sept 2022 minutes (p19): the vote.

> A motion to approve the CFDE Phase 2 concept was forwarded and seconded. The motion passed with no abstentions.

**Answer:** "Growth in the number of investigators using CF data" is a D3 + D5 time series. The Phase 2 goal of reuse "from multiple CF programs" is D6 (co-use). These are the success metrics the Council approved, so our numbers report directly against the approved concept.

## 3. CFDE concept clearance, Sept 2019 (engaging the DCCs)

- **Body/date:** Common Fund concept clearance, CoC meeting Sept 6, 2019 (approved; per the WG page, "In September 2019, the Council of Councils approved a concept to engage the Data Coordinating Centers").
- **Background:** https://dpcpsi.nih.gov/sites/default/files/CoC_Sept_2019_1.25PM-CF_Initiative%203_CF_Data_Ecosystem_background_508.pdf, local `cfde_concept_2019_bg.pdf`
- **Slides:** https://dpcpsi.nih.gov/sites/default/files/CoC_Sept_2019_1.25PM-CF_Initiative_3_CF_Data_Ecosystem_Wilder_Kutkat.pdf, local `cfde_concept_2019_slides.pdf`
- **Local text:** `cfde_concept_2019_bg.txt`

Background (p1):

> 4) increasing reuse of data and tools after a program ends, and 5) providing a pathway to sustainability after CF programs end.

> Long term sustainability of data will depend on user demand, so a key function of the CFDECC will be to assess the utility of each of the data sets within the CFDE.

**Answer:** D3 + D4 give per-dataset reuse counts. They also run on programs that have ended (GTEx, HMP, LINCS, KOMP2), which is exactly "reuse … after a program ends".

## 4. Concept clearance "Awards that Encourage Use of Common Fund Data" (May 2019)

- **Body/date:** Common Fund concept clearance, CoC May 17, 2019. Approved unanimously (minutes p12).
- **Slides (Roy):** https://dpcpsi.nih.gov/sites/default/files/CoC_May_2019_1.15PM_Data_Use_Awards_Concept_Clearance_508.pdf, local `cf_datause_2019_slides.pdf`
- **Background:** https://dpcpsi.nih.gov/sites/default/files/CoC_May_2019_Data-Use-Awards-concept-for-clearance_508.pdf, local `cf_datause_2019_bg.pdf`
- **Minutes:** https://dpcpsi.nih.gov/sites/default/files/COC_May_2019_Minutes_June242019_final_508.pdf, local `coc_may2019_minutes.pdf`
- **Local text:** `cf_datause_2019_slides.txt`, `cf_datause_2019_bg.txt`, `coc_may2019_minutes.txt`

Slides (p3):

> Goals: To be assessed by number of users drawn to the data resources and publications that cite them

Background (p1):

> Publications resulting from these projects will further enhance the uptake of these data sets by providing case studies of how data can be used.

Minutes (p12), discussant Kristin Ardlie and the vote:

> Dr. Ardlie suggested outreach efforts to increase the use and citation of the data sets.

> The motion passed unanimously.

**Answer:** This is the earliest Council-approved CFDE-family metric: users and publications that cite the data resources. D1 covers publications that acknowledge the grants. D3 covers publications that cite the data. This program later became the Phase 2 "Pilot Projects Enhancing Utility" sub-initiative, so D3 can also check whether those awardees' papers actually reuse CF data.

## 5. NIH charge to the CFDE Integration and Coordination Center (RFA-RM-23-002)

- **Body/date:** NIH Common Fund (OSC) funding opportunity, 2023 (application due June 2023 per the posting; expired). This is a charge from NIH, not an advisory recommendation. It implements the Phase 2 "annual evaluation" success metric.
- **URL:** https://grants.nih.gov/grants/guide/rfa-files/RFA-RM-23-002.html, local `RFA-RM-23-002.html`
- **Local text:** `RFA-RM-23-002.txt`

> Establish evaluation metrics that can be used to monitor progress against CFDE programmatic goals Work with participating CFDE DCCs, Centers, and Initiatives to establish automated methods for collecting metrics, including FAIRness assessments.

(Evaluation Core, Research Strategy)

> Once an evaluation plan is in place, the Evaluation Core will need to work with participating CFDE DCCs, Centers and initiatives to gather the necessary metrics and produce an annual report that aggregates the metrics, interprets the findings, and issues recommendations.

**Answer:** Our reuse metrics are automated and reproducible (scheduled flow scripts + SQL views, re-runnable per program). They can feed the ICC's annual evaluation directly instead of a one-off analysis.

## 6. GREI Council of Councils Working Group Report (2025)

- **Body/date:** Council of Councils, Generalist Repository Ecosystem Initiative WG (appointed May 2024). Presented May 29, 2025, and accepted ("The motion passed with no abstentions," May 2025 minutes p6).
- **URL:** https://dpcpsi.nih.gov/sites/default/files/2025-06/1045-GREI-Recommendations-Report-508.pdf, local `grei_report_2025.pdf` (identical text to worker C's `/data/davsean/tmp/c_prior/ft/grei.txt`)
- **WG page:** https://dpcpsi.nih.gov/council/working-groups/generalist-repository-ecosystem-initiative-grei-working-group
- **Minutes:** https://dpcpsi.nih.gov/sites/default/files/2025-09/DPCPSI-CoC-May-2025-Minutes-July-7-2025-Final-Signed-508.pdf, local `coc_may2025_minutes.pdf`
- **Local text:** `grei_report_2025.txt`, `coc_may2025_minutes.txt`

Final recommendations (p4):

> 3. Develop metrics to quantify frequency and impact of biomedical research data reuse.

Recommendation 1.1 (p8):

> 1.1: DATA REUSE BY BIOMEDICAL RESEARCHERS MUST BE THE HIGHEST PRIORITY.

> While the prior use cases were useful organizing principles in the earlier stages of GREI’s development, the working group strongly desires to see them evolve into actual user stories and case studies.

Recommendation 3 (p12):

> Working with the community, GREI awardees used DataCite and MakeData Count as a standard to focus on repository usage (i.e., page views and downloads) and data citations (i.e., connecting data to publications).

Recommendation 3.1 (p12):

> Building on the early work in the GREI initiative, the working group recommends that NIH focus on illustrating the impact of data reuse from generalist repositories and tie these metrics back to real-world user stories and case studies.

> The working group recommends that metrics identification, development, and implementation should be prioritized by the magnitude of their impact on NIH-funded researchers.

> The working group also recommends that NIH consider a mechanism for how datasets are cited and referenced in publications.

**Answer:** The recommendation targets generalist repositories, but the ask carries over to CFDE: metrics for the *frequency* (D3) and *impact* (D4 reuse type) of reuse, tied to user stories (D9), weighted toward NIH-funded researchers (D1/D5 grant linkage of citing papers). Our DOI-vs-accession finding (D2) bears directly on the "mechanism for how datasets are cited".

## 7. CoC Working Group on Science of Science, Final Report (Aug 20, 2026)

- **Body/date:** Council of Councils Working Group on Science of Science. Report dated August 20, 2026. Presented for a vote at the Sept 10–11, 2026 CoC meeting. **The vote outcome is not verified:** the Sept 2026 minutes were not posted as of 2026-12-07.
- **URL:** https://dpcpsi.nih.gov/sites/dpcpsi/files/2026-09/1-145PM-Council-WG-Report-Science-of-Science-508.pdf, local `scisci_wg_report_2026.pdf`; slides `scisci_wg_slides_2026.pdf`
- **Agenda:** https://dpcpsi.nih.gov/council/sept-10-11-2026-agenda
- **Local text:** `scisci_wg_report_2026.txt`

Recommendation 12 (p27–28; printed page numbers match):

> Recommendation 12: Promote standards for data usage descriptors to support responsible data reuse and reproducibility.

> But access to data alone is not enough: researchers need structured metadata that link datasets to publications, authors, and institutions, as well as data trustworthiness to support reproducibility and public confidence.

> NIH should consider using new tools that can generate data usage statistics that demonstrate how datasets are used by employing validated LLMs to mine scientific publications.

> Application of these descriptors could strengthen NIH investments by showing which data are used most, by whom, and where gaps or risks exist.

**Answer:** This is nearly a spec for our pipeline. D3 mines publications for dataset links. D4 classifies *how* each dataset is used, with a validated LLM decision model (planned, Clef). D5 answers "by whom" (authors, institutions, grants). D2 + D3 answer "which data are used most". It is also the newest advisory text, so it is the strongest hook for the Council.

## 8. NIH Strategic Plan for Data Science (2018)

- **Body/date:** NIH (ODSS), June 2018.
- **URL:** https://datascience.nih.gov/sites/default/files/NIH_Strategic_Plan_for_Data_Science_Final_508.pdf, local `sp2018.pdf`
- **Local text:** `sp2018.txt`

Objective 2-1, Modernize the Data Repository Ecosystem (p13):

> NIH will establish procedures and metrics to monitor data usage and impact—including usage patterns within individual datasets.

Goal 2 Evaluation (p15):

> potential measures of progress include, but are not limited to: data-resource use metrics (overall and individual datasets);

> quantity and use of datasets deposited (over baseline) and linked to publications in PubMed Central;

Objective 3-3, Improve Discovery and Cataloging Resources (p19):

> Promote community development and adoption of uniform standards for data indexing, citation, and modification-tracking (data provenance).

Objective 5-2, Enhance Stewardship (p25):

> NIH will collaborate with its stakeholders—including academia, other U.S. and international funding agencies, journals, and the private sector—to establish a wide range of metrics to dynamically measure data use, utility, and modification, as well as measures of the operational efficiency of the resources themselves.

> Develop standard use, utility, and efficiency metrics and review expectations for data resources and tools.

**Answer:** "Use of datasets deposited … and linked to publications in PubMed Central" is literally D2 (deposits) joined to D3 (PMC full-text mentions), at individual-dataset grain.

## 9. NIH Strategic Plan for Data Science 2025–2030

- **Body/date:** NIH (ODSS), 2025. ODSS presented the update to the CoC in Sept 2023 (`sp_update_2023_slides.pdf`).
- **URL:** https://datascience.nih.gov/sites/datascience/files/2025-05/NIH%20Strategic%20Plan%20for%20Data%20Science%202025-2030.pdf (linked from https://datascience.nih.gov/nih-strategic-plan-data-science), local `sp2025.pdf`
- **Local text:** `sp2025.txt`
- PDF pages are two-page spreads, so the printed page numbers differ. The PDF page is given first.

Introduction (PDF p4):

> New opportunities and guidelines are needed to enhance trustworthy data repositories that align with community expectations and contain open metrics that demonstrate the impact of data sharing.

Objective 1-1, implementation tactic (PDF p8):

> Develop metrics to measure data sharing, reuse, and impact.

Objective 1-3, implementation tactic (PDF p11):

> Promote shared data management practices, utilize open metrics for impact, including enhancing data citation practices, and guide data preservation and long-term data archiving.

> Develop a comprehensive, coherent, acceptable sustainability framework for identifying and supporting the most widely used and impactful NIH data resource portfolio.

Goal 1, measures of progress (PDF p11):

> Potential measures of progress for this goal include data-resource key performance indicators for data resources and individual datasets, quantity and interoperability of databases and knowledgebases, quantity and citations of datasets deposited (over baseline), ability to find datasets across multiple resources, and data lifecycle FAQs.

Goal 4 (federated data infrastructure), measures of progress (PDF p22):

> increase the ability to use data across the NIH data ecosystem as measured by publications.

**Answer:** D3 gives per-dataset reuse counts (the KPI for "individual datasets"). D6 gives "use data across the NIH data ecosystem as measured by publications". Results land as open tables, which addresses "open metrics".

## 10. NIH DMS Policy supplement: desirable characteristics of repositories (NOT-OD-21-016)

- **Body/date:** NIH Office of the Director, Guide notice released Oct 29, 2020 (supplement to the DMS Policy NOT-OD-21-013, effective Jan 25, 2023).
- **URL:** https://grants.nih.gov/grants/guide/notice-files/NOT-OD-21-016.html, local `NOT-OD-21-016.html`
- **Local text:** `NOT-OD-21-016.txt`

> A. Unique Persistent Identifiers : Assigns datasets a citable, unique persistent identifier (PID), such as a digital object identifier (DOI) or accession number, to support data discovery, reporting (e.g., of research progress), and research assessment (e.g., identifying the outputs of federally funded research).

> F. Broad and Measured Reuse : Makes datasets and their metadata available with broadest possible terms of reuse; and provides the ability to measure attribution, citation, and reuse of data (i.e., through assignment of adequate metadata and unique PIDs).

**Answer:** NIH policy names accession numbers, not only DOIs, as citable PIDs for research assessment. D3 uses exactly those accessions to measure attribution, citation and reuse.

## 11. ODSS concept clearance (renewal): Established Biomedical Data Repositories and Knowledgebases (Sept 2025)

- **Body/date:** ODSS concept clearance presented to the CoC on Sept 12, 2025 (Day 2).
- **One-pager:** https://dpcpsi.nih.gov/sites/default/files/2025-09/Day-2-130PM-ODSS-Concept-DRKB-Gregurick-Chandramouliswaran-Duncan-onepager.pdf, local `drkb_concept_2025_onepager.pdf`
- **Slides:** https://dpcpsi.nih.gov/sites/default/files/2025-09/Day-2-130PM-ODSS-Concept-DRKB-Gregurick-Chandramouliswaran-Duncan.pdf, local `drkb_concept_2025_slides.pdf`
- **Local text:** `drkb_concept_2025_onepager.txt`, `drkb_concept_2025_slides.txt`

One-pager (p1):

> The program focuses on impact and methods used to engage research community(ies), demonstrate impact through citations, data, or information, and demonstrate coordination across a field or fields of study.

> Funded resources must demonstrate usage, utility, and scientific impact and openly share metrics.

Slides (p9), outcome of the 2025 repository/knowledgebase meeting:

> Scientific panels addressed the significance of good metadata for making data FAIR and the necessity of standardized metrics to track the impact of data sharing.

**Answer:** CF resources that move to IC or ODSS resource funding after their program ends will have to show usage, utility and impact through citations. D1–D3 per resource is that evidence, produced the same way for every resource.

## 12. NIH Metrics for Data Repositories and Knowledgebases: Working Group Report (Sept 2021)

- **Body/date:** NIH Lifecycle and Metrics WG + NIH Metrics for Repositories (MetRe) WG (ODSS). File dated Sept 15, 2021.
- **URL:** https://datascience.nih.gov/sites/default/files/Metrics-Report-2021-Sep15-508.pdf, local `metre_report_2021.pdf`
- **Local text:** `metre_report_2021.txt`

Executive summary (p1):

> However, many respondents also indicated that they would like to collect additional metrics but currently do not or cannot because of lack of tools for doing so.

Phase 2 survey design (p6):

> The measurement of scientific contribution impact metrics among repositories are inconsistent, making it hard to compare across repositories. For example, bibliometrics is extremely complex and is currently being examined by other groups (Make Data Count , COUNTER , Scholix ).

**Answer:** NIH's own repository-metrics survey found that scientific-contribution (publication) metrics are the least consistent and the least tooled. A shared, uniform publication-based reuse pipeline (D1 + D3) fills that gap for the CF data resources.

## 13. ACD Data and Informatics Working Group (DIWG) report (June 2012)

- **Body/date:** Advisory Committee to the NIH Director, DIWG (co-chairs David DeMets and Lawrence Tabak). Report to the ACD, June 2012. The retrieved PDF's title page reads "Draft Report to The Advisory Committee to the Director".
- **URL:** https://acd.od.nih.gov/documents/reports/DataandInformaticsWorkingGroupReport.pdf. **Blocked from this host** (Cloudflare 403, and also via r.jina.ai). Retrieved from the Internet Archive: https://web.archive.org/web/20231102044126id_/https://www.acd.od.nih.gov/documents/reports/DataandInformaticsWorkingGroupReport.pdf. Local `diwg_report_2012.pdf`.
- **Local text:** `diwg_report_2012.txt`

Recommendations 1b and 1c (p6):

> The NIH should create and maintain a centralized catalogue for data sharing. The catalogue should include data appendices to facilitate searches, be linked to the published literature from NIH-funded research, and include the associated minimal metadata as defined in the metadata framework to be established (described above).

> The NIH should also incentivize data sharing by making available the number of accesses or downloads of datasets shared through the centralized resource to be established (described above).

From the RFI summary appended to the report (p55; this is a **public respondent's comment, not a DIWG recommendation**):

> the federal funding data deposition policy, although requiring data deposition as part of publication, does not yet have a method to track the use of the dataset, nor a dedicated resource for sustaining access to the dataset after deposition. A system for dataset tracking and acknowledgement along with inclusion of metadata and provenance is needed.

**Answer:** D2 (catalog of CF datasets with accessions) linked to D3 (the literature that uses them) is the dataset↔literature link DIWG asked for a decade ago. D8 supplies access counts for CF portals.

## 14. Common Fund evaluation practice (OSC)

- **Evaluation report library:** https://commonfund.nih.gov/assessment/reports, local `cf_assessment.html` (page last reviewed Aug 13, 2024)
- **Evaluation presentations:** https://commonfund.nih.gov/evaluation/presentations, local `cf_eval_presentations.html`
- **Closeout guide handout (AEA 2017):** https://commonfund.nih.gov/sites/default/files/AEA_11-11-2017_Early%20Program%20Outcomes-CF%20Closeout%20Report_handout_508.pdf, local `cf_closeout_guide_2017.pdf`
- **Bibliometrics poster (AEA 2016):** https://commonfund.nih.gov/sites/default/files/Bibliometrics%20Poster%20Final_508.pdf, local `cf_bibliometrics_poster_2016.pdf`
- **CFDE program publications page:** https://commonfund.nih.gov/dataecosystem/publications, local `cfde_publications.html`
- **Local text:** `cf_assessment.txt`, `cf_closeout_guide_2017.txt`, `cfde_publications.txt`

Evaluation philosophy (assessment page):

> Data sources include input from science experts, NIH leadership and staff, tool and resource users, publication analysis, portfolio review, landscape analysis, site visits, program documents, and others.

Closeout guide (p6):

> The Program Closeout Report can help NIH plan for future tracking of the program’s success (e.g., use of program‐generated resources or data, expansion of science area) after the program has ended.

Common Fund program publication pages (CFDE page shown):

> The search results on this publication page are automated on a monthly schedule based on acknowledgement of NIH Common Fund award numbers and intramural awards. Therefore, this list is not an exhaustive or error-free account of the program’s publications.

**Findings:**

- The public evaluation library lists program evaluations (High-Risk High-Reward, Nanomedicine, PROMIS, Molecular Libraries, etc.), a 2014 CoC Common Fund process evaluation, and a 2017 patent report. It lists **no evaluation of data-resource reuse**.
- The bibliometric KPIs on the poster (citation percentiles, Relative Citation Ratio) measure the influence of *awardee publications*, not reuse of *data*.
- The public publication lists are acknowledgement-based. By construction they miss users of CF data who do not cite a CF award.
- The Eval team's PPST publication search is not publicly documented. I found it only through this repo: D1 reproduces it (`docs/pubsearch/SPEC.md`).

**Answer:** D3–D5 add the missing measurement, papers that reuse CF data without acknowledging a CF award, in a form that slots into the Eval team's existing Awardee / User / Broader Influence tiers (D1).

## Not found or not verified

- **CoC minutes for Sept 2019** (where the CFDE DCC-engagement concept was approved): not linked from the agenda page. The approval is taken from the CFDE WG page.
- **Science of Science WG vote (Sept 2026):** minutes not yet posted. Treat Rec 12 as a WG recommendation presented to Council, not as Council-accepted.
- **PPST documentation:** no public description found. Its shape is known only from the Eval team's template, handled in D1.
- **Not reviewed:** the NIH Public Access Policy (2024), NLM strategic plan, the ACD AI WG, and IC-level (e.g., NHGRI) data-resource evaluations. These might add more hooks but are outside the CF/CoC chain.
- **CFDE ICC evaluation-core metrics:** this work is done by the ICC evaluation team itself (section 5), so it extends the team's existing metrics rather than proposing an outside measure. The team's current metric set isn't summarized here.

---

## Crosswalk

| # | Recommendation / charge (short) | Source | What we deliver | Status |
|---|---|---|---|---|
| 1 | Chief metric = discovery: in 5 years many investigators using CF data for new purposes | CFDE CoC WG 2022 exec. summary; May 2022 minutes; Phase 2 concept (Sept 2022) | Distinct external papers/investigators reusing each program's data, by year (D3 + D5) | D3 in progress; D5 planned |
| 2 | Encourage and train users to cite CFDE data and tools (Rec 1.2) | CFDE CoC WG 2022 | How CF data are actually cited: accession vs DOI vs portal name vs paper (D2 + D3) | in progress |
| 3 | Track and highlight publications from CFDE data users (Rec 1.3) | CFDE CoC WG 2022 | Awardee/User/Broader tiers (D1); non-acknowledging data users (D3 + D5); highlight sentences (D9) | D1 built; D3 in progress; D5 planned |
| 4 | Show usefulness through powerful use cases (Rec 2.5) | CFDE CoC WG 2022 | Secondary-analysis and methods-use papers with evidence sentences (D4 + D9) | in progress |
| 5 | Assess the user base (Rec 4.4) | CFDE CoC WG 2022 | Reusers' grants, ICs and institutions (D1 citing grants, D5); portal geography/traffic (D8) | D1, D8 built; D5 planned |
| 6 | Uniform usage metrics across data sets (Rec 5.1) | CFDE CoC WG 2022 | Same pipeline for every program yields comparable per-dataset reuse counts (D2–D4) | in progress |
| 7 | NCBI-style metrics; publication tracking for data akin to RePORTER; dataset DOIs (Rec 7.1) | CFDE CoC WG 2022 | Accession-keyed publication tracking for CF datasets (D3); DOI uptake measured (D2) | in progress |
| 8 | Use NCBI/NIH repositories for long-term storage (Rec 7.2) | CFDE CoC WG 2022 | Inventory of CF datasets already in GEO/SRA/BioProject/dbGaP (D2) | in progress |
| 9 | Phase 2 success metric: growth in number of investigators using CF data; reuse across multiple CF programs | CFDE Phase 2 concept, Sept 2022 | Time series of reusers (D3 + D5); cross-program co-use (D6) | D3, D6 in progress; D5 planned |
| 10 | Assess the utility of each data set; reuse after a program ends | CFDE concept clearance, Sept 2019 | Per-dataset reuse counts, including ended programs (GTEx, HMP, LINCS, KOMP2) (D2–D4) | in progress |
| 11 | Assess by number of users and publications that cite the data resources | "Awards that Encourage Use of CF Data" concept, May 2019 | Acknowledging pubs (D1) + data-citing pubs (D3) | D1 built; D3 in progress |
| 12 | Automated collection of metrics for an annual evaluation | RFA-RM-23-002 (ICC Evaluation Core) | Re-runnable flow scripts + SQL views per program; output to the ICC | D1 built; reuse flows in progress |
| 13 | Metrics for frequency and impact of reuse; tie to user stories; prioritize NIH-funded researchers; mechanism for dataset citation | GREI CoC WG 2025 (Recs 1.1, 3, 3.1) | Frequency (D3), reuse type (D4), user stories (D9), NIH-funded reusers via citing grants (D1/D5), citation-form finding (D2) | mixed: D1 built; D3/D4 in progress; D5 planned |
| 14 | LLM-mined data usage statistics: which data are used most, by whom | CoC Science of Science WG 2026, Rec 12 (vote not verified) | Publication mining (D3) + LLM use-type classification (D4) + who (D5) | D3 in progress; D4 classifier and D5 planned |
| 15 | Data-resource use metrics for individual datasets; datasets deposited and linked to PMC publications | NIH SPDS 2018, Obj 2-1 and Goal 2 evaluation | Deposits (D2) joined to PMC full-text mentions (D3) | in progress |
| 16 | Metrics to measure data sharing, reuse and impact; citations of deposited datasets; cross-ecosystem use measured by publications | NIH SPDS 2025–2030, Obj 1-1, 1-3, Goal 1 and 4 measures | Per-dataset reuse KPIs (D3); co-use with other NIH datasets (D6); open tables | in progress |
| 17 | PIDs (DOI *or accession*) for research assessment; ability to measure attribution, citation, reuse | NOT-OD-21-016 (DMS Policy supplement) | Accession-based reuse measurement (D3) | in progress |
| 18 | Resources must demonstrate usage, utility and impact through citations and share metrics openly | ODSS DRKB concept clearance, Sept 2025 | Per-resource evidence package for post-CF transition (D1–D3) | D1 built; D2/D3 in progress |
| 19 | Publication-based contribution metrics are inconsistent and lack tools | NIH MetRe WG report, 2021 | One shared publication-based reuse tool for all CF resources (D1 + D3) | D1 built; D3 in progress |
| 20 | Data catalogue linked to the literature; make access counts available | ACD DIWG 2012, Recs 1b/1c | Dataset catalog (D2) ↔ literature (D3); portal access counts (D8) | D8 built; D2/D3 in progress |
| 21 | Plan for tracking use of program-generated data after a program ends | Common Fund closeout guide (OSC, 2017) | Reuse tracking continues after closeout, keyed on accessions (D3) | in progress |
| 22 | Acknowledgement-only publication lists miss data users (gap, not a recommendation) | Common Fund program publication pages | Adds non-acknowledging reusers (D3 + D5); controlled-access users via dbGaP approved-user pubs (D7) | D3 in progress; D5, D7 planned |
