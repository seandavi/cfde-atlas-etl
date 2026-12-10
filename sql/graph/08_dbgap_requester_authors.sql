-- dbGaP approved requesters (#115) who author a paper that mentions the same dbGaP study
-- (any mentions route; deposit-labeled mentions excluded), per CFDE program, under three
-- identity rules (docs/graph.md "People"):
--   strict       the requester's name-keyed node is an author node (same_as ignored, so
--                ORCID-keyed authors never match; name keys may still collide)
--   strict_org   strict, and the requester's dbGaP institution is also one of the node's
--                paper affiliations (same org node)
--   loose        strict, or same_as links the requester to the ORCID author with
--                n_orcids = 1 or a prediction row (coauthor / institution overlap) agreeing
-- Relations come from ONE label method (graph_pgq `mentions`: --label-method, default the
-- reuse classifier clef-flash-v1, heuristic-v1 only where it has no row) plus asserted links.
WITH prog AS (
    SELECT DISTINCT src AS dataset, replace(dst, 'resource:', '') AS program
    FROM edge_routes WHERE kind = 'attributed_to'
),
req AS (SELECT DISTINCT src AS person, dst AS dataset FROM requested_access),
reuse_author AS (
    SELECT DISTINCT a.src AS author, m.dst AS dataset
    FROM mentions m JOIN authored a ON a.dst = m.src
    WHERE m.dst IN (SELECT dataset FROM req) AND coalesce(m.relation, '') <> 'deposit'
),
org_confirmed AS (
    SELECT DISTINCT a.src AS person
    FROM affiliated a JOIN affiliated b ON b.src = a.src AND b.dst = a.dst
    WHERE a.paper IS NULL AND b.paper IS NOT NULL
),
loose_link AS (
    SELECT src, dst FROM same_as GROUP BY src, dst
    HAVING bool_or(n_orcids = 1) OR bool_or(method <> 'orcid_author_record')
),
hit AS (
    SELECT r.person, r.dataset,
           bool_or(ra.author = r.person) AS strict,
           bool_or(ra.author = r.person
                   AND r.person IN (SELECT person FROM org_confirmed)) AS strict_org,
           bool_or(ra.author = r.person OR l.dst IS NOT NULL) AS loose
    FROM req r
    JOIN reuse_author ra ON ra.dataset = r.dataset
    LEFT JOIN loose_link l ON l.src = r.person AND l.dst = ra.author
    WHERE ra.author = r.person OR l.dst IS NOT NULL
    GROUP BY ALL
)
SELECT coalesce(p.program, 'all') AS program,
       count(DISTINCT r.person) AS requesters,
       count(DISTINCT h.person) FILTER (WHERE h.strict) AS strict,
       count(DISTINCT h.person) FILTER (WHERE h.strict_org) AS strict_org,
       count(DISTINCT h.person) FILTER (WHERE h.loose) AS loose,
       round(100.0 * count(DISTINCT h.person) FILTER (WHERE h.strict)
             / count(DISTINCT r.person), 1) AS strict_pct,
       round(100.0 * count(DISTINCT h.person) FILTER (WHERE h.loose)
             / count(DISTINCT r.person), 1) AS loose_pct
FROM req r
JOIN prog p USING (dataset)
LEFT JOIN hit h ON h.person = r.person AND h.dataset = r.dataset
GROUP BY ROLLUP (p.program)
ORDER BY program = 'all', requesters DESC
