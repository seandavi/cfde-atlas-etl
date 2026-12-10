SELECT COALESCE('pmid:' || pmid, 'epmc:PMC:' || pmcid) AS src,
       'dataset:' || identifier AS dst,
       relation, sections, 'dataset_mentions' AS source, method, fetched_at AS as_of
FROM pg.raw.dataset_mentions
QUALIFY row_number() OVER (PARTITION BY src, dst ORDER BY fetched_at DESC) = 1
