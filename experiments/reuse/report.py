"""Print the markdown tables used in docs/reuse/cfde-dataset-inventory.md.

  uv run --with duckdb python report.py [outdir] [rule]

rule picks what "external" means in the detailed tables (all three are in the
first table either way); every rule is a filter on paper_program_facts:
  default  no RePORTER grant from the program (user default, 2026-12-07)
  v1       default + not the repository-linked paper + no CFDE ecosystem or
           other-program grant (the first-cut rule)
  strict   v1 + no author overlap with the program's <=30-author papers
Reads only the parquet outputs of build_seed.py / mentions.py.
"""

import sys

import duckdb

OUT = sys.argv[1] if len(sys.argv) > 1 else "/data/davsean/tmp/reuse"
RULE = sys.argv[2] if len(sys.argv) > 2 else "default"
assert RULE in ("default", "v1", "strict"), RULE
con = duckdb.connect()
for t in ("cfde_dataset_seed", "paper_nonseed", "program_grants", "program_pmids", "paper_program_facts"):
    con.sql(f"create view {t} as select * from '{OUT}/{t}.parquet'")
# Derived classes from raw facts. mention_class keeps the first-cut precedence
# (descriptive); ext_* are the external rules; ext is the chosen one.
con.sql(f"""create view sm0 as select m.*,
  case when len(f.program_grants) > 0 then 'own_program' when m.repo_linked then 'repo_linked'
       when len(f.cfde_core_projects) > 0 then 'cfde_funded' when len(f.other_program_grants) > 0 then 'other_program'
       else 'external' end mention_class,
  f.external_default ext_default,
  f.external_default and not m.repo_linked and len(f.cfde_core_projects) = 0 and len(f.other_program_grants) = 0 ext_v1,
  f.external_default and not m.repo_linked and len(f.cfde_core_projects) = 0 and len(f.other_program_grants) = 0
    and f.author_overlap_n_small = 0 ext_strict
from '{OUT}/seed_mentions.parquet' m left join paper_program_facts f using (pmid, program)""")
con.sql(f"create view seed_mentions as select *, coalesce(ext_{RULE}, true) ext from sm0")  # null facts = no pmid
con.sql("""create view seed as select program, accession, accession_type, repository, min(tier) tier,
  string_agg(distinct route, '+' order by route) routes from cfde_dataset_seed where not excluded group by all""")
con.sql("create view m1 as select * from seed_mentions where tier = 1")
# Co-use needs unambiguous attribution: drop tier-1 accessions claimed by >1
# program (multi-funded deposits, e.g. a GSE from a paper with HuBMAP and SenNet grants).
con.sql("""create view m1u as select * from m1 where accession in
  (select accession from seed where tier = 1 group by 1 having count(distinct program) = 1)""")


def show(title: str, sql: str) -> None:
    print(f"\n### {title}\n")
    print(md(sql))


def md(sql: str) -> str:
    r = con.sql(sql)
    cols, rows = r.columns, r.fetchall()
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join("" if v is None else str(v) for v in row) + " |" for row in rows]
    return "\n".join(out)


show("Program grant sets", """select program, count(*) grants,
  count(*) filter (where how like '%title%') by_title, count(*) filter (where how like '%foa%') by_foa,
  count(*) filter (where how like '%cfde_core%') cfde_core,
  (select count(distinct pmid) from program_pmids p where p.program = g.program) papers
  from program_grants g group by 1 order by 1""")

show(f"External rules compared (tier 1, distinct papers; detailed tables below use rule = {RULE})", """
select program, count(distinct pmid) all_papers,
  count(distinct pmid) filter (where ext_default) ext_default, count(distinct pmid) filter (where ext_v1) ext_v1,
  count(distinct pmid) filter (where ext_strict) ext_strict
from m1 group by rollup (program) order by program nulls last""")

show("Author-overlap facts on no-program-grant tier-1 (paper, program) pairs", """
with x as (select distinct m.pmid, m.program from m1 m where ext_default and pmid is not null)
select count(*) pairs, count(f.n_authors) in_openalex,
  count(*) filter (where f.author_overlap_n > 0) any_overlap,
  count(*) filter (where f.author_overlap_n_small > 0) overlap_small_papers,
  count(*) filter (where f.first_last_overlap) first_or_last_overlap
from x join paper_program_facts f using (pmid, program)""")

show("Link-source overlap, tier 1 (distinct papers by source combination)", """
select src, count(distinct pmid) papers, count(distinct pmid) filter (where ext) ext_papers
from m1 group by 1 order by 2 desc""")

show("MDC added vs Europe PMC, tier 1, by program (distinct papers)", """
with p as (select program, pmid, bool_or(src like '%epmc%') e, bool_or(src like '%mdc%') d from m1 group by all)
select program, count(*) filter (where e) epmc, count(*) filter (where d) mdc, count(*) filter (where e and d) both_,
  count(*) filter (where d and not e) mdc_only, count(*) filter (where e and not d) epmc_only
from p group by rollup (program) order by program nulls last""")

