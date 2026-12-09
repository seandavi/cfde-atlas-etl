# Graph model (`graph` schema)

One property graph over everything the ETL knows about CFDE's research impact:
awardee papers, the papers that cite them, the grants behind both, the datasets
papers mention (deposit or reuse), and the people and organizations involved.
Issue #87; dataset mentions come from #86.

Two materialized views:

- `graph.nodes(node_id, kind, label, props jsonb)`
- `graph.edges(src, dst, kind, props jsonb)`

Rebuild with `SELECT graph.refresh()` (about 40 s). `flows.refresh_graph` runs it
near the end of `flows.load_all`. `graph.dangling_edges` lists edges whose
endpoints are missing from `graph.nodes` and should always be empty.

## Nodes

| kind | node_id | from | props |
|---|---|---|---|
| paper | `pmid:<pmid>` (else `epmc:<source>:<id>`) | `analytics.publications`, `raw.icite_citing_pubs`, `raw.epmc_papers`, `analytics.pubsearch_current` | `pub_year`, `cfde_awardee`, `sources` |
| grant | `grant:<core project number>` | `raw.reporter_projects` (CFDE), `raw.reporter_citing_projects`, grant ids on Europe PMC records | `cfde`, `activity_code`, `agency_code`, `organization`, `org_country`, `fiscal_year` |
| dataset | `dataset:<identifier>` (`doi:…`, `mw:ST…`, `lincs:LDG-…`, `exrna:…`, `4dn:…`) | `raw.dataset_mentions` | `identifier`, `resource`, `in_c2m2`, `c2m2_dcc_id` |
| resource | `resource:<slug>` | `raw.dataset_mentions` | — |
| person | `person:<last name> <first initial>` | authors (iCite, Europe PMC), RePORTER PIs | `orcids` |
| org | `org:<lower-cased name>` | author affiliations, RePORTER organizations | — |

## Edges

| kind | src → dst | props |
|---|---|---|
| cites | citing paper → CFDE awardee paper | — |
| funded_by | paper → grant | `via` (reporter \| epmc) |
| authored | person → paper | `position`, `n_authors`, `last` |
| affiliated | person → org | `paper`, `country` (one edge per paper) |
| pi_of | person → grant | `nih_profile_id` |
| held_by | grant → org | `country` |
| mentions | paper → dataset | `relation` (deposit \| reuse \| mixed \| reference \| unclear), `method`, `sections` |
| hosted_by | dataset → resource | — |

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

- **People** are keyed by last name and first initial, so common names collide
  (`person:wang y`) and one person with name variants splits. ORCIDs from Europe PMC are
  kept in `props.orcids` but are not the key, because iCite authors have no ORCIDs.
  Fine for "does the reuse paper share an author with the deposit paper", rough for
  counting people.
- **Organizations** come from `graph.org_name()`, a heuristic that picks the most
  institution-like comma segment of an affiliation. University of California campuses
  collapse into one org, and RePORTER's upper-case names (`UNIVERSITY OF CALIFORNIA, SAN
  DIEGO`) don't always match paper affiliations. ROR matching is #89.
- **Countries** (`graph.org_country()`) come from the last affiliation segment, with
  United States detected by name or state + ZIP and a few spellings folded.
- **Grant ids** on Europe PMC records are parsed into NIH core project numbers by
  `graph.core_project()`. Non-NIH awards are dropped.
- **Dataset relations** are the `heuristic-v1` keyword labels from #86: a triage
  signal, not a verdict.
