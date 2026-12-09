-- CoC Q2: is reuse by outsiders?
-- For each (reuse paper, dataset): "self" when an author of the reuse paper also
-- authored a deposit paper of the same dataset; "outside" when a deposit paper is
-- known and shares no author; "no_deposit_paper" when we never saw the deposit.
-- Each GRAPH_TABLE goes into its own temp table: duckpgq 1.3 hits an internal
-- assertion when one statement holds several GRAPH_TABLE CTEs.
CREATE OR REPLACE TEMP TABLE reuse AS
SELECT * FROM GRAPH_TABLE (cfde
    MATCH (r:paper)-[m:mentions WHERE m.relation IN ('reuse', 'mixed')]->(d:dataset)
    COLUMNS (r.node_id AS paper, d.node_id AS dataset, d.resource AS resource)
);
CREATE OR REPLACE TEMP TABLE reuse_authors AS
SELECT * FROM GRAPH_TABLE (cfde
    MATCH (a:person)-[au:authored]->(r:paper)
          -[m:mentions WHERE m.relation IN ('reuse', 'mixed')]->(d:dataset)
    COLUMNS (a.node_id AS person, r.node_id AS paper, d.node_id AS dataset)
);
CREATE OR REPLACE TEMP TABLE deposit_authors AS
SELECT * FROM GRAPH_TABLE (cfde
    MATCH (a:person)-[au:authored]->(p:paper)
          -[m:mentions WHERE m.relation = 'deposit']->(d:dataset)
    COLUMNS (a.node_id AS person, p.node_id AS paper, d.node_id AS dataset)
);
WITH labelled AS (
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
),
per_paper AS (
    -- a paper reusing several datasets counts as outside if any reuse is outside
    SELECT resource, paper,
           CASE WHEN bool_or(who = 'outside') THEN 'outside'
                WHEN bool_or(who = 'self') THEN 'self'
                ELSE 'no_deposit_paper' END AS who
    FROM labelled GROUP BY ALL
)
SELECT resource,
       count(*)                                     AS reuse_papers,
       count(*) FILTER (WHERE who = 'outside')          AS outside,
       count(*) FILTER (WHERE who = 'self')             AS self,
       count(*) FILTER (WHERE who = 'no_deposit_paper') AS no_deposit_paper
FROM per_paper
GROUP BY resource
ORDER BY reuse_papers DESC;
