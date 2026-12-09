# Users and depositors of Common Fund data, by funding institute (#95)

`flows.program_users` reproduces the benchmark **"Who Uses Common Fund Data? Users by
Funding Institute and Grant Dollars, by Program"** (`CF_users_by_IC_report.pdf`, Casey
Greene's report for the Council of Councils CFDE working group, 3 December 2026): for 17
Common Fund programs, the NIH-funded papers of 2023-2026 that *use* the program's data,
tools or materials, the institutes whose grants support them, and those grants' FY2023-2026
dollars. It also reports the papers that *deposit* data into the programs' repositories.

This is milestone 1: a transparent heuristic labeler (`heuristic-v1`). Milestone 2 replaces
the labels with a classifier and measures agreement on a hand-labeled sample (see the end).

## Method

1. **Papers.** For each program, `program_users/programs.yaml` holds Europe PMC queries over
   the Methods section (`METHODS:(...)`), publication years 2023-2026, preprints excluded
   (`NOT SRC:PPR`). The benchmark's own queries were not published; ours are tuned per
   program against its "Papers 2023-26" column and against other meanings of the names
   (LINCS the GROMACS constraint solver, SPARC the osteonectin gene, SCGE the comet assay,
   GlyGen the C18 tip vendor, bare exRNA the molecule). Every query and its hit count on
   2026-12-09 is commented in the YAML. Records are fetched with `resultType=core` into
   `raw.epmc_papers`; `raw.program_user_hits` records which query found which paper.
2. **NIH funding.** Each Europe PMC `grantsList` entry is parsed by
   `program_users/grants.py`: the core project number (same rule as `graph.core_project()`,
   but a budget-year suffix is dropped first so `R01 HG012345-02` parses), the institute
   from the two-letter IC code (RM -> OD; Z* activity codes -> Intramural), or from the
   agency string ("NCI NIH HHS") when the number does not parse (contracts), and a mechanism
   class: **research** (R01, R21, R35, U01, U19, P01, DP*, R00, ...), **center** (P30, P50,
   U54, U24, U2C, UL1, S10, R24, ...), **training** (T, F, K, R25, D43, ...) and **other**
   (OT2, R13, X01, contracts, intramural). RePORTER publication links (`/publications/search`
   by PMID) are added as a second source (`via = reporter`). A paper with any NIH award is
   NIH-funded. Papers acknowledging a CFDE award (`raw.reporter_projects`) or linked to one
   in RePORTER are excluded from users, as in the benchmark's "CFDE awardee papers excluded".
3. **Program team.** The program's own grants are found in RePORTER by a title (or, for
   consortium programs, abstract) search for the program's names, kept only when OD (the
   Common Fund) funds the record, the title is not a supplement and the grant is not a CFDE
   award; curated core projects can be added (GlyGen's U01 and the NIGMS R24 that took it
   over). They land in `raw.program_team_grants`. A paper acknowledging one is labeled
   `program_team`.
