-- graph.v_funded_by, one row per (paper, grant, source); grant_ids: the raw Europe PMC
-- grant ids behind an epmc row (evidence), null for RePORTER.
CREATE OR REPLACE TEMP TABLE funded_by AS
SELECT 'pmid:' || pmid AS src, 'grant:' || core_project_number AS dst, 'reporter' AS source,
       max(fetched_at) AS as_of, NULL::VARCHAR[] AS grant_ids
FROM pg.raw.reporter_publications WHERE core_project_number IS NOT NULL GROUP BY ALL
UNION ALL
SELECT 'pmid:' || citing_pmid, 'grant:' || core_project_number, 'reporter_citing', max(fetched_at),
       NULL
FROM pg.raw.reporter_citing_publications WHERE core_project_number IS NOT NULL GROUP BY ALL
UNION ALL
SELECT paper, 'grant:' || core_project(g ->> 'grantId'), 'epmc', max(fetched_at),
       list_sort(list(DISTINCT g ->> 'grantId'))
FROM (
    SELECT epmc_paper_id(pmid, source, epmc_id) AS paper, fetched_at,
           unnest(CAST(record -> 'grantsList' -> 'grant' AS JSON[])) AS g
    FROM pg.raw.epmc_papers
)
WHERE core_project(g ->> 'grantId') IS NOT NULL
GROUP BY 1, 2;
