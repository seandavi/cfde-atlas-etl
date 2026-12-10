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
UNION ALL BY NAME
-- DCC deposit records (#118): a HuBMAP / SenNet dataset -> the collection listing it, a
-- HuBMAP dataset -> the dbGaP study holding its sequence data; an exRNA analysis -> its
-- study and the GEO / dbGaP / BioProject / SRA records it names.
SELECT src, dst, 'dcc_api:' || portal AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'automated_agent' AS agent_type,
       NULL::VARCHAR AS method, max(fetched_at) AS as_of,
       to_json({field: field, sra_experiment: max(sra)}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM (
    SELECT 'dataset:' || d.identifier AS src, 'dataset:' || c.identifier AS dst, c.portal,
           'datasets' AS field, NULL AS sra, c.fetched_at
    FROM (SELECT *, unnest(datasets).uuid AS member FROM portal_entity
          WHERE entity_type = 'Collection') c
    JOIN portal_entity d ON d.uuid = c.member AND d.portal = c.portal
    UNION ALL
    SELECT 'dataset:' || identifier, 'dataset:dbgap:' || regexp_extract(dbgap_study_url, 'phs\d{6}'),
           portal, 'dbgap_study_url', regexp_extract(dbgap_sra_experiment_url, '[SDE]RX\d+'),
           fetched_at
    FROM portal_entity WHERE regexp_extract(dbgap_study_url, 'phs\d{6}') <> ''
    UNION ALL
    SELECT 'dataset:' || identifier, 'dataset:' || study, 'exrna', 'StudyID', NULL, fetched_at
    FROM exrna_analysis
    UNION ALL
    SELECT 'dataset:' || identifier, 'dataset:' || repo_ns_of(a) || ':' || a, 'exrna',
           'ExtDBRefs', NULL, fetched_at
    FROM (SELECT *, unnest(accessions) AS a FROM exrna_analysis)
)
GROUP BY src, dst, portal, field
UNION ALL BY NAME
-- Metabolomics Workbench (#98): a study is part of its project (mwTab PROJECT_ID).
SELECT 'dataset:mw:' || study_id AS src, 'dataset:mw:' || project_id AS dst,
       'dcc_api:metabolomics' AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'automated_agent' AS agent_type,
       NULL::VARCHAR AS method, as_of, to_json({field: 'PROJECT_ID'}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM mw_studies
WHERE project_id IS NOT NULL
