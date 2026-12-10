-- Curated "uses" (portal publication lists, #116) vs text-mined mentions, per list and
-- resource. curated: papers on the list; outside: the list marks them as not the
-- program's own (consortium = false; null when the list doesn't say); mentioned: also
-- mention one of the resource's datasets (any relation); mined_reuse: of those, a
-- reuse/mixed mention. mined_reuse_all: every paper with a reuse/mixed mention of the
-- resource's datasets; not_listed: those the list doesn't have. Resources with no
-- dataset identifier pattern (impc, kidsfirst, ...) have no mentions at all.
WITH mined AS (
    SELECT h.dst AS resource, m.src AS paper,
           bool_or(m.relation IN ('reuse', 'mixed')) AS reuse
    FROM mentions m JOIN hosted_by h ON h.src = m.dst
    GROUP BY 1, 2
),
curated AS (
    SELECT primary_knowledge_source AS list, dst AS resource, src AS paper,
           bool_or(consortium) AS consortium
    FROM uses GROUP BY 1, 2, 3
)
SELECT c.list, replace(c.resource, 'resource:', '') AS resource,
       count(*) AS curated,
       count(*) FILTER (WHERE NOT c.consortium) AS outside,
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
GROUP BY c.list, c.resource
ORDER BY curated DESC
