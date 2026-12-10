-- DCC deposit records (#118): portal contributors, DataCite creators, exRNA PIs.
SELECT person AS src, dst, primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'manual_agent' AS agent_type,
       NULL::VARCHAR AS method, max(fetched_at) AS as_of,
       to_json(list_sort(list(DISTINCT ev))) AS evidence, NULL::VARCHAR[] AS derived_from
FROM dcc_creator
GROUP BY person, dst, primary_knowledge_source
UNION ALL BY NAME
-- SPARC dataset contributors on Pennsieve (#99), with their list position.
SELECT person AS src, 'dataset:' || identifier AS dst, 'dcc_api:sparc' AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'manual_agent' AS agent_type,
       NULL::VARCHAR AS method, max(as_of) AS as_of,
       to_json(list_sort(list(DISTINCT {name: name, position: position}))) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM sparc_contributors
GROUP BY person, identifier
