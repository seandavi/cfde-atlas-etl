WITH n AS (
SELECT node_id, first(label ORDER BY label) AS label, list_sort(list_distinct(flatten(list(source)))) AS source,
       max(as_of) AS as_of
FROM (
    SELECT 'resource:' || resource AS node_id, resource AS label, ['dataset_mentions'] AS source,
           max(fetched_at) AS as_of
    FROM pg.raw.dataset_mentions
    GROUP BY resource
    UNION ALL
    -- Repositories and CFDE programs of the repository datasets (#114)
    SELECT 'resource:' || r, l, ['repo_datasets'], repo_as_of()
    FROM (VALUES ('dbgap', 'dbGaP'), ('geo', 'GEO'), ('bioproject', 'BioProject'), ('sra', 'SRA')) t(r, l)
    UNION ALL
    SELECT 'resource:' || slug, slug, ['repo_datasets'], repo_as_of()
    FROM '{{staged:repo_datasets}}/programs.parquet'
    UNION ALL
    -- programs named by portal-curated publication lists (#116)
    SELECT 'resource:' || resource, resource, list(DISTINCT source), max(fetched_at)
    FROM portal_uses GROUP BY resource
    UNION ALL
    -- the program and center registry (#130)
    SELECT node_id, label, ['cfde_programs'], registry_as_of() FROM registry_resource
    UNION ALL
    -- programs PMC full text names (#135)
    SELECT DISTINCT dst, replace(dst, 'resource:', ''), ['pmc_fulltext'], pmc_as_of()
    FROM pmc_program_edges()
)
GROUP BY node_id
)
-- the registry's name and attributes win over the slug labels of the other sources (#130)
SELECT n.node_id, coalesce(r.label, n.label) AS label,
       coalesce(r.resource_type,
                CASE WHEN n.node_id IN ('resource:dbgap', 'resource:geo', 'resource:bioproject',
                                        'resource:sra') THEN 'repository' END) AS resource_type,
       r.program, r.homepage, r.drc_asset_types, r.drc_assets, r.archived,
       r.last_cf_support_fy, r.data_type, n.source, n.as_of
FROM n LEFT JOIN registry_resource r USING (node_id)
