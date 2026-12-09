-- CoC Q2: is reuse by outsiders?
-- For each (reuse paper, dataset): "self" when an author of the reuse paper also
-- authored a deposit paper of the same dataset; "outside" when a deposit paper is
-- known and shares no author; "no_deposit_paper" when we never saw the deposit.
WITH reuse AS (
    SELECT * FROM GRAPH_TABLE (cfde
        MATCH (r:paper)-[m:mentions WHERE m.relation IN ('reuse', 'mixed')]->(d:dataset)
        COLUMNS (r.node_id AS paper, d.node_id AS dataset, d.resource AS resource)
    )
),
reuse_authors AS (
    SELECT * FROM GRAPH_TABLE (cfde
        MATCH (a:person)-[au:authored]->(r:paper)
              -[m:mentions WHERE m.relation IN ('reuse', 'mixed')]->(d:dataset)
        COLUMNS (a.node_id AS person, r.node_id AS paper, d.node_id AS dataset)
    )
),
deposit_authors AS (
    SELECT * FROM GRAPH_TABLE (cfde
        MATCH (a:person)-[au:authored]->(p:paper)
              -[m:mentions WHERE m.relation = 'deposit']->(d:dataset)
        COLUMNS (a.node_id AS person, p.node_id AS paper, d.node_id AS dataset)
    )
),
labelled AS (
    SELECT r.resource, r.paper, r.dataset,
           CASE
               WHEN EXISTS (SELECT 1 FROM reuse_authors ra JOIN deposit_authors da
                              ON da.person = ra.person AND da.dataset = ra.dataset
                            WHERE ra.paper = r.paper AND ra.dataset = r.dataset
                              AND da.paper <> r.paper) THEN 'self'
               WHEN EXISTS (SELECT 1 FROM deposit_authors da
                            WHERE da.dataset = r.dataset AND da.paper <> r.paper) THEN 'outside'
               ELSE 'no_deposit_paper'
           END AS who
    FROM reuse r
)
SELECT resource,
       count(DISTINCT paper)                                      AS reuse_papers,
       count(DISTINCT paper) FILTER (WHERE who = 'outside')          AS outside,
       count(DISTINCT paper) FILTER (WHERE who = 'self')             AS self,
       count(DISTINCT paper) FILTER (WHERE who = 'no_deposit_paper') AS no_deposit_paper
FROM labelled
GROUP BY resource
ORDER BY reuse_papers DESC;
