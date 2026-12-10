-- Asserted dataset -> grant routes (#117): the producer names the grant. Feeds the
-- dataset_funded_by edges and grant.cfde_data_producer. One row per (dataset, grant, source).
CREATE OR REPLACE TEMP TABLE dataset_grant AS
SELECT 'dataset:' || d.identifier AS src, 'grant:' || g.core AS dst,
       'cfde:c2m2:' || d.dcc AS primary_knowledge_source,
       max(greatest(d.fetched_at, g.fetched_at)) AS as_of,
       to_json({projects: list_sort(list(DISTINCT g.name))}) AS evidence
FROM c2m2_dataset d
JOIN pg.c2m2.collection_defined_by_project c
  ON c.collection_id_namespace = d.id_namespace AND c.collection_local_id = d.local_id
JOIN c2m2_project_grant g
  ON g.project_id_namespace = c.project_id_namespace AND g.project_local_id = c.project_local_id
GROUP BY ALL
UNION ALL
SELECT 'dataset:4dn:' || accession, 'grant:' || core_project(award.name), 'dcc_api:4dn',
       max(fetched_at), to_json({awards: list_sort(list(DISTINCT award.name))})
FROM fourdn_set
WHERE core_project(award.name) IS NOT NULL
GROUP BY ALL
UNION ALL
-- exRNA Atlas analyses (#118): the analysis record's grant ("Non-ERCC Funded Study" parses to none)
SELECT 'dataset:' || identifier, 'grant:' || core_project(award), 'dcc_api:exrna',
       max(fetched_at), to_json({awards: list_sort(list(DISTINCT award))})
FROM exrna_analysis
WHERE core_project(award) IS NOT NULL
GROUP BY ALL
UNION ALL
-- Metabolomics Workbench studies (#98): NIH awards in the mwTab PR:FUNDING_SOURCE
SELECT 'dataset:' || identifier, 'grant:' || core, 'dcc_api:metabolomics', as_of,
       to_json({awards: raw_grant_ids})
FROM mw_study_grants;
