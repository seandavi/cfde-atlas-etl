SELECT 'pmid:' || citing_pmid AS src, 'pmid:' || cfde_pmid AS dst, 'icite' AS source,
       max(fetched_at) AS as_of
FROM pg.raw.icite_citations
GROUP BY ALL
