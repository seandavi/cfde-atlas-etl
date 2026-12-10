-- HuBMAP / SenNet provenance (#118): a dataset -> the dataset(s) it was made from
-- (immediate_ancestor_ids that are themselves published datasets; samples are skipped).
SELECT 'dataset:' || c.identifier AS src, 'dataset:' || a.identifier AS dst,
       'dcc_api:' || c.portal AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'automated_agent' AS agent_type,
       NULL::VARCHAR AS method, max(c.fetched_at) AS as_of,
       to_json({creation_action: any_value(c.creation_action)}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM (SELECT *, unnest(immediate_ancestor_ids) AS ancestor FROM portal_entity
      WHERE entity_type = 'Dataset') c
JOIN portal_entity a ON a.uuid = c.ancestor AND a.portal = c.portal AND a.entity_type = 'Dataset'
GROUP BY ALL
UNION ALL BY NAME
-- SPARC/Pennsieve (#99): externalPublications IsDerivedFrom, the depositor's statement that
-- the dataset reuses another.
SELECT 'dataset:' || src_identifier AS src, 'dataset:' || dst_identifier AS dst,
       'dcc_api:sparc' AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'manual_agent' AS agent_type,
       NULL::VARCHAR AS method, max(as_of) AS as_of,
       to_json({relationship_type: 'IsDerivedFrom'}) AS evidence, NULL::VARCHAR[] AS derived_from
FROM sparc_derived_from
GROUP BY ALL
