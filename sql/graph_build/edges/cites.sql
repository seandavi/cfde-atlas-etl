SELECT 'pmid:' || citing_pmid AS src, 'pmid:' || cfde_pmid AS dst,
       'nih:icite' AS primary_knowledge_source, 'knowledge_assertion' AS knowledge_level,
       'automated_agent' AS agent_type, NULL::VARCHAR AS method,
       max(fetched_at) AS as_of, NULL::JSON AS evidence, NULL::VARCHAR[] AS derived_from
FROM pg.raw.icite_citations
GROUP BY ALL
