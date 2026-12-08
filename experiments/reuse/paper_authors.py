"""OpenAlex authors for every mention paper and every program paper.

  CU_OPENALEX_LAKE_BACKEND=postgres uv run python paper_authors.py [outdir]

Writes <outdir>/paper_authors.parquet: pmid, work_id, author_id, author_position.
Reads seed_mentions.parquet and program_pmids.parquet for the PMID set.
"""

import sys
import time

from cdsci.lake import lake_connect

OUT = sys.argv[1] if len(sys.argv) > 1 else "/data/davsean/tmp/reuse"
con = lake_connect(read_only=True)
t0 = time.time()
con.sql(f"""create temp table p as
  select distinct pmid from '{OUT}/seed_mentions.parquet' where pmid is not null
  union select distinct pmid from '{OUT}/program_pmids.parquet'""")
con.sql("create temp table w as select id work_id, pmid from lake.openalex.works where pmid in (select pmid from p)")
print("pmids", con.sql("select count(*) from p").fetchone()[0], "works", con.sql("select count(*) from w").fetchone()[0],
      f"{time.time() - t0:.0f}s", flush=True)
con.sql(f"""COPY (
  select w.pmid, a.work_id, a.author_id, a.author_position
  from lake.openalex.works_authorships a join w using (work_id) where a.author_id is not null
) TO '{OUT}/paper_authors.parquet' (FORMAT parquet)""")
print("authorships", con.sql(f"select count(*), count(distinct pmid) from '{OUT}/paper_authors.parquet'").fetchone(),
      f"{time.time() - t0:.0f}s")