4. **Use label.** Open-access papers with a PMCID get their JATS full text from Europe PMC
   (on-disk cache shared with `flows.dataset_mentions`; Europe PMC does not serve non-OA
   full text), or, with `--passages`, their BioC passages from the PMC open-access corpus
   in cdsci-lake (`lake.pmc.passages`, exported by `scripts/export_pmc_passages.py`; also
   open access only). `raw.program_users.fulltext_source` records which (`epmc` |
   `pmc_lake`). `program_users/label.py` finds every non-reference sentence that names the
   program (case-sensitive for acronyms, with per-program "other meaning" filters) and tags
   it with a cue: use (downloaded, obtained from, queried, "data from the ... portal",
   "we used", ...), deposit (deposited, submitted to, made available at, study ID ...),
   mixed, cite (consistent with, similar to, future work could ...) or none. One label per
   (paper, program), first rule wins:
   `program_team` (acknowledges a program grant) > `unclear` (no full text, or no sentence
   names the program) > `uses` (a use sentence) > `deposit` (a deposit sentence, or
   `raw.dataset_mentions` saw the paper deposit an identifier of the program's repository)
   > `uses` (named with no cue in Methods, Results, data availability, captions)
   > `cites_only`. Each label is stored with its sentence, all naming sentences, cues and
   sections in `raw.program_users`, under `method = 'heuristic-v1'`; a label written by
   another method is never overwritten by a heuristic re-run.
5. **GTEx.** GTEx has ~13,000 papers; as in the benchmark only NIH-funded ones are read
   (`fulltext: nih_funded`). By default the flow reads a fixed pseudo-random 400 of the
   NIH-funded, non-CFDE open-access ones (`fulltext_sample: 400`; order = sha1 of
   `program:paper_id`, so reruns read the same 400) and
   `analytics.program_users_summary.users_est` scales the use rate to the open-access
   pool. The published numbers below come from a full read instead: `--no-sample
   --passages` with the PMC lake export (see "How to run"), so GTEx users are counted, not
   estimated. The 400-paper run (2026-12-09) gave a 96.0% use rate and an estimate of
   1,791 users; the full read found 1,807 (95.7%).
6. **Dollars.** Every core project acknowledged by an NIH-funded paper is looked up in
   RePORTER for fiscal years 2023-2026 (`raw.reporter_grant_fy_projects`: parent records,
   supplements included, subprojects excluded so P01/U54 components are not counted twice).
   `analytics.nih_grant_fy2023_2026` sums `award_amount` per grant. Rollups count each grant
   once per program, and once across programs on the "All programs" row.

## Outputs (migration 0041)

| object | grain | what |
|---|---|---|
| `analytics.program_users` | program x paper | label, sentence, cues, `nih_funded`, `nih_funded_epmc`, `cfde_awardee`, `open_access`, `not_sampled`, `funding_ics`, `is_user` |
| `analytics.program_user_grants` | program x user paper x grant | IC, mechanism class, FY2023-26 award, active flag; `not_sampled` rows are GTEx papers outside the sample (high-end dollars) |
| `analytics.program_users_by_ic` | program x institute | user papers (and scaled estimate), research grants and dollars, all-grant dollars, each grant once |
| `analytics.program_users_summary` | program | the benchmark's Table 1 |
| `analytics.program_deposits` | program x deposit paper | via (text / dataset_mentions), identifiers and C2M2 matches, last author, institution (ROR), country, NIH funding |
| `analytics.program_deposits_rollup` | program x year | deposit papers, depositors, institutions, countries, funding ICs, share without NIH funding, datasets (in C2M2) |

## How to run

```bash
# apply the migration (plain SQL, re-runnable)
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/0041_create_program_users.sql

# all programs; or --program X (repeatable) and --limit N papers per program
export EPMC_FULLTEXT_CACHE=/data/davsean/epmc_fulltext   # on onclappc02
uv run python -m cfde_atlas_etl.flows.program_users --program smaht --program scge
```

Run time (2026-12-09, onclappc02). Europe PMC serves JATS at roughly 0.3-0.5 documents a
second with 10 concurrent requests. The 16 programs other than GTEx took 75 minutes (about
2,300 papers fetched; the dataset-mention programs were already cached); a re-run with a
warm cache takes about 15 minutes, mostly RePORTER. GTEx with the 400-paper sample took
18 minutes (the core search of 12,987 records is 7 of them). Reading all ~1,900
NIH-funded open-access GTEx papers from Europe PMC would take another hour or so; from the
lake it is one full scan of `lake.pmc.passages` (225 GB on R2, 20 minutes for every GTEx
PMCID at once) plus an 11-minute flow run:

```bash
# 1. PMCIDs of every paper the GTEx query finds (any Europe PMC search; lite is fast)
# 2. passages naming GTEx, from the lake (run in the cdsci-lake checkout)
cd ~/Documents/git/cdsci-lake
CU_OPENALEX_LAKE_BACKEND=postgres uv run python \
    ~/Documents/git/cfde-atlas-etl-95/scripts/export_pmc_passages.py \
    /data/davsean/tmp/pu/gtex_pmcids.txt /data/davsean/tmp/pu/gtex_passages.jsonl \
    --like gtex --like genotype-tissue
# 3. label every NIH-funded paper from those passages (Europe PMC for the few not in the lake)
cd ~/Documents/git/cfde-atlas-etl-95
uv run python -m cfde_atlas_etl.flows.program_users --program gtex --no-sample \
    --passages /data/davsean/tmp/pu/gtex_passages.jsonl
```

The lake had 8,854 of the 12,987 GTEx PMCIDs; it holds the open-access subset only, so it
speeds reading up but does not reach the non-OA papers either. One scan with every
program's PMCIDs and names would replace all Europe PMC full-text fetching.

## Results (2026-12-09) vs the benchmark's Table 1

Each cell is ours / benchmark (or "ours vs benchmark"). Users are NIH-funded, non-CFDE
papers labeled `uses`; excluded are NIH-funded, non-CFDE papers labeled `deposit` /
`program_team`. Research grants are distinct research-class grants acknowledged by user
papers ("active" = an award in FY2023-26); dollars are their FY2023-2026 totals, each grant
once. GTEx is fully read (no scaling); the benchmark's GTEx users are scaled from 400 papers
and its GTEx dollars use all 2,436 NIH-funded papers. The "All programs" paper columns are
sums over programs (a paper naming two programs counts twice, as in the benchmark); the
grant columns count each grant once.

| Program | Papers (ours / bench) | NIH-funded | Users | Excluded deposit / team | Research grants (active) | Research grant $ | All grants $ |
|---|---|---|---|---|---|---|---|
| GTEx | 12,987 / 12,978 | 2,490 / 2,436 | 1,807 / ~2,162 | 10 / 11 vs 0 / 0 | 3,948 (2,249) vs 4,678 (2,775) | $6,140M vs $6,942M | $14,588M vs $16,887M |
| Metabolomics Workbench | 429 / 416 | 210 / 188 | 48 / 44 | 71 / 4 vs 106 / 0 | 89 (62) vs 68 (45) | $142M vs $105M | $626M vs $815M |
| LINCS | 596 / 676 | 184 / 179 | 127 / 149 | 0 / 2 vs 0 / 0 | 340 (209) vs 390 (274) | $478M vs $795M | $1,634M vs $2,085M |
| HMP | 522 / 528 | 166 / 170 | 120 / 93 | 0 / 0 vs 0 / 0 | 185 (119) vs 152 (112) | $292M vs $280M | $1,297M vs $1,191M |
| KOMP2 | 248 / 211 | 151 / 135 | 91 / 121 | 1 / 9 vs 0 / 0 | 187 (130) vs 277 (194) | $221M vs $372M | $994M vs $1,299M |
| 4DN | 277 / 185 | 141 / 96 | 82 / 71 | 0 / 17 vs 3 / 7 | 145 (111) vs 129 (105) | $219M vs $186M | $666M vs $573M |
| HuBMAP | 133 / 130 | 94 / 89 | 27 / 43 | 0 / 47 vs 0 / 25 | 57 (44) vs 83 (66) | $130M vs $174M | $440M vs $650M |
| Kids First | 98 / 86 | 79 / 70 | 51 / 36 | 1 / 6 vs 0 / 25 | 115 (62) vs 82 (46) | $139M vs $111M | $826M vs $712M |
| IDG | 110 / 107 | 46 / 43 | 30 / 32 | 0 / 3 vs 0 / 0 | 97 (66) vs 107 (78) | $157M vs $173M | $547M vs $788M |
| MoTrPAC | 41 / 35 | 32 / 25 | 4 / 8 | 1 / 14 vs 1 / 5 | 5 (3) vs 17 (12) | $6.1M vs $26M | $45M vs $103M |
| SPARC | 23 / 26 | 21 / 24 | 5 / 1 | 5 / 7 vs 7 / 1 | 2 (0) vs 0 (0) | — vs — | $27M vs — |
| Bridge2AI | 26 / 25 | 21 / 20 | 3 / 7 | 0 / 15 vs 0 / 3 | 5 (5) vs 6 (6) | $9.4M vs $13M | $17M vs $60M |
| SenNet | 18 / 11 | 15 / 10 | 3 / 5 | 0 / 7 vs 0 / 3 | 6 (5) vs 1 (1) | $8.2M vs $5.4M | $142M vs $102M |
| GlyGen | 23 / 14 | 15 / 3 | 7 / 1 | 0 / 2 vs 0 / 0 | 8 (3) vs 0 (0) | $6.1M vs — | $15M vs $0.5M |
| exRNA | 22 / 22 | 13 / 11 | 8 / 4 | 1 / 3 vs 0 / 0 | 18 (17) vs 10 (10) | $35M vs $25M | $60M vs $28M |
| SMaHT | 12 / 7 | 9 / 6 | 1 / 0 | 0 / 6 vs 0 / 4 | 0 (0) vs 0 (0) | — vs — | $134M vs — |
| SCGE | 2 / 3 | 2 / 3 | 0 / 0 | 0 / 2 vs 0 / 1 | 0 (0) vs 0 (0) | — vs — | — vs — |
| All programs | 15,567 / 15,460 | 3,689 / 3,508 | 2,414 / ~2,777 | 90 / 155 vs 117 / 74 | 4,756 (2,800) vs 2,235–5,466 (—) | $7,218M vs 4.0–8.1B | $17,518M vs 10.3–18.9B |
Source: `analytics.program_users_summary`. The benchmark's totals are ranges (low end = the
checked GTEx sample only, high end = every NIH-funded GTEx paper); ours is a single figure
because every NIH-funded open-access GTEx paper was read.

