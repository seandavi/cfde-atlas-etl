"""Copy a sample of lake.pmc.passages data files to local zstd parquet + TSV text shards.

Run from ~/Documents/git/cdsci-lake:
  CU_OPENALEX_LAKE_BACKEND=postgres uv run python <this> /data/davsean/tmp/pmcbench 10
"""
import sys, time, pathlib
from cdsci.lake import lake_connect

out, n = pathlib.Path(sys.argv[1]), int(sys.argv[2])
(out / "parquet").mkdir(parents=True, exist_ok=True)
(out / "tsv").mkdir(parents=True, exist_ok=True)
con = lake_connect(read_only=True)
files = [r[0] for r in con.sql(
    "select data_file from ducklake_list_files('lake','passages', schema=>'pmc') order by data_file").fetchall()]
step = len(files) // n
pick = files[::step][:n]
(out / "files.txt").write_text("\n".join(pick) + "\n")
for i, f in enumerate(pick):
    t = time.time()
    pq = out / "parquet" / f"part{i:02d}.parquet"
    con.sql(f"""copy (select pmcid, passage_index, section_type, text from read_parquet('{f}'))
                to '{pq}' (format parquet, compression zstd, row_group_size 122880)""")
    # TSV text shard: one passage per line; tabs/newlines/CRs -> space (search copy only;
    # parquet keeps the original text). Keeps word boundaries intact for -w / \b matching.
    con.sql(f"""copy (select pmcid, passage_index, section_type, regexp_replace(text, '[\t\n\r]', ' ', 'g')
                from read_parquet('{pq}'))
                to '{out}/tsv/part{i:02d}.tsv' (format csv, delimiter '\t', header false, quote '', escape '')""")
    print(f"{i} {f.rsplit('/',1)[1]} {time.time()-t:.1f}s", flush=True)
