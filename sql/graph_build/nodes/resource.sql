SELECT 'resource:' || resource AS node_id, resource AS label, ['dataset_mentions'] AS source,
       max(fetched_at) AS as_of
FROM pg.raw.dataset_mentions
GROUP BY resource
