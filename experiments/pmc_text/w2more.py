import duckdb, re, time, sys
names = [l for l in open(sys.argv[1]).read().splitlines() if l]
lit = lambda s: "'" + s.replace("'", "''") + "'"
con = duckdb.connect()
con.sql("create temp table names(name varchar, lname varchar, pattern varchar)")
con.executemany("insert into names values (?,?,?)", [[n, n.lower(), r"(?i)\b" + re.escape(n) + r"\b"] for n in names])
alt = lit(r"(?i)\b(?:" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")\b")
t = time.time()
r = con.sql(f"""with c as (select * from 'parquet/*.parquet' where regexp_matches(text, {alt}))
  select n.name, count(*) from c join names n on contains(lower(c.text), n.lname) and regexp_matches(c.text, n.pattern) group by 1""").fetchall()
print("prefilter + contains + per-name regex", f"{time.time()-t:.1f}s", sum(x[1] for x in r))
open("w2_duck_contains.tsv","w").write("".join(f"{a}\t{b}\n" for a,b in sorted(r)))
t = time.time()
r = con.sql(f"""select lower(m) lm, count(*) occ, count(distinct (pmcid, passage_index)) passages from
  (select pmcid, passage_index, unnest(regexp_extract_all(text, {alt})) m from 'parquet/*.parquet' where regexp_matches(text, {alt}))
  group by 1""").fetchall()
print("extract_all longest-first (non-overlapping)", f"{time.time()-t:.1f}s", sum(x[1] for x in r))
