-- description: Repository accession and dataset-DOI-prefix mentions in PMC OA full text, one row per (passage, accession). Draft for cdsci-lake transform/models/pmc/ (CFDE reuse, docs/reuse/text-engine-benchmark.md in cfde-atlas-etl).
-- license: see lake.pmc.documents.license (per-article OA license)
-- column pmcid: PMC article id
-- column passage_index: passage key within the article; join to lake.pmc.passages for text
-- column section_type: BioC section of the passage (METHODS, REF, TABLE, ...)
-- column accession_type: pattern family (geo_series, sra, dbgap_study, hubmap_dataset, doi_prefix_*, ...)
-- column accession: the matched string
-- column n_matches: occurrences of this accession in the passage
-- Patterns are the benchmark battery with a leading \b (no trailing \b on the DOI prefixes, they end in '/').
-- [0-9] not \d: RE2 \d is ASCII, Rust's is Unicode; keep engines comparable.
WITH patterns(accession_type, pattern) AS (VALUES
    ('geo_series',        '\bGSE[0-9]+'),
    ('geo_sample',        '\bGSM[0-9]+'),
    ('dbgap_study',       '\bphs[0-9]{6}'),
    ('sra',               '\bSR[RPXS][0-9]+'),
    ('bioproject',        '\bPRJNA[0-9]+'),
    ('biosample',         '\bSAMN[0-9]+'),
    ('hubmap_dataset',    '\bHBM[0-9]{3}\.[A-Z]{4}\.[0-9]{3}'),
    ('sennet_dataset',    '\bSNT[0-9]{3}\.[A-Z]{4}\.[0-9]{3}'),
    ('mw_study',          '\bST[0-9]{6}'),
    ('mw_project',        '\bPR[0-9]{6}'),
    ('4dn_accession',     '\b4DN[A-Z]{2}[A-Z0-9]{7}'),
    ('lincs_dataset',     '\bLDG-[0-9]+'),
    ('doi_prefix_hubmap', '\b10\.35079/[^\s;,)]+'),
    ('doi_prefix_sennet', '\b10\.60586/[^\s;,)]+'),
    ('doi_prefix_pennsieve', '\b10\.26275/[^\s;,)]+'),
    ('doi_prefix_mw',     '\b10\.21228/[^\s;,)]+')
),
-- Prefilter with a LITERAL alternation of the patterns above (a column pattern is compiled per row,
-- ~35x slower over the whole corpus, measured); per-pattern extraction only runs on the ~0.1% candidates.
cand AS (
    SELECT DISTINCT pmcid, passage_index, section_type, text
    FROM lake.pmc.passages
    WHERE regexp_matches(text, '\bGSE[0-9]+|\bGSM[0-9]+|\bphs[0-9]{6}|\bSR[RPXS][0-9]+|\bPRJNA[0-9]+|\bSAMN[0-9]+|\bHBM[0-9]{3}\.[A-Z]{4}\.[0-9]{3}|\bSNT[0-9]{3}\.[A-Z]{4}\.[0-9]{3}|\bST[0-9]{6}|\bPR[0-9]{6}|\b4DN[A-Z]{2}[A-Z0-9]{7}|\bLDG-[0-9]+|\b10\.35079/[^\s;,)]+|\b10\.60586/[^\s;,)]+|\b10\.26275/[^\s;,)]+|\b10\.21228/[^\s;,)]+')
)
-- DISTINCT + min(section_type): lake.pmc.passages has duplicate (pmcid, passage_index) rows.
SELECT pmcid, passage_index, min(section_type) AS section_type, accession_type, accession, max(n) AS n_matches
FROM (
    SELECT c.pmcid, c.passage_index, c.section_type, t.accession_type,
           rtrim(m.m, '.') AS accession, count(*) AS n
    FROM cand c, patterns t, unnest(regexp_extract_all(c.text, t.pattern)) AS m(m)
    GROUP BY ALL
)
GROUP BY pmcid, passage_index, accession_type, accession
