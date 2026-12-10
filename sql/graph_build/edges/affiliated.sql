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
UNION ALL
-- dbGaP approved requesters (#115): the request lists the requester's institution; one row
-- per person and org (paper is null), evidence counts the requests behind it.
SELECT r.person, ao.org_node, NULL::VARCHAR, ao.country, 'ncbi:dbgap', 'prediction',
       'automated_agent', ao.method, max(r.as_of),
       to_json({requests: count(*), studies: list_sort(list(DISTINCT r.dataset))}),
       NULL::VARCHAR[]
FROM dbgap_requests r
JOIN affiliation_org ao USING (affiliation)
WHERE r.person IS NOT NULL
GROUP BY r.person, ao.org_node, ao.country, ao.method
