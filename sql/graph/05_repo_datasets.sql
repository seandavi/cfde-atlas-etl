-- Repository datasets (#114) per CFDE program x repository x route. attributed_to rows say
-- which seed route ties the dataset to the program; mentions rows which source links a
-- paper to it (epmc, datacite:mdc/<source>, ncbi:<repository> = the repository's own
-- deposit paper links). deposits collapses GEO series and SRA studies onto their BioProject
-- (part_of), so one deposit seen under three accessions counts once (compare datasets and
-- deposits on the repository = 'all' rows; route = 'all' is the union of routes).
WITH prog AS (
    SELECT DISTINCT src AS dataset, replace(dst, 'resource:', '') AS program
    FROM edge_routes WHERE kind = 'attributed_to'
),
repo AS (
    SELECT node_id AS dataset, resource AS repository FROM dataset
    WHERE resource IN ('dbgap', 'geo', 'bioproject', 'sra')
),
dep AS (
    SELECT r.dataset,
           coalesce(min(p.dst) FILTER (WHERE p.dst LIKE 'dataset:bioproject:%'), r.dataset) AS deposit
    FROM repo r LEFT JOIN edge_routes p ON p.kind = 'part_of' AND p.src = r.dataset
    GROUP BY r.dataset
),
routes AS (
    SELECT src AS dataset, 'attributed_to' AS edge, method AS route, NULL AS paper
    FROM edge_routes WHERE kind = 'attributed_to'
    UNION ALL
    SELECT dst, 'mentions', primary_knowledge_source || coalesce('/' || method, ''), src
    FROM edge_routes WHERE kind = 'mentions'
)
SELECT p.program, coalesce(r.repository, 'all') AS repository, x.edge,
       coalesce(x.route, 'all') AS route,
       count(DISTINCT x.dataset) AS datasets, count(DISTINCT d.deposit) AS deposits,
       count(DISTINCT x.paper) AS papers
FROM routes x JOIN prog p USING (dataset) JOIN repo r USING (dataset) JOIN dep d USING (dataset)
GROUP BY GROUPING SETS ((p.program, r.repository, x.edge, x.route), (p.program, x.edge, x.route),
                        (p.program, r.repository, x.edge), (p.program, x.edge))
ORDER BY 1, 2, 3, 4
