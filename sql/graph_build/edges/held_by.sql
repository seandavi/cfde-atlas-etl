-- RePORTER states the awardee org; the org node is a match (ROR or the heuristic).
SELECT 'grant:' || d.core_project_number AS src, ao.org_node AS dst, ao.country,
       'nih:reporter' AS primary_knowledge_source,
       'prediction' AS knowledge_level, 'automated_agent' AS agent_type, ao.method,
       max(d.fetched_at) AS as_of, NULL::JSON AS evidence, NULL::VARCHAR[] AS derived_from
FROM grant_details d
JOIN affiliation_org ao ON ao.affiliation = reporter_org_affiliation(d.rec -> 'organization')
GROUP BY ALL
