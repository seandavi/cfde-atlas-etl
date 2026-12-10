-- Repository datasets -> the CFDE program (resource:<slug>) they belong to, one row per
-- seed route (docs/reuse/cfde-dataset-inventory.md): r1_c2m2 the DCC lists it in C2M2;
-- r2_link the repository links it to a program-funded paper; r3_grant a program grant
-- number in the record's text; r4_dbgap_name the dbGaP study is named for the program.
SELECT node_id AS src, 'resource:' || slug AS dst,
       CASE route WHEN 'r1_c2m2' THEN 'cfde:c2m2:' || slug ELSE 'cfde-atlas:repo_datasets' END
           AS primary_knowledge_source,
       CASE route WHEN 'r1_c2m2' THEN 'knowledge_assertion' ELSE 'prediction' END AS knowledge_level,
       CASE route WHEN 'r3_grant' THEN 'text_mining_agent' ELSE 'automated_agent' END AS agent_type,
       route AS method, repo_as_of() AS as_of,
       to_json({program: program, evidence: list_sort(list(DISTINCT evidence))}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM repo_seed
GROUP BY node_id, slug, program, route
