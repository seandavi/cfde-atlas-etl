-- The repo owner tagged the repo with the core project number (#131)
SELECT src, dst, 'github' AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'manual_agent' AS agent_type,
       'topic' AS method, github_as_of() AS as_of, to_json({topic: topic}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM software_grant
