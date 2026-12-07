"""DuckDB regexp baseline for W1 (accession battery) and W2 (dictionary).

  uv run --with duckdb==1.5.4 python bench_duckdb.py w1 "<parquet glob or list>"
  uv run --with duckdb==1.5.4 python bench_duckdb.py w2 "<parquet glob>"         # alternation prefilter + contains + per-name regex
  uv run --with duckdb==1.5.4 python bench_duckdb.py w2join "<parquet glob>"     # mine_mentions-style join
  uv run --with duckdb==1.5.4 python bench_duckdb.py w3 "<parquet glob>" "<phrase>"
For R2, run from ~/Documents/git/cdsci-lake with `uv run python` and pass r2:// paths (uses lake secrets).
"""
import sys, time, re, pathlib
import duckdb

here = pathlib.Path(__file__).parent
mode, src = sys.argv[1], sys.argv[2]
srcs = src.split(",")
rel = f"read_parquet({srcs!r})" if len(srcs) > 1 else f"read_parquet('{src}')"
if src.startswith("r2://"):
    from cdsci.lake import lake_connect
    con = lake_connect(read_only=True)
else:
    con = duckdb.connect()
q = lambda s: "'" + s.replace("'", "''") + "'"
t = time.time()
if mode == "w1":
    pats = [l for l in (here / "w1_patterns.txt").read_text().splitlines() if l]
    cols = ",\n".join(
        f"sum(len(regexp_extract_all(text, {q(p)}))) as o{i}, count(*) filter (where regexp_matches(text, {q(p)})) as p{i}"
        for i, p in enumerate(pats))
    anyp = "|".join(f"(?:{p})" for p in pats)
    row = con.sql(f"select count(*) n, sum(strlen(text)) b, count(*) filter (where regexp_matches(text, {q(anyp)})) a, {cols} from {rel}").fetchone()
    print("pattern\toccurrences\tpassages")
    for i, p in enumerate(pats):
        print(f"{p}\t{row[3+2*i]}\t{row[4+2*i]}")
    print(f"ANY\t-\t{row[2]}")
elif mode in ("w2", "w2join"):
    names = [l for l in (here / "w2_dictionary.txt").read_text().splitlines() if l]
    con.sql("create temp table names(name varchar, lname varchar, pattern varchar)")
    con.executemany("insert into names values (?, ?, ?)", [[n, n.lower(), r"(?i)\b" + re.escape(n) + r"\b"] for n in names])
    alt = r"(?i)\b(?:" + "|".join(re.escape(n) for n in names) + r")\b"
    base = rel if mode == "w2join" else f"(select * from {rel} where regexp_matches(text, {q(alt)}))"
    # w2: one alternation regex prefilter, then cheap contains() before the per-name regex.
    # w2join: mine_mentions-style, every name's regex against every passage.
    cond = "regexp_matches(p.text, n.pattern)" if mode == "w2join" else "contains(lower(p.text), n.lname) and regexp_matches(p.text, n.pattern)"
    rows = con.sql(f"""select n.name, count(*) from {base} p join names n on {cond}
                       group by all""").fetchall()
    got = dict(rows)
    print("pattern\toccurrences\tpassages")
    for n in names:
        print(f"{n}\t-\t{got.get(n, 0)}")
    row = con.sql(f"select count(*), sum(strlen(text)), count(*) filter (where regexp_matches(text, {q(alt)})) from {rel}").fetchone() if mode == "w2" else None
    if row:
        print(f"ANY\t-\t{row[2]}")
elif mode == "w3":
    ph = sys.argv[3]
    print(con.sql(f"select count(*) from {rel} where contains(lower(text), {q(ph.lower())})").fetchone())
print(f"elapsed {time.time()-t:.2f}s", file=sys.stderr)
