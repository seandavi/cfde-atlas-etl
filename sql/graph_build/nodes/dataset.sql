-- Datasets papers mention (#86), every dataset-grade C2M2 collection, and the 4DN sets,
-- experiments and repository records the 4DN API names (#117).
WITH ids AS (
    SELECT identifier, resource, NULL AS name, 'dataset_mentions' AS source, fetched_at
    FROM pg.raw.dataset_mentions
    UNION ALL
    SELECT identifier, dcc, name, 'c2m2', fetched_at FROM c2m2_dataset
    UNION ALL
    SELECT identifier, resource, name, '4dn', fetched_at FROM fourdn_dataset
),
c2m2 AS (
    SELECT identifier, dcc_id, name FROM pg.analytics.c2m2_dataset_ids
    UNION ALL
    SELECT identifier, dcc_id, name FROM c2m2_dataset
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
