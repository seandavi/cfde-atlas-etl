-- CoC Q2: is reuse by outsiders?
-- For each (reuse paper, dataset): "self" when an author of the reuse paper also
-- authored a deposit paper of the same dataset; "outside" when a deposit paper is
-- known and shares no author; "no_deposit_paper" when we never saw the deposit.
-- Author identity (docs/graph.md "People"): strict compares person nodes as they are;
-- loose first merges a name-keyed person into its ORCID person when same_as says the
-- name belongs to exactly one ORCID (orcid_author_record, n_orcids = 1).
-- Each GRAPH_TABLE goes into its own temp table: duckpgq 1.3 hits an internal
-- assertion when one statement holds several GRAPH_TABLE CTEs.
-- Relations come from ONE label method (graph_pgq `mentions`: --label-method, default the
-- reuse classifier clef-flash-v1, heuristic-v1 only where it has no row) plus asserted links.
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
CREATE OR REPLACE TEMP TABLE identity AS
SELECT 'strict' AS identity, person, person AS who FROM (
    SELECT person FROM reuse_authors UNION SELECT person FROM deposit_authors)
UNION ALL
SELECT 'loose', p.person, coalesce(s.dst, p.person) FROM (
    SELECT person FROM reuse_authors UNION SELECT person FROM deposit_authors) p
LEFT JOIN same_as s
       ON s.src = p.person AND s.method = 'orcid_author_record' AND s.n_orcids = 1;
WITH ra AS (
    SELECT i.identity, i.who, a.paper, a.dataset
    FROM reuse_authors a JOIN identity i USING (person)
),
da AS (
    SELECT i.identity, i.who, a.paper, a.dataset
    FROM deposit_authors a JOIN identity i USING (person)
),
labelled AS (
    SELECT i.identity, r.resource, r.paper, r.dataset,
           CASE
               WHEN EXISTS (SELECT 1 FROM ra JOIN da
                              ON da.identity = ra.identity AND da.who = ra.who
                             AND da.dataset = ra.dataset
                            WHERE ra.identity = i.identity AND ra.paper = r.paper
                              AND ra.dataset = r.dataset AND da.paper <> r.paper) THEN 'self'
               WHEN EXISTS (SELECT 1 FROM deposit_authors d
                            WHERE d.dataset = r.dataset AND d.paper <> r.paper) THEN 'outside'
               ELSE 'no_deposit_paper'
           END AS who
    FROM reuse r CROSS JOIN (VALUES ('strict'), ('loose')) i(identity)
),
per_paper AS (
    -- a paper reusing several datasets counts as outside if any reuse is outside
    SELECT identity, resource, paper,
           CASE WHEN bool_or(who = 'outside') THEN 'outside'
                WHEN bool_or(who = 'self') THEN 'self'
                ELSE 'no_deposit_paper' END AS who
    FROM labelled GROUP BY ALL
)
SELECT resource,
       count(*) FILTER (WHERE identity = 'strict')                        AS reuse_papers,
       count(*) FILTER (WHERE identity = 'strict' AND who = 'outside')    AS outside,
       count(*) FILTER (WHERE identity = 'strict' AND who = 'self')       AS self,
       count(*) FILTER (WHERE identity = 'loose' AND who = 'outside')     AS outside_loose,
       count(*) FILTER (WHERE identity = 'loose' AND who = 'self')        AS self_loose,
       count(*) FILTER (WHERE identity = 'strict' AND who = 'no_deposit_paper') AS no_deposit_paper
FROM per_paper
GROUP BY resource
ORDER BY reuse_papers DESC;
