-- dbGaP approved requesters (#115): requests, requesters (name-keyed people) and
-- institutions (orgs from their affiliated ncbi:dbgap edges) per CFDE program and approval
-- year; year = 'all' rows are per program. Every published request counts, whatever its
-- status (approved | closed | expired | rejected); approved = active now.
WITH prog AS (
    SELECT DISTINCT src AS dataset, replace(dst, 'resource:', '') AS program
    FROM edge_routes WHERE kind = 'attributed_to'
),
org AS (
    SELECT DISTINCT src AS person, dst AS org
    FROM affiliated WHERE paper IS NULL
)
SELECT p.program, coalesce(CAST(year(r.approval_date) AS VARCHAR), 'all') AS year,
       count(DISTINCT r.edge_id) AS requests,
       count(DISTINCT r.edge_id)
           FILTER (WHERE r.request_status = 'approved') AS approved,
       count(DISTINCT r.dst) AS studies,
       count(DISTINCT r.src) AS requesters,
       count(DISTINCT o.org) AS institutions
FROM requested_access r
JOIN prog p ON p.dataset = r.dst
LEFT JOIN org o ON o.person = r.src
GROUP BY GROUPING SETS ((p.program, year(r.approval_date)), (p.program))
ORDER BY 1, 2
