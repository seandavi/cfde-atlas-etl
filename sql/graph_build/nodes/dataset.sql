SELECT 'dataset:' || m.identifier AS node_id,
       COALESCE(max(c.name), m.identifier) AS label,
       m.identifier,
       min(m.resource) AS resource,
       bool_or(c.dcc_id IS NOT NULL) AS in_c2m2,
       max(c.dcc_id) AS c2m2_dcc_id,
       CASE WHEN bool_or(c.dcc_id IS NOT NULL) THEN ['c2m2', 'dataset_mentions']
            ELSE ['dataset_mentions'] END AS source,
       max(m.fetched_at) AS as_of
FROM pg.raw.dataset_mentions m
LEFT JOIN pg.analytics.c2m2_dataset_ids c ON c.identifier = m.identifier
GROUP BY m.identifier
