import json, time, urllib.parse, urllib.request, duckdb
E="https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
hits=json.load(open("bp_grant_hits.json"))
ids=sorted({i for v in hits.values() for i in v})
data=urllib.parse.urlencode({"db":"bioproject","id":",".join(ids),"retmode":"json"}).encode()
r=json.load(urllib.request.urlopen(E+"/esummary.fcgi",data))["result"]
acc={i:r[i]["project_acc"] for i in ids}
rows=[(p,acc[i],r[i]["project_title"][:70],r[i].get("registration_date","")[:4]) for p,v in hits.items() for i in v]
duckdb.sql("create table t(program varchar, acc varchar, title varchar, yr varchar)")
duckdb.executemany("insert into t values (?,?,?,?)",rows)
seed="'/data/davsean/tmp/reuse/cfde_dataset_seed.parquet'"
print(duckdb.sql(f"select t.program, count(*) n, count(s.accession) in_seed, string_agg(distinct s.route,',') routes from t left join (select distinct program, accession, route from {seed}) s on s.accession=t.acc group by 1 order by 1"))
print(duckdb.sql("select * from t where program in ('HuBMAP','SPARC','4DN') order by program limit 25"))
duckdb.sql("copy t to 'bp_grant_hits.parquet'")