**By institute, GTEx** (user papers / research grants / research $, FY2023-26): NCI
580 / 756 / $933M (benchmark ~730 / 985 / $1,240M), NIGMS 492 / 327 / $331M (~588 / 373 /
$410M), NHGRI 370 / 266 / $414M (~460 / 276 / $352M), NHLBI 366 / 531 / $622M (~467 / 697 /
$809M), NIA 361 / 648 / $1,830M (~438 / 627 / $2,006M), NIDDK 274 / 303 / $426M (~344 / 340
/ $441M), NCATS 175 / 7 / $4M (~225 / 9 / $3.6M). The ranking matches; our paper counts are
read, the benchmark's scaled to all NIH-funded papers. 383 GTEx user papers acknowledge only
"NIH (unspecified)" awards (agency string without an institute), which neither report
charts. **All programs**, by research dollars: NIA $1,946M, NCI $1,157M, NHLBI $699M
(benchmark high end: NIA $2.1B, NCI $1.4B, NHLBI $0.9B).

### Why the numbers differ

- **Coverage of full text (users lower for KOMP2, LINCS, HuBMAP, IDG).** Only open-access
  full text can be read, from Europe PMC or the lake. NIH-funded, non-CFDE papers without
  it stay `unclear`: KOMP2 45, LINCS 31, Metabolomics 42, HMP 42, 4DN 19, Kids First 15,
  HuBMAP 10, GTEx 568. The benchmark also says "only open-access full text", but its
  KOMP2 (121 of 135) and LINCS (149 of 179) use rates are higher than ours can be with ~30%
  of NIH-funded papers unread; it probably read PMC author manuscripts (PMC's own BioC API
  serves them) that Europe PMC and the lake do not. Hypothesis, not checked.
