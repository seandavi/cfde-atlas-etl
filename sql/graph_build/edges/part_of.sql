-- 4DN (#117): an experiment is part of its experiment set (experiments_in_set), and a set
-- is part of the repository record its external_references name (GEO series, SRA, ENCODE).
SELECT src, dst,
       'dcc_api:4dn' AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'automated_agent' AS agent_type,
       NULL::VARCHAR AS method, max(fetched_at) AS as_of, to_json({field: field}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM (
    SELECT 'dataset:4dn:' || unnest(experiments_in_set).accession AS src,
           'dataset:4dn:' || accession AS dst, 'experiments_in_set' AS field, fetched_at
    FROM fourdn_set
    UNION ALL
    SELECT 'dataset:4dn:' || accession,
           'dataset:' || lower(split_part(r.ref, ':', 1)) || ':' || split_part(r.ref, ':', 2),
           'external_references', fetched_at
    FROM (SELECT accession, unnest(external_references) AS r, fetched_at FROM fourdn_set)
)
GROUP BY src, dst, field
UNION ALL BY NAME
-- Repository datasets (#114): GEO series and SRA studies -> their BioProject, SubSeries ->
-- SuperSeries, as the repository records them (omicidx), so one deposit seen under several
-- accessions counts once.
SELECT 'dataset:' || repo_ns_of(child) || ':' || child AS src,
       'dataset:' || repo_ns_of(parent) || ':' || parent AS dst,
       CASE WHEN child LIKE 'GSE%' THEN 'ncbi:geo' ELSE 'ncbi:sra' END AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'automated_agent' AS agent_type,
       NULL::VARCHAR AS method, repo_as_of() AS as_of,
       to_json({relation: relation, field: source}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM '{{staged:repo_datasets}}/part_of.parquet'
