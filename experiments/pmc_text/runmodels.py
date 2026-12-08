import duckdb, time
import os; os.chdir('/data/davsean/tmp/pmcbench'); M = os.path.dirname(os.path.abspath(__file__)) + '/models/pmc/'
con = duckdb.connect()
con.sql("attach ':memory:' as lake; create schema lake.pmc; create view lake.pmc.passages as select * from 'parquet/*.parquet'")
for m in ["accession_mention", "name_mention"]:
    t = time.time()
    con.sql(f"create table lake.pmc.{m} as " + open(M + f"{m}.sql").read())
    print(m, f"{time.time()-t:.1f}s", con.sql(f"select count(*), sum(n_matches), count(distinct pmcid) from lake.pmc.{m}").fetchone(),
          "test rows:", len(con.sql(open(M + f"{m}.test.sql").read()).fetchall()))
con.sql("select accession_type, count(*) passages, sum(n_matches) occ from lake.pmc.accession_mention group by 1 order by 2 desc").show()
con.sql("select name, count(*) passages from lake.pmc.name_mention where name in ('TARGET','RECOVER','GEO','HuBMAP','GTEx','STRING','Metabolomics Workbench') group by 1 order by 2 desc").show()
