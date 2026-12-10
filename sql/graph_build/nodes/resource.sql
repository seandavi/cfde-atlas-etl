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
)
GROUP BY node_id
