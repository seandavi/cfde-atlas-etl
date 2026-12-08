"""Seed mentions (Q2/Q3) from pre-extracted link tables. Raw facts only;
internal/external is derived later (facts.py, report.py).

Run after build_seed.py and mdc_route.py, from ~/Documents/git/cdsci-lake:
  CU_OPENALEX_LAKE_BACKEND=postgres uv run python <worktree>/experiments/reuse/mentions.py [outdir]

Link sources (src column, '+'-joined when several agree):
  epmc       lake.europepmc.annotations (Europe PMC text-mined accessions, OA subset)
  repo_link  lake.omicidx.publication_accession_linkage (repository lists the paper)
  mdc        DataCite/MDC Data Citation Corpus v4.1 (mdc_matches.parquet; DOI->PMID via icite)

Outputs (outdir):
  seed_mentions.parquet  pmid, program, accession, accession_type, tier, pmcid, src,
                         repo_linked (repository lists this paper for this accession), year
  paper_nonseed.parquet  per paper with >=1 tier-1 mention: non-seed dbGaP/GEO
                         accessions Europe PMC found in the same paper (Q3)
  mdc_unmapped.parquet   MDC matches whose publication DOI has no PMID in iCite
"""

import sys

from cdsci.lake import lake_connect

OUT = sys.argv[1] if len(sys.argv) > 1 else "/data/davsean/tmp/reuse"
con = lake_connect(read_only=True)
for t in ("cfde_dataset_seed", "mdc_matches"):
    con.sql(f"create temp view {t} as select * from '{OUT}/{t}.parquet'")

# One row per seed accession; tier = best tier over its routes.
con.sql("""create temp table seed as
  select program, accession, accession_type, min(tier) tier
  from cfde_dataset_seed where not excluded group by all""")

# Europe PMC annotation keys normalized to the seed's accession form.
con.sql("""create temp table ann as
  select pmid, pmcid, database,
    case when database = 'doi' then lower(accession)
         when database = 'dbgap' then lower(regexp_extract(accession, '(?i)phs\\d{6}'))
         else upper(accession) end acc
  from lake.europepmc.annotations
  where database in ('geo','bioproject','dbgap','gen','metagenomics','doi','ega','arrayexpress')""")

# MDC publication DOI -> PMID (iCite).
con.sql("create temp table mdc_dois as select distinct pub_doi from mdc_matches")
con.sql("""create temp table doi2pmid as
  select lower(i.doi) pub_doi, min(i.pmid) pmid from lake.icite.metadata i
  where lower(i.doi) in (select pub_doi from mdc_dois) group by 1""")
con.sql(f"""COPY (select m.* from mdc_matches m anti join doi2pmid d using (pub_doi))
  TO '{OUT}/mdc_unmapped.parquet' (FORMAT parquet)""")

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
  from seed s join lake.omicidx.publication_accession_linkage l on l.accession = s.accession),
d as (
  select distinct d.pmid, null::varchar pmcid, x.program, x.accession, x.accession_type, x.tier, 'mdc' AS src
  from mdc_matches x join doi2pmid d using (pub_doi))
select pmid, program, accession, any_value(accession_type) accession_type, min(tier) tier,
       max(pmcid) pmcid, string_agg(distinct src, '+' order by src) AS src
from (select * from e union all select * from l union all select * from d) group by pmid, program, accession""")

con.sql(f"""COPY (
select m.*, rl.pmid is not null repo_linked, i.year
from m
left join (select distinct pmid, accession from lake.omicidx.publication_accession_linkage) rl
  on rl.pmid = m.pmid and rl.accession = m.accession
left join (select pmid, any_value(year) AS year from lake.icite.metadata group by 1) i on i.pmid = m.pmid
) TO '{OUT}/seed_mentions.parquet' (FORMAT parquet)""")

# Q3: non-seed NIH datasets (dbGaP phs, GEO GSE) in papers that mention a tier-1 seed.
con.sql(f"""COPY (
  with p as (select distinct pmid from '{OUT}/seed_mentions.parquet' where tier = 1),
  seedacc as (select distinct accession from seed)
  select distinct a.pmid, a.database, a.acc
  from ann a join p using (pmid)
  where ((a.database = 'dbgap' and a.acc is not null and a.acc <> '') or (a.database = 'geo' and regexp_matches(a.acc, '^GSE\\d+$')))
    and a.acc not in (select accession from seedacc)
) TO '{OUT}/paper_nonseed.parquet' (FORMAT parquet)""")
print(con.sql(f"select tier, src, count(*) n, count(distinct pmid) papers from '{OUT}/seed_mentions.parquet' group by all order by 1, 2").fetchall())
print("mdc unmapped rows", con.sql(f"select count(*) from '{OUT}/mdc_unmapped.parquet'").fetchone()[0])
