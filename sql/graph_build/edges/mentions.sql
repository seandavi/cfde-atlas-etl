SELECT COALESCE('pmid:' || pmid, 'epmc:PMC:' || pmcid) AS src,
       'dataset:' || identifier AS dst,
       relation, sections,
       'cfde-atlas:dataset_mentions' AS primary_knowledge_source,
       'prediction' AS knowledge_level, 'text_mining_agent' AS agent_type, method,
       fetched_at AS as_of,
       to_json({pmcid: pmcid, raw_match: raw_match, pattern_id: pattern_id,
                sentence: sentence}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM pg.raw.dataset_mentions
QUALIFY row_number() OVER (PARTITION BY src, dst ORDER BY fetched_at DESC) = 1
UNION ALL
-- 4DN's own publication links (#117): produced_in_pub is the deposit paper; a paper that
-- lists the set in publications_of_set without producing it reuses it.
SELECT paper, 'dataset:4dn:' || accession,
       CASE WHEN produced THEN 'deposit' ELSE 'reuse' END, NULL::VARCHAR[],
       'dcc_api:4dn', 'knowledge_assertion', 'manual_agent', NULL::VARCHAR,
       fetched_at,
       to_json({field: CASE WHEN produced THEN 'produced_in_pub' ELSE 'publications_of_set' END,
                id: id}),
       NULL::VARCHAR[]
FROM fourdn_paper
WHERE paper IS NOT NULL
