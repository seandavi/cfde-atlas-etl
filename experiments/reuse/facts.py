"""Raw internal/external facts per (paper, program) for every mention paper.

  CU_OPENALEX_LAKE_BACKEND=postgres uv run python facts.py [outdir]

Writes <outdir>/paper_program_facts.parquet, one row per (pmid, program) in
seed_mentions:
  program_grants        program core projects funding the paper (RePORTER publink)
  other_program_grants  other CFDE programs funding it ("program:core" strings)
  cfde_core_projects    CFDE ecosystem awards funding it (analytics.publications)
  repo_linked           a repository lists this paper for one of the program's seeds
  n_authors             OpenAlex authors on the paper (null = paper not in OpenAlex)
  author_overlap_n      paper authors who also author another paper of the program
  author_overlap_n_small  same, counting only program papers with <= 30 authors
                        (consortium mega-papers otherwise make everyone "internal")
  first_last_overlap    the paper's first or last author is in author_overlap
  external_default      no program grant (the user's default rule); every other
                        rule is a filter on these columns, see report.py
"""

import sys

from cdsci.lake import lake_connect

OUT = sys.argv[1] if len(sys.argv) > 1 else "/data/davsean/tmp/reuse"
con = lake_connect(read_only=True)
for t in ("seed_mentions", "program_grants", "program_pmids", "cfde_pmids", "paper_authors"):
    con.sql(f"create temp view {t} as select * from '{OUT}/{t}.parquet'")

con.sql("""create temp table pp as select pmid, program, bool_or(repo_linked) repo_linked
  from seed_mentions where pmid is not null group by all""")
con.sql("""create temp table pg as
  select distinct l.pmid, g.program, g.core_project_num from lake.reporter.publink l
  join program_grants g on g.core_project_num = l.project_number
  where l.pmid in (select pmid from pp)""")

# authors of program papers, with paper size
con.sql("""create temp table prog_auth as
  select distinct x.program, a.pmid, a.author_id, n.n
  from program_pmids x join paper_authors a using (pmid)
  join (select pmid, count(distinct author_id) n from paper_authors group by 1) n using (pmid)""")
con.sql("""create temp table ov as
  select p.pmid, p.program, count(distinct a.author_id) n_authors,
    count(distinct a.author_id) filter (where pa.author_id is not null) author_overlap_n,
    count(distinct a.author_id) filter (where pa.author_id is not null and pa.n <= 30) author_overlap_n_small,
    bool_or(pa.author_id is not null and a.author_position in ('first', 'last')) first_last_overlap
  from pp p join paper_authors a using (pmid)
  left join prog_auth pa on pa.program = p.program and pa.author_id = a.author_id and pa.pmid <> p.pmid
  group by all""")

con.sql(f"""COPY (select *, len(program_grants) = 0 external_default from (
select p.pmid, p.program,
  coalesce((select list(distinct core_project_num order by core_project_num) from pg where pg.pmid = p.pmid and pg.program = p.program), []) program_grants,
  coalesce((select list(distinct pg.program || ':' || core_project_num order by 1) from pg where pg.pmid = p.pmid and pg.program <> p.program), []) other_program_grants,
  coalesce((select list(distinct core_project_number order by core_project_number) from cfde_pmids c where c.pmid = p.pmid), []) cfde_core_projects,
  p.repo_linked, o.n_authors, coalesce(o.author_overlap_n, 0) author_overlap_n,
  coalesce(o.author_overlap_n_small, 0) author_overlap_n_small, coalesce(o.first_last_overlap, false) first_last_overlap
from pp p left join ov o using (pmid, program))
) TO '{OUT}/paper_program_facts.parquet' (FORMAT parquet)""")
print(con.sql(f"""select count(*), count(*) filter (where external_default), count(n_authors),
  count(*) filter (where external_default and author_overlap_n > 0),
  count(*) filter (where external_default and author_overlap_n_small > 0),
  count(*) filter (where external_default and first_last_overlap)
  from '{OUT}/paper_program_facts.parquet'""").fetchone())
