SELECT 'dataset:' || identifier AS src, 'resource:' || resource AS dst, 'dataset_mentions' AS source,
       max(fetched_at) AS as_of
FROM pg.raw.dataset_mentions
GROUP BY ALL
