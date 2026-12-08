"""First cut of reuse (Q2) and co-use (Q3) from pre-extracted link tables.

Run after build_seed.py, from ~/Documents/git/cdsci-lake:
  CU_OPENALEX_LAKE_BACKEND=postgres uv run python <worktree>/experiments/reuse/mentions.py [outdir]

Inputs (outdir): cfde_dataset_seed, program_pmids, cfde_pmids parquet.
Outputs (outdir):
  seed_mentions.parquet  one row per (pmid, program, accession) mention, with
                         src (epmc|repo_link), tier, mention_class, year
  paper_nonseed.parquet  per paper with >=1 tier-1 mention: non-seed dbGaP/GEO
                         accessions Europe PMC found in the same paper (Q3)

mention_class, first match wins:
  own_program     paper funded by a grant of the seed's program (RePORTER publink)
  repo_linked     repository lists the paper for this accession (omicidx linkage)
  cfde_funded     paper funded by a CFDE ecosystem grant (analytics.publications)
  other_program   paper funded by a different CFDE program's grant
  external        none of the above
"""

import sys

from cdsci.lake import lake_connect

OUT = sys.argv[1] if len(sys.argv) > 1 else "/data/davsean/tmp/reuse"
con = lake_connect(read_only=True)
for t in ("cfde_dataset_seed", "program_pmids", "cfde_pmids"):
    con.sql(f"create temp view {t} as select * from '{OUT}/{t}.parquet'")

# One row per seed accession; tier = best tier over its routes.
con.sql("""create temp table seed as
  select program, accession, accession_type, min(tier) tier, string_agg(distinct route, '+' order by route) routes
  from cfde_dataset_seed where not excluded group by all""")

# Europe PMC annotation keys normalized to the seed's accession form.
con.sql("""create temp table ann as
  select pmid, pmcid, database,
    case when database = 'doi' then lower(accession)
         when database = 'dbgap' then lower(regexp_extract(accession, '(?i)phs\\d{6}'))
         else upper(accession) end acc
  from lake.europepmc.annotations
  where database in ('geo','bioproject','dbgap','gen','metagenomics','doi','ega','arrayexpress')""")

con.sql("""create temp table m as
with e as (
  select distinct a.pmid, a.pmcid, s.program, s.accession, s.accession_type, s.tier, 'epmc' AS src
  from seed s join ann a on a.acc = s.accession
   and a.database = case s.accession_type when 'geo_series' then 'geo' when 'bioproject' then 'bioproject'
       when 'dbgap_study' then 'dbgap' when 'doi' then 'doi' when 'ega' then 'ega' when 'arrayexpress' then 'arrayexpress'
       else a.database end
   and (s.accession_type not in ('sra_study','sra_sample','sra_run') or a.database in ('gen','metagenomics'))),
l as (
  select distinct l.pmid, null::varchar pmcid, s.program, s.accession, s.accession_type, s.tier, 'repo_link' AS src
  from seed s join lake.omicidx.publication_accession_linkage l on l.accession = s.accession)
select pmid, program, accession, any_value(accession_type) accession_type, min(tier) tier,
       max(pmcid) pmcid, string_agg(distinct src, '+' order by src) AS src
from (select * from e union all select * from l) group by pmid, program, accession""")

con.sql(f"""create temp table seed_mentions as
select m.*,
  case when op.pmid is not null then 'own_program'
       when rl.pmid is not null then 'repo_linked'
       when cf.pmid is not null then 'cfde_funded'
       when xp.pmid is not null then 'other_program'
       else 'external' end mention_class,
  i.year
from m
left join (select distinct program, pmid from program_pmids) op on op.pmid = m.pmid and op.program = m.program
left join (select distinct pmid, accession from lake.omicidx.publication_accession_linkage) rl on rl.pmid = m.pmid and rl.accession = m.accession
left join (select distinct pmid from cfde_pmids) cf on cf.pmid = m.pmid
left join (select distinct pmid from program_pmids) xp on xp.pmid = m.pmid
left join (select pmid, any_value(year) AS year from lake.icite.metadata group by 1) i on i.pmid = m.pmid""")
con.sql(f"COPY seed_mentions TO '{OUT}/seed_mentions.parquet' (FORMAT parquet)")

# Q3: non-seed NIH datasets (dbGaP phs, GEO GSE) in papers that mention a tier-1 seed.
con.sql(f"""COPY (
  with p as (select distinct pmid from seed_mentions where tier = 1),
  seedacc as (select distinct accession from seed)
  select distinct a.pmid, a.database, a.acc
  from ann a join p using (pmid)
  where ((a.database = 'dbgap' and a.acc is not null and a.acc <> '') or (a.database = 'geo' and regexp_matches(a.acc, '^GSE\\d+$')))
    and a.acc not in (select accession from seedacc)
) TO '{OUT}/paper_nonseed.parquet' (FORMAT parquet)""")
print(con.sql("select tier, mention_class, count(*) n, count(distinct pmid) papers from seed_mentions group by all order by 1, 2").fetchall())