- **GTEx users (1,807 vs ~2,162).** The benchmark scaled its 88.8% use rate to all 2,436
  NIH-funded papers; we count the 1,888 NIH-funded, non-CFDE papers we could read (95.7%
  use). Scaling ours the same way gives 0.957 x 2,460 = ~2,354. Our use rate is higher
  because heuristic-v1 counts a plain Methods mention as use (the benchmark's model
  separated "mention only").
- **Program-team exclusions.** Ours: the paper acknowledges a grant the program funds (OD
  money, RePORTER title/abstract search). That is stricter than the benchmark for
  consortium programs whose members publish with the data (HuBMAP 47 vs 25, MoTrPAC 14 vs
  5, Bridge2AI 15 vs 3, SenNet 7 vs 3, 4DN 17 vs 7), which is most of our lower user counts
  there. It is weaker for Kids First (6 vs 25): the X01 sequencing awards of Kids First
  cohorts are not in RePORTER, so papers by cohort teams ("sequenced as part of the
  Gabriella Miller Kids First Pediatric Research Program") count as users; the benchmark
  judged team membership from the text. GTEx, LINCS, KOMP2 and IDG have few current OD
  awards, so original-consortium papers mostly remain among users in both analyses.
- **Deposit exclusions (Metabolomics 71 vs 106).** heuristic-v1 lets any use sentence win
  over a deposit sentence, so papers that deposit and also say "data were obtained" become
  users. Metabolomics users still land close (48 vs 44); SPARC goes the other way (5
  users vs 1).
- **Queries.** The benchmark's queries were not published. Ours add names the benchmark's
  evidently did not: "4D Nucleome" (277 vs 185 papers; "4DN" alone gives 190), KOMP
  Repository and mousephenotype.org (248 vs 211). LINCS drops papers whose Methods mention
  GROMACS or molecular dynamics (the LINCS constraint solver; 596 vs 676). GlyGen's
  bare name mostly means a C18 tip vendor; with that removed we find 23 papers (15
  NIH-funded) where the benchmark found 14 (3). New 2026 papers also add a few hits a week
  later (SenNet 18 vs 11, SMaHT 12 vs 7).
- **NIH funding.** Europe PMC grant lists alone give 3,652 NIH-funded paper-program pairs;
  RePORTER publication links add 37 (3,689; benchmark 3,508 from grant lists only).
- **Dollars.** Totals are within 10-15% for GTEx and the all-program research figure
  ($7.2B vs the benchmark's $8.1B high end). Program by program they follow the user counts:
  LINCS ($478M vs $795M) and KOMP2 ($221M vs $372M) lose dollars with their unread papers;
  HMP and Kids First gain with their extra users. Mechanism classes follow the benchmark;
  NCATS UM1 awards are classed as centers (they are CTSA hubs, UL1 until 2023), which
  brings NCATS research dollars in line with the benchmark.

## Deposits (2026-12-09)

`analytics.program_deposits_rollup` (`all_years` rows). Deposits come from the full-text
labels (2023-2026) and from `raw.dataset_mentions` identifier deposits (any year). The share
without NIH funding is papers acknowledging no NIH award (Europe PMC grant list or
RePORTER link).

| Program | Deposit papers | Program team | Last authors | Institutions | Countries | Funding ICs | No NIH funding | Datasets (in C2M2) |
|---|---|---|---|---|---|---|---|---|
| Metabolomics Workbench | 1,196 | 24 | 907 | 587 | 66 | 28 | 582 (48.7%) | 1,953 (846) |
| SPARC | 45 | 2 | 35 | 29 | 6 | 16 | 2 (4.4%) | 49 (18) |
| 4DN | 24 | 4 | 22 | 20 | 5 | 14 | 3 (12.5%) | 111 (8) |
| HuBMAP | 16 | 11 | 14 | 12 | 1 | 20 | 0 | 25 (19) |
| LINCS | 10 | 2 | 10 | 9 | 4 | 13 | 5 (50%) | 5 (4) |
| GTEx | 10 | 0 | 10 | 9 | 3 | 14 | 0 | — |
| exRNA | 9 | 2 | 7 | 7 | 2 | 13 | 0 | 9 (6) |
| SenNet | 9 | 4 | 9 | 9 | 1 | 9 | 0 | 11 (6) |
| MoTrPAC | 6 | 5 | 3 | 2 | 2 | 12 | 0 | — |

Metabolomics Workbench deposits grew every year (141 papers in 2023, 310 so far in 2026),
and half come from groups with no NIH funding. The handful of "deposit" labels for GTEx,
KOMP2, IDG, HMP and GlyGen, programs that papers do not deposit into, are sentences about
where a paper's own data went that happen to name the program: heuristic noise.

## Limits

- Labels are heuristic-v1: transparent cue words, not a reading of the paper. A plain
  mention in Methods counts as use; a use cue beats a deposit cue. Treat per-program counts
  as within roughly 10-20% until milestone 2 measures agreement.
- Only open-access full text is read (see above); counts are lower bounds on users.
- Program-team detection depends on RePORTER: programs whose resources moved off Common
  Fund money (GlyGen, GTEx, HMP) or whose member awards are not in RePORTER (Kids First
  X01s) are under-detected.
- Acknowledged grants are not money spent on Common Fund data; centers are widely
  acknowledged, so the research-grant column is the meaningful one. FY2026 is incomplete.
- A paper with grants from several institutes counts under each institute.
- The `uses` edge in `graph.edges` is not built yet.

## Milestone 2

1. Replace heuristic-v1 with a classifier over the stored sentences (`context`): one
   decision per (paper, program) in `uses | cites_only | deposit | program_team | unclear`
   with a confidence, written to `raw.program_users` under its own `method` (the heuristic
   never overwrites it). A System One decision model (Cloudflare Clef) is the first
   candidate; every paper, GTEx included.
2. Hand-label a validation sample of about 100 (paper, program) pairs, stratified by
   program and heuristic label, and report agreement (and per-label precision) for both the
   heuristic and the classifier here.
3. Read every program from the PMC lake in one scan, and try PMC author manuscripts for the
   non-OA NIH-funded papers (the main source of the KOMP2 / LINCS gap).
4. Program team from shared authors with program grants (`graph.*`), not only acknowledged
   grants; add the `uses` edge to `graph.edges`.
