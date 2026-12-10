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
UNION ALL BY NAME
-- Repository datasets (#114), one row per route. Europe PMC annotations and the Data
-- Citation Corpus (method = its source: eupmc text mining, czi model) say the paper names
-- the accession; the repository's own paper links (omicidx publication_accession_linkage)
-- are deposit evidence.
SELECT src, dst,
       CASE route WHEN 'repo_link' THEN 'deposit' END AS relation, NULL::VARCHAR[] AS sections,
       CASE route WHEN 'epmc' THEN 'epmc' WHEN 'mdc' THEN 'datacite:mdc'
                  ELSE 'ncbi:' || CASE any_value(detail) WHEN 'geo_series' THEN 'geo'
                                      WHEN 'sra_study' THEN 'sra' ELSE 'bioproject' END END
           AS primary_knowledge_source,
       CASE WHEN route = 'repo_link' THEN 'knowledge_assertion' ELSE 'prediction' END AS knowledge_level,
       CASE WHEN route = 'repo_link' THEN 'manual_agent'
            WHEN route = 'mdc' AND method = 'czi' THEN 'computational_model'
            ELSE 'text_mining_agent' END AS agent_type,
       method, repo_as_of() AS as_of,
       to_json({pmcid: max(pmcid), route: route, detail: list_sort(list(DISTINCT detail))}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM (SELECT *, CASE route WHEN 'mdc' THEN detail END AS method FROM repo_links)
GROUP BY src, dst, route, method
UNION ALL BY NAME
-- exRNA Atlas (#118): the analysis's Reference is its deposit paper.
SELECT 'pmid:' || unnest(pmids) AS src, 'dataset:' || identifier AS dst,
       'deposit' AS relation, NULL::VARCHAR[] AS sections,
       'dcc_api:exrna' AS primary_knowledge_source, 'knowledge_assertion' AS knowledge_level,
       'manual_agent' AS agent_type, NULL::VARCHAR AS method, fetched_at AS as_of,
       to_json({field: 'Reference'}) AS evidence, NULL::VARCHAR[] AS derived_from
FROM exrna_analysis
UNION ALL BY NAME
-- Metabolomics Workbench and SPARC/Pennsieve (#98, #99): the DCC's record names the deposit
-- paper (mwTab PR:/ST:PUBLICATIONS; externalPublications IsDescribedBy). One row per (paper,
-- dataset, source); a record giving the PMID wins over a DOI or PMCID Europe PMC resolved.
SELECT paper_id AS src, 'dataset:' || identifier AS dst, 'deposit' AS relation,
       NULL::VARCHAR[] AS sections, pks AS primary_knowledge_source,
       'knowledge_assertion' AS knowledge_level, 'manual_agent' AS agent_type,
       CASE WHEN bool_or(method IS NULL) THEN NULL ELSE min(method) END AS method,
       max(as_of) AS as_of,
       to_json({ids: list_sort(list(DISTINCT id_type || ':' || id))}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM deposit_records
GROUP BY paper_id, identifier, pks
UNION ALL BY NAME
-- PMC open-access full text (#135, cdsci-lake lake.pmc.accession_mention): the identifier is in
-- the text. Evidence: W3C anchors, text only where the license allows (shared/53_pmc_fulltext.sql).
SELECT src, dst, NULL AS relation, sections,
       'cdsci:pmc_fulltext' AS primary_knowledge_source, 'prediction' AS knowledge_level,
       'text_mining_agent' AS agent_type, 'regex-v1' AS method, pmc_as_of() AS as_of,
       to_json({pmcid: pmcid, license: license, n_mentions: n_mentions, anchors: anchors}) AS evidence,
       NULL::VARCHAR[] AS derived_from
FROM pmc_dataset_edges()
UNION ALL BY NAME
-- Reuse classifier (#136): its reading of the sentences above, no text (shared/55_reuse_classifier.sql).
-- Only pairs whose ends are still nodes (the staged run may predate this build).
SELECT r.* FROM reuse_pred_edges('dataset') r
SEMI JOIN n_paper p ON p.node_id = r.src
SEMI JOIN n_dataset d ON d.node_id = r.dst
