-- dbGaP approved requesters (#115): top institutions by requests over all CFDE programs'
-- dbGaP studies. Institution = an org the requester has an ncbi:dbgap affiliated edge to
-- (ROR, else the heuristic); a requester listed under two institutions counts in both;
-- requesters whose affiliation matched no org are '(unmatched)'.
WITH prog AS (
    SELECT DISTINCT src AS dataset, replace(dst, 'resource:', '') AS program
    FROM edge_routes WHERE kind = 'attributed_to'
)
SELECT coalesce(o.label, '(unmatched)') AS institution,
       count(DISTINCT r.edge_id) AS requests,
       count(DISTINCT r.src) AS requesters,
       list_sort(list(DISTINCT p.program)) AS programs
FROM requested_access r
LEFT JOIN affiliated a ON a.src = r.src AND a.paper IS NULL
LEFT JOIN org o ON o.node_id = a.dst
LEFT JOIN prog p ON p.dataset = r.dst
GROUP BY 1
ORDER BY requests DESC
LIMIT 30
