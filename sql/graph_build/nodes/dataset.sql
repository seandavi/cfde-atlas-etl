-- Datasets papers mention (#86), every dataset-grade C2M2 collection, and the 4DN sets,
-- experiments and repository records the 4DN API names (#117), and CFDE programs'
-- repository datasets (#114).
WITH ids AS (
    SELECT identifier, resource, NULL AS name, 'dataset_mentions' AS source, fetched_at
    FROM pg.raw.dataset_mentions
    UNION ALL
    SELECT identifier, dcc, name, 'c2m2', fetched_at FROM c2m2_dataset
    UNION ALL
    SELECT identifier, resource, name, '4dn', fetched_at FROM fourdn_dataset
    UNION ALL
    -- repository datasets of CFDE programs (#114): dbGaP, GEO, BioProject, SRA study
    SELECT identifier, repo_ns(accession_type), title, 'repo_datasets', as_of FROM repo_datasets
    UNION ALL
    -- DCC deposit records (#118): HuBMAP / SenNet datasets and collections, exRNA analyses
    -- and studies, and the repository records they name
    SELECT identifier, resource, name, source, fetched_at FROM dcc_dataset
    UNION ALL
    -- DCC deposit records (#98, #99): every Metabolomics Workbench study and project, every
    -- SPARC dataset on Pennsieve and the datasets they derive from
    SELECT 'mw:' || study_id, 'metabolomics', summary.study_title, 'metabolomics_workbench', as_of
    FROM mw_studies
    UNION ALL
    SELECT 'mw:' || project_id, 'metabolomics', any_value(project_title), 'metabolomics_workbench',
           max(as_of)
    FROM mw_studies WHERE project_id IS NOT NULL GROUP BY project_id
    UNION ALL
    SELECT identifier, 'sparc', name, 'pennsieve', as_of FROM sparc_datasets
    UNION ALL
    SELECT dst_identifier, CASE WHEN dst_identifier LIKE 'doi:10.26275/%' THEN 'sparc' END, NULL,
           'pennsieve', as_of
    FROM sparc_derived_from
),
c2m2 AS (
    SELECT identifier, dcc_id, name FROM pg.analytics.c2m2_dataset_ids
    UNION ALL
    SELECT identifier, dcc_id, name FROM c2m2_dataset
    UNION ALL
    -- repository accessions a DCC lists in C2M2 (seed route r1_c2m2, #114)
    SELECT DISTINCT d.identifier, 'cfde_registry_dcc:' || s.slug, NULL
    FROM repo_seed s JOIN repo_datasets d USING (node_id) WHERE s.route = 'r1_c2m2'
)
SELECT 'dataset:' || i.identifier AS node_id,
       COALESCE(max(c.name), max(i.name), i.identifier) AS label,
       i.identifier,
       min(i.resource) AS resource,
       bool_or(c.dcc_id IS NOT NULL) AS in_c2m2,
       max(c.dcc_id) AS c2m2_dcc_id,
       list_sort(list_distinct(list(i.source) || CASE WHEN bool_or(c.dcc_id IS NOT NULL)
                                                      THEN ['c2m2'] ELSE [] END)) AS source,
       max(i.fetched_at) AS as_of
FROM ids i
LEFT JOIN c2m2 c ON c.identifier = i.identifier
GROUP BY i.identifier
