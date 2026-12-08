from cdsci.lake import lake_connect
con = lake_connect(read_only=True)
files = [r[0] for r in con.sql("select data_file from ducklake_list_files('lake','passages', schema=>'pmc')").fetchall()]
sample = open('/data/davsean/tmp/pmcbench/files.txt').read().split()
con.sql(f"create temp table m as select file_name, total_uncompressed_size u, total_compressed_size c, num_values from parquet_metadata({files!r}) where path_in_schema='text'")
con.sql(f"select count(distinct file_name) files, sum(num_values) nrows, sum(u)/1e9 text_uncomp_gb, sum(c)/1e9 text_comp_gb, sum(num_values) filter (where file_name in {tuple(sample)!r}) sample_rows, sum(u) filter (where file_name in {tuple(sample)!r})/1e9 sample_u_gb from m").show()
