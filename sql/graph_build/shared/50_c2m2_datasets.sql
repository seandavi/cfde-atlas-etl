-- C2M2 (#117). c2m2_dataset: every dataset-grade C2M2 collection (plus exRNA projects and
-- Metabolomics Workbench studies, as in analytics.c2m2_dataset_ids), keyed like the
-- dataset_mentions identifiers, so the graph has a denominator of datasets that were never
-- mentioned. GlyGen, IDG, Kids First and HMP collections are per-protein, per-gene or
-- per-sample catalog rows, not datasets, and are left out.
CREATE OR REPLACE TEMP TABLE c2m2_dataset AS
WITH coll AS (
    SELECT *, replace(dcc_id, 'cfde_registry_dcc:', '') AS dcc
    FROM pg.c2m2.collection
    WHERE dcc_id NOT IN ('cfde_registry_dcc:glygen', 'cfde_registry_dcc:idg',
                         'cfde_registry_dcc:kidsfirst', 'cfde_registry_dcc:hmp')
),
ids AS (
    SELECT CASE
               WHEN regexp_matches(persistent_id, '(doi\.org/|^doi:)10\.', 'i')
                   THEN 'doi:' || lower(regexp_replace(persistent_id, '^(https?://(dx\.)?doi\.org/|doi:)', '', 'i'))
               WHEN dcc IN ('lincs', 'exrna') THEN dcc || ':' || local_id
               WHEN dcc = '4dn' THEN '4dn:' || NULLIF(regexp_extract(persistent_id, '4DN[A-Z]{2}[A-Z0-9]{7}'), '')
               WHEN dcc = 'gtex' THEN 'gtex:' || coalesce(persistent_id, local_id)
           END AS identifier,
           dcc_id, dcc, name, id_namespace, local_id, fetched_at
    FROM coll
    UNION ALL
    -- exRNA projects (studies) and MW studies (from file local_ids) have no collection row
    SELECT v.identifier, v.dcc_id, replace(v.dcc_id, 'cfde_registry_dcc:', ''), v.name,
           NULL, NULL, NULL
    FROM pg.analytics.c2m2_dataset_ids v
    WHERE v.kind IN ('project', 'study')
)
SELECT DISTINCT ON (identifier) *
FROM ids
WHERE identifier IS NOT NULL
ORDER BY identifier, id_namespace NULLS LAST, local_id;

-- c2m2_project_grant: the NIH core project a C2M2 project names. 4DN puts the award in
-- the project name ("1U01DK127422-01 - Andrew Belmont"), SPARC in the local id and the
-- RePORTER URL (PROJECTNUM=OT2OD024899). Other DCCs name no grant.
CREATE OR REPLACE TEMP TABLE c2m2_project_grant AS
SELECT * FROM (
    SELECT project_id_namespace, project_local_id, dcc_id, name, fetched_at,
           coalesce(core_project(project_local_id),
                    core_project(regexp_extract(name, '^\S+')),
                    core_project(NULLIF(regexp_extract(persistent_id, 'PROJECTNUM=(\w+)', 1), '')))
               AS core
    FROM pg.c2m2.project
)
WHERE core IS NOT NULL;
