-- dbGaP approved requesters (#115): a person requested access to a dbGaP study, one row per
-- published request (status approved | closed | expired | rejected; filter as needed).
SELECT person AS src, dataset AS dst, project AS project_title, approval_date,
       any_value(status) AS request_status, any_value(affiliation) AS organization,
       any_value(version) AS dbgap_version,
       'ncbi:dbgap' AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'manual_agent' AS agent_type,
       NULL::VARCHAR AS method, max(as_of) AS as_of,
       to_json({requester: any_value(requester),
                public_research_use: any_value(public_rus),
                technical_research_use: any_value(technical_rus)}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM dbgap_requests
WHERE person IS NOT NULL
GROUP BY ALL
