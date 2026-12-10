-- Asserted (#117): the producer names the grant (C2M2 projects, the 4DN API).
SELECT src, dst, primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'automated_agent' AS agent_type,
       NULL::VARCHAR AS method, as_of, evidence, NULL::VARCHAR[] AS derived_from
FROM dataset_grant
UNION ALL
-- Derived: dataset -> grant when a paper that deposits the dataset (mentions, relation
-- deposit, from asserted links and ONE label method: labeled_mentions(), #136) acknowledges
-- the grant (funded_by, any source). One row per (dataset, grant);
-- derived_from lists every supporting mentions and funded_by edge_id.
SELECT m.dst AS src, f.dst,
       'cfde-atlas:inferred' AS primary_knowledge_source,
       'logical_entailment' AS knowledge_level, 'automated_agent' AS agent_type,
       'deposit_paper-v1' AS method,
       greatest(max(m.as_of), max(f.as_of)) AS as_of,
       to_json({path: 'mentions[deposit]->funded_by', papers: list_sort(list(DISTINCT m.src))})
           AS evidence,
       list_sort(list_distinct(flatten([list(m.edge_id), list(f.edge_id)]))) AS derived_from
FROM labeled_mentions() m
JOIN e_funded_by f ON f.src = m.src
WHERE m.relation = 'deposit'
GROUP BY m.dst, f.dst
