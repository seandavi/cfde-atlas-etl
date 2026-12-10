-- CoC Q3: who deposits? Per resource, distinct last-author people, orgs and countries
-- among papers whose mention of a dataset reads as a deposit.
-- Relations come from ONE label method (graph_pgq `mentions`: --label-method, default the
-- reuse classifier clef-flash-v1, heuristic-v1 only where it has no row) plus asserted links.
SELECT resource,
       count(DISTINCT paper)   AS deposit_papers,
       count(DISTINCT person)  AS last_authors,
       count(DISTINCT org)     AS orgs,
       count(DISTINCT country) AS countries,
       round(count(DISTINCT paper) FILTER (WHERE country <> 'United States')
             / count(DISTINCT paper), 2) AS share_papers_non_us
FROM GRAPH_TABLE (cfde
    MATCH (a:person)-[au:authored WHERE au.is_last]->(p:paper)
          -[m:mentions WHERE m.relation IN ('deposit', 'mixed')]->(d:dataset)
          -[h:hosted_by]->(r:resource),
          (a:person)-[af:affiliated]->(o:org)
    COLUMNS (r.label AS resource, p.node_id AS paper, a.node_id AS person,
             af.paper AS af_paper, o.node_id AS org, af.country AS country)
)
WHERE af_paper = paper
GROUP BY resource
ORDER BY deposit_papers DESC;
