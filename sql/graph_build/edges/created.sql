-- DCC deposit records (#118): portal contributors, DataCite creators, exRNA PIs.
SELECT person AS src, dst, primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'manual_agent' AS agent_type,
       NULL::VARCHAR AS method, max(fetched_at) AS as_of,
       to_json(list_sort(list(DISTINCT ev))) AS evidence, NULL::VARCHAR[] AS derived_from
FROM dcc_creator
GROUP BY person, dst, primary_knowledge_source
