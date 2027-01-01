-- Program-level use of CFDE programs, shared by the sql/graph queries (definitions: 10_program_use.sql).
CREATE OR REPLACE TEMP TABLE program_key AS
    SELECT node_id, 'resource:' || program AS program FROM resource
    WHERE resource_type IN ('program', 'program_component');
CREATE OR REPLACE TEMP TABLE program_of AS
    SELECT r.dataset, k.program FROM (
        SELECT src AS dataset, dst FROM hosted_by UNION SELECT src, dst FROM attributed_to) r
    JOIN program_key k ON k.node_id = r.dst;
-- paper, program, route, use (reuse | deposit); one row per route
CREATE OR REPLACE TEMP TABLE program_use AS
    SELECT m.src AS paper, k.program, 'program_pair' AS route,
           CASE WHEN m.relation = 'deposit' THEN 'deposit' ELSE 'reuse' END AS use
    FROM mentions_resource m JOIN program_key k ON k.node_id = m.dst
    WHERE m.relation IN ('reuse', 'mixed', 'deposit')
    UNION ALL
    SELECT m.src, p.program, 'dataset_pair',
           CASE WHEN m.relation = 'deposit' THEN 'deposit' ELSE 'reuse' END
    FROM mentions m JOIN program_of p ON p.dataset = m.dst
    LEFT JOIN mention_attribution a ON a.src = m.src AND a.dst = m.dst
    WHERE m.relation IN ('reuse', 'mixed', 'deposit')
      AND coalesce(a.attribution_probability, 1) >= 0.5;
-- paper, grp: funded by a CFDE R03, other CFDE awardee, independent
CREATE OR REPLACE TEMP TABLE paper_group AS
    SELECT p.node_id AS paper,
           CASE WHEN r.paper IS NOT NULL THEN 'R03'
                WHEN p.cfde_awardee THEN 'other CFDE awardee'
                ELSE 'independent' END AS grp
    FROM paper p
    LEFT JOIN (SELECT DISTINCT f.src AS paper FROM funded_by f JOIN grant_ g ON g.node_id = f.dst
               WHERE g.cfde AND g.activity_code = 'R03') r ON r.paper = p.node_id;
