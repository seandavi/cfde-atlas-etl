-- The source states the affiliation string; the org it resolves to is a match (ROR or
-- the heuristic), so the edge is a prediction.
SELECT au.person AS src, ao.org_node AS dst, au.paper, ao.country,
       CASE WHEN au.source LIKE 'icite%' THEN 'nih:icite' ELSE au.source END
           AS primary_knowledge_source,
       'prediction' AS knowledge_level, 'automated_agent' AS agent_type, ao.method,
       max(au.fetched_at) AS as_of, NULL::JSON AS evidence, NULL::VARCHAR[] AS derived_from
FROM authorship au
JOIN affiliation_org ao ON ao.affiliation = au.affiliation
GROUP BY ALL
