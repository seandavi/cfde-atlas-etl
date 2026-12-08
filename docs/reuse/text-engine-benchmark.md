# Text engine benchmark over `lake.pmc.passages`

**Question.** What should we build for repeated corpus-wide mining of PMC passages
(accession regexes, resource-name dictionaries, ad hoc phrase lookups, with section context)?
Today's baseline is DuckDB `regexp_matches` over the R2 parquet
(`bioc-intelligence/src/biocintel/pipeline/mine_mentions.py`).

**Answer.** Keep DuckDB. The two things that matter:

1. **Where the bytes are.** Over R2, every scan is network-bound at roughly 200 MB/s of text,
   about 25 min for the full corpus. A local mirror of four columns
   (`pmcid, passage_index, section_type, text`, zstd parquet, about 95 GB) puts DuckDB at about 3.5 GB/s
   when the files are in the page cache, the same speed as ripgrep and a custom Rust scanner.
2. **How the dictionary query is written.** The `mine_mentions` shape (join every name's regex
   to every passage) runs at about 3 MB/s, roughly 28 h for the full corpus. With one alternation-regex
   prefilter, then `contains(lower(text), name)` and only then the per-name regex, the same query
   takes about 5 s on the sample and returns identical counts. That is about 50× faster than the naive prefilter version
   and about 2× slower than Rust Aho-Corasick.

A Rust engine, tantivy, or DuckDB FTS is not needed for batch mining. Tantivy is the only option
that changes interactive latency (milliseconds instead of seconds), and the need for that is not established.

