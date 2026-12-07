import duckdb, time, os
db = "/data/davsean/tmp/pmcbench/fts_all.duckdb"
if os.path.exists(db): os.remove(db)
con = duckdb.connect(db)
con.sql("set temp_directory='/data/davsean/tmp/pmcbench/duckdb_tmp'")
t = time.time()
con.sql("create table p as select row_number() over () id, * from 'parquet/*.parquet'")
print("load", round(time.time()-t, 1))
t = time.time()
con.sql("pragma create_fts_index('p', 'id', 'text', stemmer='none', stopwords='none', overwrite=1)")
con.sql("checkpoint")
print("fts build", round(time.time()-t, 1))
for ph in ['common fund data ecosystem', 'hubmap', 'gene expression omnibus']:
    for _ in range(2):
        t = time.time()
        n = con.sql(f"select count(*) from (select fts_main_p.match_bm25(id, '{ph}', conjunctive := 1) s from p) where s is not null").fetchone()
        print(ph, n, round(time.time()-t, 3))
# phrase = bag-of-words FTS prefilter + exact contains() post-filter
for _ in range(2):
    t = time.time()
    n = con.sql("select count(*) from (select id, fts_main_p.match_bm25(id, 'common fund data ecosystem', conjunctive := 1) s from p) f join p using (id) where s is not null and contains(lower(p.text), 'common fund data ecosystem')").fetchone()
    print("phrase w/ postfilter", n, round(time.time()-t, 3))
con.close()
t = time.time(); con = duckdb.connect(db, read_only=True)
print("text-only db reopen", round(time.time()-t,3))
