-- PMC open-access full text names a CFDE program (#135, cdsci-lake lake.pmc.name_mention).
SELECT src, dst, sections, names,
       'cdsci:pmc_fulltext' AS primary_knowledge_source, 'prediction' AS knowledge_level,
       'text_mining_agent' AS agent_type, 'regex-v1' AS method, pmc_as_of() AS as_of,
       to_json({pmcid: pmcid, license: license, n_mentions: n_mentions, kinds: kinds,
                versions: versions,
                anchors: anchors}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM pmc_program_edges()
UNION ALL BY NAME
-- Reuse classifier (#136), as in mentions.sql.
SELECT r.* EXCLUDE (attribution_probability) FROM reuse_pred_edges('program') r
SEMI JOIN n_paper p ON p.node_id = r.src
SEMI JOIN n_resource d ON d.node_id = r.dst
