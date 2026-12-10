-- The resource follows from the identifier pattern that matched.
SELECT 'dataset:' || identifier AS src, 'resource:' || resource AS dst,
       'cfde-atlas:dataset_mentions' AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'automated_agent' AS agent_type,
       NULL::VARCHAR AS method,
       max(fetched_at) AS as_of, NULL::JSON AS evidence, NULL::VARCHAR[] AS derived_from
FROM pg.raw.dataset_mentions
GROUP BY ALL
