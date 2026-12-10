SELECT person AS src, paper AS dst,
       min(position) AS position,
       max(n_authors) AS n_authors,
       bool_or(position = n_authors) AS is_last,
       CASE WHEN source LIKE 'icite%' THEN 'nih:icite' ELSE source END
           AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'automated_agent' AS agent_type,
       NULL::VARCHAR AS method,
       max(fetched_at) AS as_of, NULL::JSON AS evidence, NULL::VARCHAR[] AS derived_from
FROM authorship
GROUP BY ALL
