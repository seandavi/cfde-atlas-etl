-- Program / center -> grant from the registry (#130, cfde_programs.yaml): role in evidence.
SELECT src, dst, 'cfde-atlas:program_registry' AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'manual_agent' AS agent_type,
       NULL::VARCHAR AS method, registry_as_of() AS as_of, to_json({role: role}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM registry_grant
