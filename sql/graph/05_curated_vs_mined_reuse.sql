-- Curated "uses" (portal publication lists, #116) vs text-mined mentions, per list and
-- resource. curated: papers on the list; outside: the list marks them as not the
-- program's own (consortium = false; null when the list doesn't say); mentioned: a
-- text-mined mention labeled by ONE method (mention_label: the reuse classifier, heuristic-v1
-- only where it has no row; graph_pgq --label-method) of one of the resource's datasets (hosted_by, or attributed_to for repository datasets such as GTEx's dbGaP
-- studies; any relation); any_route: a mentions edge from any route (repository paper
-- links, DCC records, the scans); mined_reuse: of the mentioned, a
-- reuse/mixed mention. mined_reuse_all: every paper with a reuse/mixed mention of the
-- resource's datasets; not_listed: those the list doesn't have. Resources with no
-- dataset in the graph (impc, ...) have no mentions at all.
WITH dataset_resource AS (
    SELECT DISTINCT src, dst FROM edge_routes WHERE kind IN ('hosted_by', 'attributed_to')
),
mined AS (  -- text-mined mentions, labeled by ONE method (mention_label, graph_pgq --label-method)
    SELECT h.dst AS resource, m.src AS paper,
           bool_or(m.relation IN ('reuse', 'mixed')) AS reuse
    FROM mention_label m JOIN dataset_resource h ON h.src = m.dst
    GROUP BY 1, 2
),
any_route AS (  -- a mentions edge from any route (repositories, DCC records, scans)
    SELECT DISTINCT h.dst AS resource, m.src AS paper
    FROM edge_routes m JOIN dataset_resource h ON h.src = m.dst
    WHERE m.kind = 'mentions'
),
curated AS (
    SELECT primary_knowledge_source AS list, dst AS resource, src AS paper,
           bool_or(consortium) AS consortium
    FROM uses GROUP BY 1, 2, 3
)
SELECT c.list, replace(c.resource, 'resource:', '') AS resource,
       count(*) AS curated,
       count(*) FILTER (WHERE NOT c.consortium) AS outside,
       count(a.paper) AS any_route,
       count(m.paper) AS mentioned,
       count(*) FILTER (WHERE m.reuse) AS mined_reuse,
       (SELECT count(*) FROM mined x WHERE x.resource = c.resource AND x.reuse)
           AS mined_reuse_all,
       (SELECT count(*) FROM mined x WHERE x.resource = c.resource AND x.reuse
            AND x.paper NOT IN (SELECT paper FROM curated y
                                WHERE y.list = c.list AND y.resource = c.resource))
           AS not_listed
FROM curated c
LEFT JOIN mined m ON m.resource = c.resource AND m.paper = c.paper
LEFT JOIN any_route a ON a.resource = c.resource AND a.paper = c.paper
GROUP BY c.list, c.resource
ORDER BY curated DESC
