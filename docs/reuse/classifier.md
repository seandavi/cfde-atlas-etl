# Reuse classifier (#136)

Turns a paper's mentions of a CFDE dataset or program into a defensible reuse label, using a
System One decision model with typed questions and probabilities. Outputs are graph edges
(`mentions` and `mentions_resource`, `primary_knowledge_source = cfde-atlas:reuse_classifier`,
`knowledge_level = prediction`, `agent_type = computational_model`, `method = clef-flash-v1`).
The heuristic rows (`heuristic-v1`) and the text-mining rows (`regex-v1`) stay, so the routes
can be compared.

## What it classifies

Every (paper, dataset) and (paper, program) pair with mention text in the latest graph build:

| pairs | source of the text |
|---|---|
| 9,316 paper → dataset | the #86 heuristic sentence and context (`raw.dataset_mentions`), and the #135 PMC full-text anchors (up to 10 per pair) joined back to the staged sentences |
| 53,962 paper → program | the #135 full-text program-name anchors the stage kept (`unambiguous`, `context`, `full_name_in_paper`) |

Europe PMC annotations and Data Citation Corpus links have no sentence, so they are not
classified. The model sees internal text whatever the article license; the staged predictions
and graph rows carry no text (#106), only the model's labels, probabilities and `input_sha`
(the anchors stay on the sibling `regex-v1` rows).

## Model and questions

- **Model**: Cloudflare Clef Flash (`@cf/cloudflare/clef-flash`) on the Workers AI run endpoint
  through AI Gateway `default` (`cf-aig-gateway-id: default`; the gateway's compat endpoint
  drops Clef answers). Token: GCP Secret Manager `cdsci-cloudflare-workers-ai-token`
  (project cdsci-infra), from `CF_WORKERS_AI_TOKEN` or gcloud. Clef Flash was good enough on the
  sample (below), so the larger Clef was not tried.
- **Seam**: `flows/reuse_classifier.py:classify(client, request) -> labels + probabilities`.
  Swapping the model means changing that function and `MODEL` / `METHOD`.
- **State** (per pair): the paper title; the target (`dataset <id> (<title>), program <name>`
  or `the NIH Common Fund program <name> (<full name>)`); up to 6 distinct mentions as
  `[<section>] <sentence>`, each cut to a 400-character window around the match; the
  heuristic's context paragraph when there is one.
- **Questions**:
  - `use_type` (choice), the rubric of prior-art.md §5:

    | choice | criterion given to the model |
    |---|---|
    | deposit | The paper generated the data and shared or deposited it (data availability statement, "deposited under", "data generated in this study"), or the paper is the program's own data-generation or consortium paper. |
    | reuse_analysis | The paper obtained the data (downloaded, accessed, reprocessed, requested) and analyzed it as an object of its study. |
    | reuse_methods | The data was used to build, train, test or benchmark a method, tool, model, database or resource. |
    | reuse_background | The data was consulted for comparison, validation, lookup or support, not the main object. |
    | mention_only | Named or cited (introduction, discussion, related work, funding, consortium membership, references) with no sign this paper used its data. |
    | unclear | The text is too fragmentary (a table cell, a bare identifier list) to tell. |

  - `attribution` (yes/no, `noul`), only for datasets linked to their program through a
    repository route (`attributed_to` method `r2_link`, `r3_grant`, `r4_dbgap_name`): is this
    the program's own data (its consortium, centers or data release), rather than an
    independent study by a lab the program funded, or a parent cohort? Datasets the program
    hosts (`hosted_by`) or names in C2M2 (`r1_c2m2`) are the program's by assertion and are
    not asked.

## Thresholds

- **relation** (the coarse class): deposit; reuse = `reuse_analysis + reuse_methods +
  reuse_background`; reference = `mention_only + unclear`. The class with the largest summed
  probability becomes `relation` when that sum (`relation_probability`) is **>= 0.6**;
  otherwise `relation = unclear`. Chosen from the calibration table: below 0.6 the coarse
  class is right about 60% of the time, at or above it 98%. About 22% of the sample abstains.
- **attribution**: `attribution_probability >= 0.5` reads as the program's data. On the
  hand labels this separates yes from no at precision 0.92 and recall 0.92; every pair labeled
  "unsure" scored below 0.5.
- Both thresholds live in `sql/graph_build/shared/55_reuse_classifier.sql` (relation) and in
  the reading of `attribution_probability` (no column is derived from it), so they can change
  without re-running the model.

## Ground truth

- **Hand-labeled sample**: `experiments/reuse/classifier_sample_labels.tsv`, 217 pairs, 5
  random pairs per stratum (kind × program × attribution route: dataset pairs split into
  asserted and repository-route programs; program pairs per program), seed 136. Labeled from
  the same text the model sees (`state`), with a reason per row. **The labeler was an AI
  agent (Claude Opus 5.5, the implementer of #136), not a person**, and labeled before
  seeing any model output. A second AI labeler checked it in #144 (see "gold-v1").
  Attribution labels are yes / no / unsure; "unsure" is a program-funded consortium
  lab's on-topic study deposited only in GEO (4DN, SCGE, SPARC), where "program data" is a
  policy question.
- **The 45-sample** of cfde-dataset-inventory.md (`mention_sample_labels.tsv`).
- **Deposit records**: Metabolomics Workbench mwTab, SPARC IsDescribedBy, 4DN
  `produced_in_pub`, exRNA references, NCBI repository paper links; **reuse links**: 4DN
  `publications_of_set`; **curated lists** (`uses`): IMPC reviewed, LINCS, Kids First, CFDE
  Workbench, HuBMAP. Only pairs that also have mention text can be scored, so these cover a
  small part of each list. HuBMAP/SenNet records give no paper → dataset deposit links.

No prompt was tuned on the sample: the questions above are the first version, so the sample
is a test set, not a development set.

## gold-v1: program pairs, two blind labelers (#144, 2027-01-01)

`experiments/reuse/gold_v1_labels.tsv`, 220 (paper, program) pairs not in the sample above:

- **random** (80): drawn at random from all program pairs. This is the estimate to quote.
- **general** (100): spread evenly over programs and classifier labels, so rare programs and
  hard cases are over-represented. A stress test.
- **funded** (40): CFDE-funded papers the classifier calls reuse or deposit.

Claude Opus 5.6 and GPT-6.2 Sol each labeled every pair from the classifier's own `state`, blind
to its answers and to each other. Claude settled the 18 coarse disagreements before seeing the
classifier's output for those pairs. The random frame was added after scoring the other two. **No person labeled any of these**, and both labelers saw the same excerpts
as the classifier, so the set measures reading of the excerpts, not of the full paper.

| set | level | n | agreement | kappa |
|---|---|---|---|---|
| gold-v1 | coarse | 220 | 0.92 | 0.87 |
| gold-v1 | six labels | 220 | 0.86 | 0.82 |
| 217-pair sample, second labeler (194 pairs still in the graph) | coarse | 194 | 0.96 | 0.94 |
| 217-pair sample, second labeler | six labels | 194 | 0.82 | 0.77 |
| 217-pair sample, second labeler | attribution (yes/no/unsure) | 61 | 0.89 | 0.78 |

Classifier at the 0.6 threshold, random frame (Wilson 95% intervals):

| class | precision | recall |
|---|---|---|
| reuse | 43/49 = 0.88 (0.76–0.94) | 43/44 = 0.98 (0.88–1.00) |
| deposit | 1/1 | 1/2 |
| not_used | 22/22 = 1.00 (0.85–1.00) | 22/34 = 0.65 (0.48–0.79) |

CFDE-funded papers, precision: R03 reuse 14/14 (0.78–1.00), other awardee reuse 12/14
(0.60–0.96), other awardee deposit 15/15 (0.80–1.00).

- **Reuse counts run about 10% high.** About one in eight program pairs called reuse only
  mentions the program, and few real reuses are missed. The 0.98 below came from a sample with
  81 program pairs above the threshold, 5 per program; quote 0.88 for program-level reuse.
- **Small programs are worse.** In the general frame, which weights programs evenly, reuse is
  right for 27 of 35 and deposit for 19 of 25.
- **The errors** are mentions read as use: programs named in the introduction, software (Azimuth,
  Kids First workflows), generic phrases ("somatic cell genome editing") and bare references.
  Pairs with only reference-list text are 268 of 37,350 reuse labels, so a rule for them alone
  would change little.
- **Deposit is rare** (3% of program pairs), so the random frame says almost nothing about it.

`uv run python experiments/reuse/gold_eval.py` reprints these tables from the latest run;
`gold_sample.py` redraws the sample.

## Evaluation

`GRAPH_OUT_DIR=... uv run python experiments/reuse/classifier_eval.py` (run 2026-12-10):

Run 2026-12-10: 63,278 pairs, 36,197,513 input tokens, $1.3755 at list price; model @cf/cloudflare/clef-flash (clef-flash-v1).

### Predictions

| label | dataset pairs | program pairs |
|---|---|---|
| deposit | 4,312 | 1,622 |
| reuse_analysis | 3,272 | 16,293 |
| reuse_methods | 472 | 1,392 |
| reuse_background | 344 | 15,488 |
| mention_only | 605 | 19,017 |
| unclear | 311 | 150 |

### Hand-labeled sample (n = 217): use type

Exact-label accuracy 0.77.

| label | gold | predicted | precision | recall | F1 |
|---|---|---|---|---|---|
| deposit | 52 | 59 | 0.81 | 0.92 | 0.86 |
| reuse_analysis | 57 | 56 | 0.70 | 0.68 | 0.69 |
| reuse_methods | 24 | 7 | 1.00 | 0.29 | 0.45 |
| reuse_background | 14 | 16 | 0.81 | 0.93 | 0.87 |
| mention_only | 61 | 75 | 0.81 | 1.00 | 0.90 |
| unclear | 9 | 4 | 0.00 | 0.00 | nan |

Confusion (rows gold, columns predicted):

| gold \ predicted | deposit | reuse_analysis | reuse_methods | reuse_background | mention_only | unclear |
|---|---|---|---|---|---|---|
| deposit | 48 | 1 | 0 | 0 | 3 | 0 |
| reuse_analysis | 5 | 39 | 0 | 2 | 8 | 3 |
| reuse_methods | 1 | 13 | 7 | 1 | 1 | 1 |
| reuse_background | 0 | 1 | 0 | 13 | 0 | 0 |
| mention_only | 0 | 0 | 0 | 0 | 61 | 0 |
| unclear | 5 | 2 | 0 | 0 | 2 | 0 |

Coarse classes (deposit / reuse = any reuse_* / not_used = mention_only + unclear), accuracy 0.90:

| class | gold | predicted | precision | recall | F1 |
|---|---|---|---|---|---|
| deposit | 52 | 51 | 0.92 | 0.90 | 0.91 |
| reuse | 95 | 91 | 0.92 | 0.88 | 0.90 |
| not_used | 70 | 75 | 0.85 | 0.91 | 0.88 |

At the threshold (summed probability >= 0.6): 170 of 217 pairs get a relation, accuracy 0.98:

| class | gold | predicted | precision | recall | F1 |
|---|---|---|---|---|---|
| deposit | 48 | 46 | 1.00 | 0.96 | 0.98 |
| reuse | 71 | 73 | 0.97 | 1.00 | 0.99 |
| not_used | 51 | 51 | 0.98 | 0.98 | 0.98 |

Per stratum (coarse-class accuracy; kind/program):

| kind | program | n | correct | accuracy |
|---|---|---|---|---|
| dataset | 4dn | 10 | 7 | 0.70 |
| dataset | b2ai_voice | 1 | 1 | 1.00 |
| dataset | exrna | 10 | 6 | 0.60 |
| dataset | glygen | 1 | 1 | 1.00 |
| dataset | gtex | 5 | 5 | 1.00 |
| dataset | hmp | 10 | 8 | 0.80 |
| dataset | hubmap | 10 | 9 | 0.90 |
| dataset | idg | 5 | 5 | 1.00 |
| dataset | kidsfirst | 5 | 4 | 0.80 |
| dataset | komp2 | 5 | 4 | 0.80 |
| dataset | lincs | 10 | 9 | 0.90 |
| dataset | metabolomics | 10 | 9 | 0.90 |
| dataset | motrpac | 5 | 4 | 0.80 |
| dataset | none | 5 | 3 | 0.60 |
| dataset | scge | 5 | 5 | 1.00 |
| dataset | sennet | 10 | 9 | 0.90 |
| dataset | sparc | 10 | 9 | 0.90 |
| program | 4dn | 5 | 5 | 1.00 |
| program | a2cps | 5 | 4 | 0.80 |
| program | b2ai_voice | 5 | 5 | 1.00 |
| program | bridge2ai | 5 | 5 | 1.00 |
| program | cm4ai | 5 | 5 | 1.00 |
| program | exrna | 5 | 5 | 1.00 |
| program | glygen | 5 | 4 | 0.80 |
| program | gtex | 5 | 5 | 1.00 |
| program | hmp | 5 | 5 | 1.00 |
| program | hubmap | 5 | 5 | 1.00 |
| program | idg | 5 | 5 | 1.00 |
| program | kidsfirst | 5 | 5 | 1.00 |
| program | komp2 | 5 | 5 | 1.00 |
| program | lincs | 5 | 5 | 1.00 |
| program | metabolomics | 5 | 5 | 1.00 |
| program | motrpac | 5 | 5 | 1.00 |
| program | scge | 5 | 4 | 0.80 |
| program | sennet | 5 | 5 | 1.00 |
| program | smaht | 5 | 5 | 1.00 |
| program | sparc | 5 | 5 | 1.00 |

Calibration, exact label (probability of the chosen label):

| probability | n | mean p | accuracy |
|---|---|---|---|
| 0.0–0.5 | 62 | 0.38 | 0.44 |
| 0.5–0.6 | 28 | 0.55 | 0.79 |
| 0.6–0.7 | 33 | 0.65 | 0.88 |
| 0.7–0.8 | 46 | 0.75 | 0.98 |
| 0.8–0.9 | 44 | 0.85 | 0.93 |
| 0.9–1.0 | 4 | 0.91 | 1.00 |

Calibration, coarse class (summed probability):

| probability | n | mean p | accuracy |
|---|---|---|---|
| 0.0–0.5 | 23 | 0.43 | 0.52 |
| 0.5–0.6 | 24 | 0.54 | 0.67 |
| 0.6–0.7 | 26 | 0.65 | 0.96 |
| 0.7–0.8 | 39 | 0.75 | 0.95 |
| 0.8–0.9 | 84 | 0.86 | 1.00 |
| 0.9–1.0 | 21 | 0.92 | 1.00 |

### Attribution (hand-labeled, n = 67 repository-route dataset pairs)

| gold | n | min p | median p | max p | p >= 0.5 |
|---|---|---|---|---|---|
| yes | 12 | 0.37 | 0.83 | 0.93 | 11 |
| unsure | 9 | 0.11 | 0.12 | 0.46 | 0 |
| no | 46 | 0.07 | 0.16 | 0.86 | 1 |

yes vs no at p >= 0.5: precision 0.92, recall 0.92 (unsure excluded).

### The 45-sample

32 of the 32 labeled pairs with text are among the classified pairs; coarse class agrees on 27. Attribution where asked: plausible 0.50, plausible 0.47, plausible 0.29, no 0.11, no 0.21, yes 0.88, yes 0.74, yes 0.87, yes 0.94, plausible 0.16, plausible 0.31, no 0.51, plausible 0.32, plausible 0.35, plausible 0.12, no 0.13, yes 0.76, plausible 0.09, plausible 0.16, plausible 0.14, plausible 0.35, plausible 0.27, plausible 0.10, plausible 0.34, plausible 0.47, no 0.13, no 0.13, plausible 0.08.

### Deposit records and DCC reuse links (pairs that also have mention text)

| source | gold relation | pairs | predicted deposit | predicted reuse | predicted not_used | recall |
|---|---|---|---|---|---|---|
| dcc_api:4dn | deposit | 57 | 57 | 0 | 0 | 1.00 |
| dcc_api:4dn | reuse | 8 | 5 | 1 | 2 | 0.12 |
| dcc_api:exrna | deposit | 3 | 3 | 0 | 0 | 1.00 |
| dcc_api:metabolomics | deposit | 13 | 13 | 0 | 0 | 1.00 |
| dcc_api:sparc | deposit | 15 | 9 | 0 | 6 | 0.60 |
| ncbi:bioproject | deposit | 22 | 22 | 0 | 0 | 1.00 |
| ncbi:geo | deposit | 511 | 457 | 48 | 6 | 0.89 |
| ncbi:sra | deposit | 2 | 2 | 0 | 0 | 1.00 |

### Portal-curated lists (paper → program pairs that also have full-text program names)

| list | consortium | pairs | predicted reuse | predicted deposit | predicted not_used | reuse recall | reuse or deposit |
|---|---|---|---|---|---|---|---|
| dcc_api:cfde_workbench | False | 32 | 15 | 5 | 12 | 0.47 | 0.62 |
| dcc_api:hubmap | False | 11 | 6 | 4 | 1 | 0.55 | 0.91 |
| dcc_api:impc | False | 138 | 59 | 0 | 79 | 0.43 | 0.43 |
| dcc_api:impc | True | 19 | 2 | 5 | 12 | 0.11 | 0.37 |
| dcc_api:kidsfirst | False | 60 | 46 | 3 | 11 | 0.77 | 0.82 |
| dcc_api:lincs | False | 145 | 142 | 0 | 3 | 0.98 | 0.98 |
| dcc_api:lincs | True | 74 | 47 | 11 | 16 | 0.64 | 0.78 |

### Against heuristic-v1

Hand-labeled pairs that also have a heuristic label: 27. Coarse accuracy: heuristic-v1 0.78, clef-flash-v1 0.89.

| class | gold | heuristic predicted | heuristic P | heuristic R | heuristic F1 |
|---|---|---|---|---|---|
| deposit | 16 | 13 | 1.00 | 0.81 | 0.90 |
| reuse | 9 | 6 | 1.00 | 0.67 | 0.80 |
| not_used | 2 | 8 | 0.25 | 1.00 | 0.40 |

| class | gold | classifier predicted | P | R | F1 |
|---|---|---|---|---|---|
| deposit | 16 | 15 | 1.00 | 0.94 | 0.97 |
| reuse | 9 | 9 | 0.89 | 0.89 | 0.89 |
| not_used | 2 | 3 | 0.33 | 0.50 | 0.40 |

Deposit records and DCC links with a heuristic-v1 label too:

| source | gold relation | pairs | heuristic-v1 correct | clef-flash-v1 correct |
|---|---|---|---|---|
| dcc_api:4dn | deposit | 52 | 35 | 52 |
| dcc_api:4dn | reuse | 3 | 0 | 0 |
| dcc_api:exrna | deposit | 3 | 2 | 3 |
| dcc_api:metabolomics | deposit | 10 | 10 | 10 |
| dcc_api:sparc | deposit | 15 | 7 | 9 |

Reading the tables:

- **Coarse classes are reliable; the fine reuse split is not.** Deposit vs reuse vs not-used
  is 0.90 accurate overall and 0.98 above the threshold (dataset pairs 87/89, program pairs
  80/81). Within reuse, `reuse_methods` is mostly called `reuse_analysis` (recall 0.29); use
  the three reuse labels as one class until that improves.
- **Calibration**: the chosen label's probability runs low (0.7–0.8 bin is 98% right), so the
  probabilities are usable as ranks and for a threshold, not as literal frequencies.
- **Against heuristic-v1**, on the 27 hand-labeled pairs both label: coarse accuracy 0.78 vs
  0.89. On DCC deposit records that both label: 4DN deposits 35/52 vs 52/52, SPARC 7/15 vs
  9/15. heuristic-v1 calls 8 of those 27 pairs reference/unclear where 2 are.
- **Curated lists measure the text, not the classifier.** LINCS external papers are 98% reuse.
  IMPC reviewed papers are 43%: the IMPC list counts a paper that used a KOMP allele, while the
  program-name anchors we keep are often the introduction or the reference to "The knockout
  mouse project", which the classifier correctly calls mention-only. Recall against a list is
  bounded by which sentences the full-text stage kept (the first 10 anchors per pair).

## Graph rows (development build 2026-12-10, private GRAPH_OUT_DIR)

| kind | rows | relation |
|---|---|---|
| mentions (`cfde-atlas:reuse_classifier`) | 9,316 | reuse 3,805 · deposit 3,741 · unclear 1,471 · reference 299 |
| mentions_resource (`cfde-atlas:reuse_classifier`) | 53,962 | reuse 32,382 · reference 12,264 · unclear 7,950 · deposit 1,366 |

Attribution was asked for 4,245 dataset pairs; 1,563 scored >= 0.5.

### One label method

Heuristic and classifier rows sit side by side in `mentions`, so anything that counts relations
picks ONE label method: the classifier (`clef-flash-v1`) where it has a row for the pair,
`heuristic-v1` only where it has none, plus the asserted links (repository paper links, DCC
records, 4DN). Unlabeled routes (regex-v1, Europe PMC, Data Citation Corpus) only say a pair
exists. The rule lives in two places that a test keeps in step:

- the build's `labeled_mentions()` (`shared/55_reuse_classifier.sql`, `label_method()`), which
  `dataset_funded_by` (`deposit_paper-v1`) derives from;
- `scripts/graph_pgq.py`'s `mentions` / `mention_label` tables (`--label-method`, default
  `clef-flash-v1`), which every `sql/graph/*.sql` query reads (02, 03, 05, 08 count relations).

Inferred dataset → grant rows (`cfde-atlas:inferred`): 14,421 with heuristic-v1 alone (main
before #136), 15,894 when both methods fed the derivation, **15,521** with one method (+1,100
over main). Query 02 (outside reuse), reuse papers per resource: metabolomics 253 → 178 and
4DN 205 → 197 once heuristic rows no longer add to classifier rows; `--label-method
heuristic-v1` gives 179 and 100.

## Cost

One full run: 63,278 requests, 36.2M input tokens, **$1.38** at Clef Flash's list price
($0.038 per million input tokens; no output tokens are billed), 31 minutes at 8 concurrent
requests, 0 errors. Re-runs reuse a pair's answer while its request (`input_sha`) is
unchanged, so a weekly run only pays for new pairs.

## Known failure modes

- **Reference-list data citations** (`[REF] Dataset 4DNES…`, SPARC "Version 1 (SPARC Data &
  Resource Center) 10.26275/…"): the model calls them mention-only, but for SPARC they are
  usually the paper's own data (6 of the 15 SPARC deposit records with text). The prompt has no
  signal for "the cited dataset's title matches the paper".
- **reuse_methods vs reuse_analysis** (above).
- **Fragments**: table cells and bare accessions (`GEO: GSE101748`) get a confident label
  where a person says unclear; the model chose `unclear` for none of the 9 gold-unclear pairs.
- **Program pairs see only the kept anchors**: the full-text stage keeps up to 10 anchors per
  (paper, program), in passage order, so a methods-section use late in the paper can be
  missed when the introduction names the program many times.
- **Other meanings** that slip past the stage's context filter (SMaHT = "Small Amplitude
  Helical Technology") come out as mention-only, which is harmless for reuse counts but still
  a false program mention.
- **Resource use, not data**: KOMP2 mice, alleles and ES cells were labeled reuse_analysis
  by hand; the rubric is about data, so whether material use counts is a program decision.

## Decisions (#144)

1. **Labels are AI-made, by two vendors' models.** Say so wherever these numbers are quoted. A
   person can still label `gold-v1` later; the scripts take the labels as they are.
2. **Consortium-lab GEO deposits are not counted as program data.** These are on-topic studies by
   program-funded consortium labs deposited only in GEO (4DN, SCGE, SPARC). The second labeler
   also called all 9 such pairs in the 217-pair sample "unsure", so the text doesn't settle it.
   This keeps current behavior (the classifier scores them below 0.5). It's a default, not a
   program-office ruling: to count them, change how `attribution_probability` is read.

## Running it

```bash
set -a; . .env; set +a
uv run python -m cfde_atlas_etl.graph_build build          # the pairs come from the latest build
uv run python -m cfde_atlas_etl.flows.reuse_classifier     # stages reuse_classifier
uv run python -m cfde_atlas_etl.graph_build build          # picks the predictions up
uv run python experiments/reuse/classifier_eval.py         # the tables above
```

Weekly, `flows.load_all` does the same: `graph_files(load=False)` → `reuse_classifier` →
`graph_files`, so new pairs get labels the same week. Only pairs whose request changed are
sent (a typical week costs cents). A classifier failure (or more than 5% failed pairs) stages
nothing and does not fail `load_all`; the final build uses the last staged run. Credentials:
`CF_WORKERS_AI_TOKEN`, else `gcloud secrets ... cdsci-cloudflare-workers-ai-token`; the
account is `CLOUDFLARE_ACCOUNT_ID` or the token's own. Bump `METHOD` (and `label_method()`,
`graph_pgq.LABEL_METHOD`) whenever the questions, the state or the model change.
