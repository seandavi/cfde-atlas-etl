-- The resource follows from the identifier pattern that matched.
SELECT 'dataset:' || identifier AS src, 'resource:' || resource AS dst,
       'cfde-atlas:dataset_mentions' AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'automated_agent' AS agent_type,
       NULL::VARCHAR AS method,
       max(fetched_at) AS as_of, NULL::JSON AS evidence, NULL::VARCHAR[] AS derived_from
FROM pg.raw.dataset_mentions
GROUP BY ALL
UNION ALL BY NAME
-- Repository datasets: the repository follows from the accession (#114).
SELECT node_id AS src, 'resource:' || repo_ns(accession_type) AS dst,
       'cfde-atlas:repo_datasets' AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'automated_agent' AS agent_type,
       NULL::VARCHAR AS method, as_of, NULL::JSON AS evidence, NULL::VARCHAR[] AS derived_from
FROM repo_datasets
UNION ALL BY NAME
-- Metabolomics Workbench studies and projects, SPARC datasets: the DCC's own records (#98, #99).
SELECT 'dataset:' || identifier AS src, 'resource:' || resource AS dst, primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'automated_agent' AS agent_type,
       NULL::VARCHAR AS method, max(as_of) AS as_of, NULL::JSON AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM (SELECT 'mw:' || study_id AS identifier, 'metabolomics' AS resource,
             'dcc_api:metabolomics' AS primary_knowledge_source, as_of FROM mw_studies
      UNION ALL
      SELECT 'mw:' || project_id, 'metabolomics', 'dcc_api:metabolomics', as_of
      FROM mw_studies WHERE project_id IS NOT NULL
      UNION ALL
      SELECT identifier, 'sparc', 'dcc_api:sparc', as_of FROM sparc_datasets)
GROUP BY ALL
