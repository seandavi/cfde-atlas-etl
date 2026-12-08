import duckdb, re, time, sys
names = [l for l in open(sys.argv[1]).read().splitlines() if l]
lit = lambda s: "'" + s.replace("'", "''") + "'"
alt = "|".join(re.escape(n) for n in names)
altl = "|".join(re.escape(n.lower()) for n in names)
con = duckdb.connect()
for label, expr in [
    ("(?i)\\b(alt)\\b", f"regexp_matches(text, {lit(r'(?i)\b(?:' + alt + r')\b')})"),
    ("lower + \\b(alt)\\b", f"regexp_matches(lower(text), {lit(r'\b(?:' + altl + r')\b')})"),
    ("(?i)(alt) no \\b", f"regexp_matches(text, {lit('(?i)(?:' + alt + ')')})"),
]:
    t = time.time()
    n = con.sql(f"select count(*) filter (where {expr}) from 'parquet/*.parquet'").fetchone()[0]
    print(f"{label}\t{n}\t{time.time()-t:.1f}s", flush=True)
