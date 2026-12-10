-- PMC open-access full text names a CFDE program (#135, cdsci-lake lake.pmc.name_mention).
SELECT src, dst, sections, names,
       'cdsci:pmc_fulltext' AS primary_knowledge_source, 'prediction' AS knowledge_level,
       'text_mining_agent' AS agent_type, 'regex-v1' AS method, pmc_as_of() AS as_of,
       to_json({pmcid: pmcid, license: license, n_mentions: n_mentions, anchors: anchors}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM pmc_program_edges()