**With lead decision 4** (mining tables live in cdsci-lake as general corpus-wide tables built by its plain-SQL
transform runner), the batch side is two `kind FULL` SQL models, drafted and tested in
`experiments/pmc_text/models/pmc/` (see [Lake transform models](#lake-transform-models)). A third rule matters
there: **every regex must be a string literal.** A pattern taken from a column or subquery is compiled per row,
which made the first drafts 35–150× slower.

## Setup

- Host onclappc02: 64 cores, 502 GB RAM, `/data` on a rotational 14.6 TB volume
  (cold sequential read about 360 MB/s with 10 parallel `dd iflag=direct` streams, about 100 MB/s with one stream).
- DuckDB 1.5.4 (Python), ripgrep 15.2.0, Rust 1.96.1 (`regex` 1.13, `aho-corasick` 1.1, `rayon`, `tantivy` 0.27).
- Every timing is from a second run with the files in the page cache, unless the row says R2. Each is a single run, so expect about ±10%.

### Sample

10 of the 326 data files, evenly spaced by file name (`experiments/pmc_text/materialize.py`; list in
`/data/davsean/tmp/pmcbench/files.txt`).

| | sample | full corpus | ratio |
|---|---:|---:|---:|
| rows (passages) | 30,349,246 | 974,160,430 | 32.1× |
| papers (distinct pmcid) | 276,965 | — | |
| text, uncompressed (parquet metadata) | 9.49 GB | 302.8 GB | **31.9×** (used for all extrapolations) |
| text, `sum(strlen)` | 9.36 GB | ≈ 299 GB (extrap.) | |

The full-corpus sizes come from `parquet_metadata` over all 326 files (`experiments/pmc_text/meta.py`); no full scan was run.
Every "full corpus" figure below is the sample figure × 31.9. **These are extrapolations, not measurements.**

### Formats (sample → full-corpus extrapolation)

| format | sample | full (extrap.) |
|---|---:|---:|
| R2 lake files (all 8 columns, snappy) | ≈5.4 GB | 224.8 GB (measured) |
| local parquet, 4 columns, zstd | 2.98 GB | ≈95 GB |
| TSV text shards (1 passage/line; `\t\n\r` → space) | 10.0 GB | ≈320 GB |
| TSV shards, `zstd -3` | 3.03 GB | ≈97 GB |
| tantivy index (positions, text not stored) | 4.12 GB | ≈131 GB |
| DuckDB FTS (`.duckdb` with text table + index) | 19.9 GB | ≈640 GB (not viable) |

The TSV shards replace tabs, newlines and CRs inside `text` with spaces. Escaping them as `\t` instead would turn `\tGEO` into `tGEO`
and break word boundaries. 510k sample passages contain tabs and 134k contain newlines.

## Correctness (before speed)

**W1 (16 accession regexes)** gives identical per-pattern occurrence and passage counts from every engine: DuckDB on local parquet,
DuckDB over R2 (10 files and a 2-file subset), ripgrep per pattern, and `pmcgrep regex`. Passages with any hit: **24,218**.
Total occurrences: 57,904, which also equals `rg -o` line count.
Patterns use `[0-9]` rather than `\d`: in Rust/ripgrep `\d` is Unicode, in RE2 it is ASCII.

| pattern | occurrences | passages | papers | REF-section hits |
|---|---:|---:|---:|---:|
| `GSE[0-9]+` | 33,420 | 15,202 | 5,826 | 193 |
| `SR[RPXS][0-9]+` | 8,849 | 3,310 | 1,847 | 257 |
| `PRJNA[0-9]+` | 6,578 | 4,419 | 3,286 | 69 |
| `ST[0-9]{6}` | 2,682 | 887 | 571 | 66 |
| `GSM[0-9]+` | 2,655 | 527 | 331 | 11 |
| `SAMN[0-9]+` | 2,142 | 599 | 481 | 3 |
| `PR[0-9]{6}` | 918 | 310 | 211 | 9 |
| `phs[0-9]{6}` | 621 | 431 | 312 | 7 |
| `10\.21228/` | 18 | 16 | 13 | 1 |
| `4DN[A-Z]{2}[A-Z0-9]{7}` | 14 | 7 | 5 | 0 |
| `10\.26275/` | 3 | 3 | 2 | 0 |
| `HBM…`, `10\.35079/` | 2 each | 1 each | 1 each | 0 |
| `SNT…`, `LDG-[0-9]+`, `10\.60586/` | 0 | 0 | 0 | 0 |

The patterns have no word boundaries, as the brief specified, so `ST[0-9]{6}` and `PR[0-9]{6}` will include noise.
That is a precision question for the mining step, not for this benchmark.

**W2 (222-name dictionary, case-insensitive, word boundaries; `experiments/pmc_text/w2_dictionary.txt`)** gives identical per-name passage counts
from the three DuckDB formulations. `pmcgrep dict` and ripgrep with an ASCII-boundary alternation agree with each other
(788,242 passages with any name). DuckDB returns 788,240: 2 fewer passages overall, and per-name gaps of up to 5 passages on multi-word names
("The Cancer Genome Atlas", "UK Biobank"). These are passages where the words are separated by a tab or newline in the original text,
which the TSV copy turns into a space. Checked: `uk[ \t\n\r]+biobank` matches 1 passage that `uk biobank` misses.
`rg -i -w` returns 787,986 because `-w` uses Unicode word characters.

A caveat for the dictionary itself: case-insensitive matching makes TARGET (361k passages), IntAct, MIMIC, MassIVE, ENCODE, eMERGE and RECOVER
match ordinary English words. Ambiguous names need per-name case sensitivity or a judging step. That is a curation issue, not an engine issue.

## Speed

| workload | engine / format | sample time | throughput (text) | full corpus (extrap.) |
|---|---|---:|---:|---:|
| W1 | DuckDB over **R2**, 10 files | 47.7 s | ≈0.2 GB/s | **≈25 min** |
| W1 | DuckDB over R2, 2 files | 7.4–8.0 s | ≈0.2 GB/s | — |
| W1 | DuckDB, local zstd parquet | 2.6–3.0 s | ≈3.3 GB/s, ≈11M passages/s | ≈1.5 min warm; ≈4.5 min cold (disk) |
| W1 | ripgrep, all patterns, TSV | 2.55 s | ≈3.7 GB/s | ≈1.4 min warm; ≈15 min cold (320 GB at 360 MB/s) |
| W1 | ripgrep `-z`, zstd TSV | 2.67 s | — | ≈1.4 min warm; ≈4.5 min cold |
| W1 | `pmcgrep regex` (Rust RegexSet + rayon), TSV, with hit output | 2.8–3.0 s | ≈3.2 GB/s | ≈1.5 min warm |
| W2 | DuckDB `mine_mentions`-style join (1 file, 0.79 GB) | 262.8 s | ≈3 MB/s | **≈28 h** |
| W2 | DuckDB alternation prefilter + per-name regex join | 57 s | 0.16 GB/s | ≈30 min |
| W2 | DuckDB alternation prefilter + `contains()` + per-name regex | 4.7 s | ≈2 GB/s | **≈2.5 min warm** |
| W2 | DuckDB alternation prefilter only ("any name?") | 1.0 s | — | ≈30 s warm |
| W2 | DuckDB longest-first `regexp_extract_all` (non-overlapping matches) | 1.0 s | — | ≈30 s warm |
| W2 | `pmcgrep dict` (Aho-Corasick + ASCII boundary check), with hit output | 2.2 s | ≈4.3 GB/s | ≈70 s warm |
| W2 | ripgrep `-c -e '(?i-u)\b(?:…)\b'` | 2.7 s | — | ≈1.4 min warm |
| W2 | ripgrep `-i -w -F -f names` | **580 s** | 17 MB/s | ≈5 h; never use `-w` with many patterns |
| W3 | tantivy phrase query (`"common fund data ecosystem"` → 11; `"metabolomics workbench"` → 95) | 1 ms | — | ms |
| W3 | tantivy term regex `gse[0-9]+` | 6 ms | — | ms; 15,168 vs 15,202 (tokenizer differences) |
| W3 | DuckDB `contains(lower(text), …)`, local parquet | 0.62 s | — | ≈20 s warm |
| W3 | ripgrep `-F -i`, TSV | 0.28 s | — | ≈9 s if all 320 GB stay in cache (they won't) |
| W3 | DuckDB FTS bag-of-words + `contains()` post-filter | 0.9 s | — | slower than scanning |
| W3 | any scan over R2 | ≈ W1 R2 | — | ≈25 min |

Index build costs:

- **tantivy:** 195 s, 18.7 GB RSS, 4.1 GB index for the sample. Extrapolated: about 1.7 h and about 131 GB.
- **DuckDB FTS:** 47 s load plus 302 s build, **91 GB RSS**, 19.9 GB file for the sample. It has no phrase queries.
  Extrapolated memory makes it infeasible for the full corpus.

Notes:

- All the local engines converge on the same about 3–4 GB/s on this box. The remaining cost of a full-corpus scan is I/O:
  about 95 GB compressed fits in this host's 502 GB page cache, and 320 GB of plain TSV does not reliably fit.
  Compressed parquet or zstd text beats plain text when the files are not cached.
- Writing hit rows (pmcid, passage_index, section, pattern, match, ±60-byte snippet) costs nothing measurable.
  The W2 hits are 179 MB of TSV, 50 MB as parquet, and load into DuckDB in 0.3 s.

## Ergonomics

- **DuckDB, local mirror:** results are already SQL. Join to `lake.pmc.documents` or C2M2 tables, write parquet, or push to the lake.
  The same SQL runs against R2 (slow) or the mirror (fast). Snippets come from `regexp_extract(text, '.{0,60}PATTERN.{0,60}')`.
- **pmcgrep (Rust):** about 250 lines, builds in 22 s, and emits TSV that DuckDB reads in one `read_csv`. It needs its own 320 GB plain-text copy,
  or a zstd variant that is not written. It is a second tool to maintain, for at most 2× over correctly written DuckDB.
- **ripgrep:** good for one-off looks from the shell. `-o` drops the pmcid, so attaching passage keys needs `--json` or whole-line output.
  The `-w` trap above costs 200×.
- **tantivy:** sub-second phrase and term lookups, but returns pmcids and no match text (text is not stored). Accession regexes run on tokens,
  so `HBM123.ABCD.456` or DOI prefixes split across tokens, and recall differs slightly from a grep. It is a separate index to rebuild with each lake snapshot.

## Is a non-REF text corpus worth keeping?

No. In the sample, REF is 39% of rows but only **11.8% of text bytes**, and scan cost is per byte. Dropping REF saves about 12%.
REF also holds formal data citations: dataset DOIs and accessions in reference lists. 47 `ST` papers and 73 `SR*` papers in the sample
mention the accession only in REF. Filter with `section_type <> 'REF'` in the query instead.

## Lake transform models

Lead decision 4: corpus-wide mention tables in cdsci-lake, built by the ADR-0021 runner
(`transform/models/<schema>/<table>.sql`, one `SELECT`, header directives, sibling `.test.sql`); cfde-atlas-etl
pulls the CFDE slice. Drafts, ready to copy into cdsci-lake `transform/models/pmc/`:

| model | key | sample run (warm) | sample rows | full corpus (extrap.) |
|---|---|---:|---:|---|
| `pmc.accession_mention` (16 patterns, typed: `geo_series`, `sra`, `dbgap_study`, `mw_study`, `doi_prefix_*`, ...) | pmcid, passage_index, accession_type, accession | 1.2 s (12.7 s first run) | 45,330 | ≈1.5M rows; R2-bound ≈25 min, ≈1–7 min on a local mirror |
| `pmc.name_mention` (222 names, per-name case sensitivity) | pmcid, passage_index, name | 4.9 s | 331,435 | ≈10.6M rows; R2-bound ≈25 min, ≈2.5 min warm local |

Both uniqueness tests pass (0 rows). Run locally against the sample with `experiments/pmc_text/runmodels.py`,
which attaches a fake `lake.pmc.passages` view over the sample parquet.

Design choices in the drafts:

- **Literal prefilter, then per-pattern work on the candidates.** In the first drafts the prefilter regex came from
  a column or subquery. That ran in 93 s (accessions) and 758 s (names) instead of 1.2 s and 4.9 s. The name model's literal
  alternation is about 3.3 kB of generated SQL. Regenerate it when the dictionary changes. Moving the dictionary to a seed table
  doesn't remove this: the prefilter still has to be a literal.
- **Leading `\b` on accessions.** The brief's battery had no boundaries. With `\b`, `ST[0-9]{6}` drops from 2,682 to 105
  occurrences and `PR[0-9]{6}` from 918 to 43; most of the unbounded hits were inside longer tokens.
  GEO/SRA/BioProject counts barely move. DOI-prefix patterns capture the full DOI suffix.
- **Ambiguous names are case-sensitive** (42 names: TARGET, STRING, RECOVER, GEO, MIMIC, SPARC, ...). TARGET goes from
  360,864 passages to 887. They still need a judging step; case only removes the cheapest false positives.
- **Duplicate passages in `lake.pmc.passages`.** (pmcid, passage_index) is not unique: 10,233 keys in the sample
  (78 pmcids; 98% are byte-identical rows, i.e. an article ingested twice). `lake.pmc.documents` has 9,118
  duplicated pmcids corpus-wide. The models collapse duplicates (`max(n_matches)`, `min(section_type)`). The real fix
  belongs in the pmc EL in cdsci-lake.
- No snippet column. Context is one join away: `JOIN lake.pmc.passages USING (pmcid, passage_index)`.
  No program mapping either. Name → CFDE program is cfde-atlas-etl's slice, not a corpus-wide fact.
- Recall caveat: names split across a tab or newline in the source text (≈1 passage in 300k) are missed, as in every DuckDB variant above.

## Recommendation (minimum infrastructure)

0. **Land the two models in cdsci-lake** (`transform/models/pmc/`), `kind FULL`, run against R2 about 25 min each
   (extrapolated) per pmc snapshot. That is acceptable for a table rebuilt once per snapshot, so the mirror below is
   **optional**, for ad hoc work only.
1. **A local mirror of `lake.pmc.passages`** (optional; for ad hoc lookups and dictionary iteration): 4 columns, zstd parquet, about 95 GB, refreshed when the lake snapshot changes.
   `materialize.py` is the recipe; drop the sampling and the TSV step. Put it outside `/data/davsean/tmp`, which has a 7-day cleanup,
   for example `/data/davsean/pmc-passages/`. A full copy at the measured 8–17 s per file is about 1 h sequential (extrapolation), less in parallel.
2. **Query it with DuckDB.** For dictionaries, use prefilter, then `contains`, then per-name regex
   (`experiments/pmc_text/bench_duckdb.py`, mode `w2`). Port that shape into `bioc-intelligence` `mine_mentions.py`:
   it takes the same work from about 28 h to minutes.
3. **Don't build** the Rust engine, TSV shards, DuckDB FTS, or tantivy for now. Revisit tantivy only if someone needs many
   sub-second phrase lookups over the full corpus each day. It costs about 1.7 h to build and about 131 GB per snapshot (extrapolated).

## Reproduce

Scratch is in `/data/davsean/tmp/pmcbench/` (about 17 GB, auto-cleaned after 7 days).
`W=experiments/pmc_text` (absolute path), `B=/data/davsean/tmp/pmcbench/target/release/pmcgrep`.

```bash
# sample (from ~/Documents/git/cdsci-lake)
CU_OPENALEX_LAKE_BACKEND=postgres uv run python $W/materialize.py /data/davsean/tmp/pmcbench 10
CU_OPENALEX_LAKE_BACKEND=postgres uv run python $W/meta.py            # corpus totals from parquet metadata
# Rust tool
(cd $W/pmcgrep && CARGO_TARGET_DIR=/data/davsean/tmp/pmcbench/target cargo build --release)
cd /data/davsean/tmp/pmcbench
$B regex $W/w1_patterns.txt --count tsv/*.tsv          # or --out hits.tsv
$B dict  $W/w2_dictionary.txt --count tsv/*.tsv
$B index-build tantivy tsv/*.tsv; $B index-query tantivy '"common fund data ecosystem"'; $B index-regex tantivy 'gse[0-9]+'
# DuckDB
uv run --with duckdb==1.5.4 python $W/bench_duckdb.py w1 'parquet/*.parquet'
uv run --with duckdb==1.5.4 python $W/bench_duckdb.py w2 'parquet/*.parquet'        # prefilter + contains + regex
uv run --with duckdb==1.5.4 python $W/bench_duckdb.py w2join parquet/part00.parquet # mine_mentions shape
uv run --with duckdb==1.5.4 python $W/bench_duckdb.py w3 'parquet/*.parquet' 'common fund data ecosystem'
uv run --with duckdb==1.5.4 python $W/w2more.py $W/w2_dictionary.txt      # contains variant + extract_all variant
uv run --with duckdb==1.5.4 python $W/w2variants.py $W/w2_dictionary.txt  # alternation prefilter variants
uv run --with duckdb==1.5.4 python $W/fts.py                              # DuckDB FTS (edit paths; needs ~90 GB RAM)
uv run --with duckdb==1.5.4 python $W/runmodels.py                        # the two draft lake models against the sample
# over R2 (from ~/Documents/git/cdsci-lake): pass comma-joined r2:// paths from files.txt
CU_OPENALEX_LAKE_BACKEND=postgres uv run python $W/bench_duckdb.py w1 "$(paste -sd, /data/davsean/tmp/pmcbench/files.txt)"
# ripgrep
rg -c -f $W/w1_patterns.txt tsv
rg -c -e "$(python3 -c "import re;print(r'(?i-u)\b(?:'+'|'.join(re.escape(l) for l in open('$W/w2_dictionary.txt').read().splitlines() if l)+r')\b')")" tsv
```

## Open questions

- R2 throughput was not tuned (`threads`, HTTP settings). If R2 could reach 1 GB/s, the mirror would matter less.
- Full-corpus numbers are linear extrapolations from 3.1% of rows. Page-cache behavior at 95 GB with other tenants on the host is untested.
- Dictionary semantics: per-name overlapping counts, which is what this benchmark measures, or longest-match, non-overlapping
  (`regexp_extract_all`, 5× cheaper)? Downstream mining should pick one.
