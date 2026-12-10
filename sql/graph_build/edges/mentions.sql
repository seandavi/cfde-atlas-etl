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
