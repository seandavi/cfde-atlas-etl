"""Match seeds against the DataCite/MDC Data Citation Corpus v4.1 (CC0).

  uv run --with duckdb python mdc_route.py [outdir] [corpus.parquet]

Writes <outdir>/mdc_matches.parquet: program, accession, accession_type, tier,
pub_doi (lower, no https://doi.org/), mdc_source (eupmc|czi|datacite|...),
mdc_repository. Local file only; no lake access. DOI->PMID mapping happens in
mentions.py.
"""

import sys

import duckdb

OUT = sys.argv[1] if len(sys.argv) > 1 else "/data/davsean/tmp/reuse"
MDC = sys.argv[2] if len(sys.argv) > 2 else "/data/davsean/data/data-citation-corpus/v4.1/data_citation_corpus_v4.1.parquet"
con = duckdb.connect()
con.sql(f"""create temp table seed as
  select program, accession, accession_type, min(tier) tier
  from '{OUT}/cfde_dataset_seed.parquet' where not excluded group by all""")
# Normalize corpus dataset ids to the seed's form: DOIs lower-case without
# resolver, dbGaP phs without version, everything else upper-case.
con.sql(f"""create temp table mdc as
  select
    case when regexp_matches(d, '^10\\.') then lower(d)
         when regexp_matches(d, '(?i)^phs\\d{{6}}') then lower(regexp_extract(d, '(?i)phs\\d{{6}}'))
         else upper(d) end acc,
    lower(regexp_replace(trim(publication), '(?i)^https?://(dx\\.)?doi\\.org/', '')) pub_doi,
    source mdc_source, repository mdc_repository
  from (select regexp_replace(trim(dataset), '(?i)^(https?://(dx\\.)?doi\\.org/|doi:)', '') d, publication, source, repository
        from '{MDC}')""")
con.sql(f"""COPY (
  select distinct s.program, s.accession, s.accession_type, s.tier, m.pub_doi, m.mdc_source, m.mdc_repository
  from seed s join mdc m on m.acc = s.accession
  where m.pub_doi is not null and m.pub_doi <> ''
) TO '{OUT}/mdc_matches.parquet' (FORMAT parquet)""")
print(con.sql(f"""select tier, mdc_source, count(*) n, count(distinct pub_doi) pubs, count(distinct accession) accs
  from '{OUT}/mdc_matches.parquet' group by all order by 1, 2""").fetchall())
