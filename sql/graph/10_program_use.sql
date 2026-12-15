-- Program-level use (#152): which papers use a CFDE program's data, and how many combine
-- programs, by funding group. A paper uses program X when the reuse classifier labels the
-- (paper, X) pair reuse or mixed, OR labels reuse/mixed a (paper, dataset) pair whose dataset is
-- X's (hosted_by for DCC datasets, attributed_to for repository datasets) and the attribution
-- answer, where asked, is yes (>= 0.5). Groups: papers funded by a CFDE R03, other CFDE awardee
-- papers, everyone else. Relations come from ONE label method (graph_pgq --label-method).
-- Only program resources count (hosted_by also points at repositories such as dbGaP and GEO),
-- and a program component (Bridge2AI-Voice, CM4AI) counts as its program.
CREATE OR REPLACE TEMP TABLE program_key AS
    SELECT node_id, 'resource:' || program AS program FROM resource
    WHERE resource_type IN ('program', 'program_component');
CREATE OR REPLACE TEMP TABLE program_of AS
    SELECT r.dataset, k.program FROM (
        SELECT src AS dataset, dst FROM hosted_by UNION SELECT src, dst FROM attributed_to) r
    JOIN program_key k ON k.node_id = r.dst;
CREATE OR REPLACE TEMP TABLE program_use AS
    SELECT m.src AS paper, k.program, 'program_pair' AS route
    FROM mentions_resource m JOIN program_key k ON k.node_id = m.dst
    WHERE m.relation IN ('reuse', 'mixed')
    UNION ALL
    SELECT m.src, p.program, 'dataset_pair'
    FROM mentions m JOIN program_of p ON p.dataset = m.dst
    LEFT JOIN mention_attribution a ON a.src = m.src AND a.dst = m.dst
    WHERE m.relation IN ('reuse', 'mixed') AND coalesce(a.attribution_probability, 1) >= 0.5;
CREATE OR REPLACE TEMP TABLE paper_group AS
    SELECT p.node_id AS paper,
           CASE WHEN r.paper IS NOT NULL THEN 'R03'
                WHEN p.cfde_awardee THEN 'other CFDE awardee'
                ELSE 'independent' END AS grp
    FROM paper p
    LEFT JOIN (SELECT DISTINCT f.src AS paper FROM funded_by f JOIN grant_ g ON g.node_id = f.dst
               WHERE g.cfde AND g.activity_code = 'R03') r ON r.paper = p.node_id;
WITH per_paper AS (
    SELECT paper, count(DISTINCT program) AS n_programs,
           list_sort(list_distinct(list(route))) AS routes
    FROM program_use GROUP BY paper
)
SELECT g.grp, count(*) AS papers_using,
       count(*) FILTER (WHERE n_programs >= 2) AS combining,
       round(100.0 * count(*) FILTER (WHERE n_programs >= 2) / count(*), 1) AS pct_combining,
       count(*) FILTER (WHERE routes = ['dataset_pair']) AS only_via_dataset_pair,
       count(*) FILTER (WHERE routes = ['program_pair']) AS only_via_program_pair
FROM per_paper JOIN paper_group g USING (paper)
GROUP BY g.grp ORDER BY g.grp
