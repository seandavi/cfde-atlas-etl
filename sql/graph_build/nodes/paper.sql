WITH src AS (
    SELECT 'pmid:' || pmid AS node_id, title, year AS pub_year, TRUE AS cfde_awardee,
           'reporter' AS source, data_refreshed_at AS as_of
    FROM pg.analytics.publications
    UNION ALL
    SELECT 'pmid:' || pmid, source ->> 'title', (source ->> 'year')::INT, FALSE, 'icite_citing',
           fetched_at
    FROM pg.raw.icite_citing_pubs
    UNION ALL
    SELECT epmc_paper_id(pmid, source, epmc_id), title, pub_year, FALSE, 'epmc', fetched_at
    FROM pg.raw.epmc_papers
    UNION ALL
    SELECT 'pmid:' || pmid, title, pub_year, FALSE, 'pubsearch', NULL
    FROM pg.analytics.pubsearch_current WHERE pmid IS NOT NULL
    UNION ALL
    -- 4DN experiment-set publications (#117); DOI-only ones are already epmc papers or dropped
    SELECT paper, NULL, NULL, FALSE, '4dn', fetched_at FROM fourdn_paper WHERE paper IS NOT NULL
    UNION ALL
    -- papers linked to repository datasets (iCite metadata, #114)
    SELECT 'pmid:' || pmid, title, year, FALSE, 'repo_datasets', repo_as_of()
    FROM '{{staged:repo_datasets}}/papers.parquet'
    UNION ALL
    -- exRNA Atlas analysis references (#118)
    SELECT 'pmid:' || unnest(pmids), NULL, NULL, FALSE, 'exrna', fetched_at FROM exrna_analysis
    UNION ALL
    -- deposit papers named by Metabolomics Workbench and SPARC/Pennsieve records (#98, #99)
    SELECT paper_id, title, pub_year, FALSE,
           CASE pks WHEN 'dcc_api:sparc' THEN 'pennsieve' ELSE 'metabolomics_workbench' END, as_of
    FROM deposit_records
    UNION ALL
    -- portal-curated publication lists (#116)
    SELECT paper_id, title, pub_year, FALSE, source, fetched_at FROM portal_uses
    UNION ALL
    -- PMC open-access papers whose full text names a CFDE dataset or program (#135)
    SELECT paper_id, title, year, FALSE, 'pmc_fulltext', pmc_as_of()
    FROM pmc_papers
    WHERE paper_id IN (SELECT src FROM pmc_dataset_edges() UNION SELECT src FROM pmc_program_edges())
)
SELECT node_id,
       first(title ORDER BY title IS NULL, title) AS label,
       max(pub_year) AS pub_year,
       bool_or(cfde_awardee) AS cfde_awardee,
       list_sort(list_distinct(list(source))) AS source,
       max(as_of) AS as_of
FROM src
GROUP BY node_id
