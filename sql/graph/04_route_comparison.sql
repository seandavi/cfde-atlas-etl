-- Route comparison for one edge kind: per (src, dst) link, is it asserted by a source,
-- only inferred by the build, or both? Then per route, how many links it finds and how
-- many of those the other kind of route also finds. Set the kind in the first CTE.
-- dataset_funded_by is inferred-only until C2M2 / DCC grant edges land.
WITH routes AS (
    SELECT * FROM edge_routes WHERE kind = 'dataset_funded_by'
),
links AS (
    SELECT src, dst,
           bool_or(knowledge_level <> 'logical_entailment') AS asserted,
           bool_or(knowledge_level = 'logical_entailment') AS inferred
    FROM routes GROUP BY src, dst
),
per_route AS (
    SELECT r.primary_knowledge_source || coalesce(' / ' || r.method, '') AS route,
           count(DISTINCT (r.src, r.dst)) AS links,
           count(DISTINCT (r.src, r.dst)) FILTER (WHERE l.asserted AND l.inferred) AS also_other_kind
    FROM routes r JOIN links l USING (src, dst)
    GROUP BY 1
)
SELECT * FROM (
SELECT 'all' AS route,
       count(*) AS links,
       count(*) FILTER (WHERE asserted AND NOT inferred) AS asserted_only,
       count(*) FILTER (WHERE inferred AND NOT asserted) AS inferred_only,
       count(*) FILTER (WHERE asserted AND inferred) AS both
FROM links
UNION ALL
SELECT route, links, NULL, NULL, also_other_kind FROM per_route
)
ORDER BY route <> 'all', links DESC
