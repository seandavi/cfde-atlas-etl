"""Pull PMC passages for a stratified sample of 'external' tier-1 mentions (Q2 hand-labeling).

  CU_OPENALEX_LAKE_BACKEND=postgres uv run python sample_passages.py [outdir] [n_per_program]

Writes <outdir>/mention_sample_passages.parquet and prints a compact listing.
Sample: up to n (default 3) external Europe PMC mentions per program, seeded,
GTEx phs000424 capped at 3 so it doesn't dominate; one query over
lake.pmc.passages filtered by pmcid list.
"""

import sys

from cdsci.lake import lake_connect

OUT = sys.argv[1] if len(sys.argv) > 1 else "/data/davsean/tmp/reuse"
N = int(sys.argv[2]) if len(sys.argv) > 2 else 3
con = lake_connect(read_only=True)
con.sql("select setseed(0.42)")
con.sql(f"""create temp table samp as
with e as (select distinct pmid, pmcid, program, accession, accession_type, year
           from '{OUT}/seed_mentions.parquet' m join '{OUT}/paper_program_facts.parquet' f using (pmid, program)
           -- the v1 external rule (see report.py); the 2026-12-07 sample was drawn with it
           where tier = 1 and pmcid is not null and f.external_default and not m.repo_linked
             and len(f.cfde_core_projects) = 0 and len(f.other_program_grants) = 0),
r as (select *, row_number() over (partition by program order by hash(pmcid || accession || 'v1')) rn from e)
select * from r where rn <= case when program = 'GTEx' then {2 * N} else {N} end""")
pmcids = [r[0] for r in con.sql("select distinct pmcid from samp").fetchall()]
print(len(pmcids), "papers", flush=True)
# literal IN list so DuckDB pushes it into the parquet scan (row-group pruning);
# an IN (subquery) here forces a full 225 GB scan (>50 min).
inlist = ",".join(f"'{p}'" for p in pmcids if p.startswith("PMC") and p[3:].isdigit())
con.sql(f"""create temp table pas as
  select pmcid, passage_index, section_type, text from lake.pmc.passages where pmcid in ({inlist})""")
con.sql(f"""COPY (
  select s.program, s.accession, s.accession_type, s.pmcid, s.pmid, s.year, p.section_type, p.passage_index, p.text
  from samp s left join pas p on p.pmcid = s.pmcid and contains(lower(p.text), lower(s.accession))
  order by s.program, s.pmcid, p.passage_index
) TO '{OUT}/mention_sample_passages.parquet' (FORMAT parquet)""")
for row in con.sql(f"select * from '{OUT}/mention_sample_passages.parquet'").fetchall():
    prog, acc, _, pmcid, pmid, year, sec, idx, text = row
    t = (text or "")
    i = t.lower().find(acc.lower())
    snip = t[max(0, i - 300): i + 200].replace("\n", " ") if i >= 0 else "(accession not found in PMC passages)"
    print(f"\n[{prog}] {acc} {pmcid} pmid={pmid} {year} {sec}#{idx}\n  {snip}")
