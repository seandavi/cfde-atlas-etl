-- Asserted: the DCC lists the repo as a code asset in the CFDE Workbench registry (#131)
SELECT src, dst, 'cfde:drc' AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'manual_agent' AS agent_type,
       NULL::VARCHAR AS method, github_as_of() AS as_of,
       to_json({asset_urls: asset_urls, asset_types: asset_types, dcc_approved: dcc_approved,
                drc_approved: drc_approved}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM software_drc
UNION ALL
-- Derived: the repo's grant (software_funded_by) is a program or center grant (resource_funded_by)
SELECT s.src, r.src AS dst, 'cfde-atlas:inferred' AS primary_knowledge_source,
       'logical_entailment' AS knowledge_level, 'automated_agent' AS agent_type,
       'program_grant-v1' AS method, greatest(max(s.as_of), max(r.as_of)) AS as_of,
       to_json({grants: list_sort(list(DISTINCT s.dst)),
                roles: list_sort(list(DISTINCT r.evidence ->> 'role'))}) AS evidence,
       list_sort(list_distinct(flatten([list(s.edge_id), list(r.edge_id)]))) AS derived_from
FROM e_software_funded_by s
JOIN e_resource_funded_by r ON r.dst = s.dst
GROUP BY s.src, r.src
