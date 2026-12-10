SELECT person_key(pi ->> 'last_name', pi ->> 'first_name') AS src,
       'grant:' || core_project_number AS dst,
       pi ->> 'profile_id' AS nih_profile_id,
       'nih:reporter' AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'automated_agent' AS agent_type,
       NULL::VARCHAR AS method,
       max(fetched_at) AS as_of, NULL::JSON AS evidence, NULL::VARCHAR[] AS derived_from
FROM (SELECT core_project_number, fetched_at,
             unnest(CAST(rec -> 'principal_investigators' AS JSON[])) AS pi
      FROM grant_details)
WHERE person_key(pi ->> 'last_name', pi ->> 'first_name') IS NOT NULL
GROUP BY ALL