show("Seed accessions by program x repository x route (distinct accessions; excluded seeds dropped)", """
pivot (select program, repository, accession, route from cfde_dataset_seed where not excluded)
on route using count(distinct accession) group by program, repository order by program, repository""")

show("Tier-1 seeds per program (r1 C2M2, r2_link, r3_grant, r4 dbGaP name) and route overlap", """
with s as (select program, accession, list(distinct route) r from cfde_dataset_seed where not excluded and tier = 1 group by all)
select program, count(*) tier1_accessions,
  count(*) filter (where list_contains(r, 'r1_c2m2')) r1,
  count(*) filter (where list_contains(r, 'r2_link')) r2_link,
  count(*) filter (where list_contains(r, 'r3_grant')) r3_grant,
  count(*) filter (where list_contains(r, 'r4_dbgap_name')) r4,
  count(*) filter (where len(r) > 1) in_2plus_routes
from s group by 1 order by 1""")

show("Pairwise route overlap (distinct program+accession, all tiers)", """
with s as (select distinct program, accession, route from cfde_dataset_seed where not excluded)
select a.route, b.route route_b, count(*) shared from s a join s b using (program, accession)
where a.route < b.route group by all order by shared desc""")

show("Tier-1 mentions by program and class (distinct papers)", """
pivot (select program, mention_class, pmid from m1) on mention_class using count(distinct pmid) group by program order by program""")

show("Tier-1 seeds with >=1 external paper, per program", """
select s.program, count(distinct s.accession) tier1_seeds,
  count(distinct m.accession) filter (where m.pmid is not null) mentioned_any,
  count(distinct m.accession) filter (where m.ext) mentioned_external,
  count(distinct m.pmid) filter (where m.ext) external_papers
from (select * from seed where tier = 1) s left join m1 m using (program, accession) group by 1 order by external_papers desc""")

show("Top 25 tier-1 datasets by external papers", """
select program, accession, accession_type, count(distinct pmid) external_papers,
  min(year) first_year, max(year) last_year
from m1 where ext group by all order by external_papers desc limit 25""")

show("External papers per year (tier 1, all programs; GTEx phs000424 shown separately)", """
select year, count(distinct pmid) filter (where accession <> 'phs000424') excl_gtex_phs,
  count(distinct pmid) filter (where accession = 'phs000424') gtex_phs000424,
  count(distinct pmid) all_external
from m1 where ext and year >= 2010 group by 1 order by 1""")

show("Tier-2 (candidate) mentions by class, distinct papers", """
select mention_class, count(distinct pmid) papers, count(distinct accession) accessions
from seed_mentions where tier = 2 group by 1 order by 2 desc""")

show("Tier-1 accessions attributed to >1 program (excluded from co-use)", """
select count(*) accessions from (select accession from seed where tier = 1 group by 1 having count(distinct program) > 1)""")

show("Q3 co-use: papers mentioning unambiguous tier-1 seeds from >=2 programs", """
with p as (select pmid, count(distinct program) n, bool_or(not ext) any_own from m1u group by 1)
select n n_programs, count(*) papers, count(*) filter (where not any_own) papers_all_external from p group by 1 order by 1""")

show("Q3 top program pairs in the same paper (unambiguous tier-1 seeds)", """
with p as (select distinct pmid, program from m1u),
own as (select distinct pmid from m1u where not ext)
select a.program, b.program program_b, count(*) papers,
  count(*) filter (where pmid not in (select pmid from own)) papers_all_external
from p a join p b using (pmid) where a.program < b.program
group by all order by papers desc limit 15""")

show("Q3 tier-1 seed papers that also mention non-CFDE NIH datasets", """
with p as (select pmid, bool_or(ext) ext from m1 group by 1),
n as (select pmid, bool_or(database = 'dbgap') phs, bool_or(database = 'geo') gse from paper_nonseed group by 1)
select count(*) seed_papers, count(*) filter (where n.phs) with_other_dbgap, count(*) filter (where n.gse) with_other_gse,
  count(*) filter (where p.ext) external_seed_papers,
  count(*) filter (where p.ext and n.phs) ext_with_other_dbgap, count(*) filter (where p.ext and n.gse) ext_with_other_gse
from p left join n using (pmid)""")

show("Q3 top non-CFDE dbGaP studies co-mentioned with a tier-1 seed (external papers)", """
select n.acc phs, count(distinct n.pmid) papers, string_agg(distinct m.program, ', ') with_programs
from paper_nonseed n join m1 m using (pmid) where n.database = 'dbgap' and m.ext
group by 1 order by 2 desc limit 15""")
