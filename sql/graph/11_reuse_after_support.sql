-- Reuse after Common Fund support ended, and reuse by kind of data (#151). Papers that reuse a
-- program (program_use, setup/program_use.sql), published up to and after the program's
-- last_cf_support_fy (cfde_programs.yaml), then the same papers per data_type (a paper that reuses
-- two programs of a type counts once; no before/after there, the programs end in different years).
-- Calendar publication year is compared with the fiscal year. Programs still supported have no
-- "after". pct_after depends on how long ago support ended, so compare it with years_after.
CREATE OR REPLACE TEMP TABLE reuse_year AS
    SELECT DISTINCT u.paper, r.label AS program, r.data_type, r.archived, r.last_cf_support_fy AS last_fy,
           p.pub_year
    FROM program_use u
    JOIN resource r ON r.node_id = u.program AND r.resource_type = 'program'
    JOIN paper p ON p.node_id = u.paper
    WHERE u.use = 'reuse';
SELECT data_type, program, archived, last_fy,
       (SELECT max(pub_year) FROM reuse_year) - last_fy AS years_after,
       count(DISTINCT paper) AS reuse_papers,
       count(DISTINCT paper) FILTER (WHERE pub_year IS NULL) AS no_year,
       CASE WHEN last_fy IS NOT NULL THEN count(DISTINCT paper) FILTER (WHERE pub_year <= last_fy) END
           AS through_last_fy,
       CASE WHEN last_fy IS NOT NULL THEN count(DISTINCT paper) FILTER (WHERE pub_year > last_fy) END
           AS after_last_fy,
       round(100.0 * count(DISTINCT paper) FILTER (WHERE pub_year > last_fy)
             / nullif(count(DISTINCT paper) FILTER (WHERE last_fy IS NOT NULL AND pub_year IS NOT NULL), 0), 1)
           AS pct_after
FROM reuse_year GROUP BY data_type, program, archived, last_fy
UNION ALL
SELECT data_type, '(all ' || count(DISTINCT program) || ')', NULL, NULL, NULL, count(DISTINCT paper),
       count(DISTINCT paper) FILTER (WHERE pub_year IS NULL), NULL, NULL, NULL
FROM reuse_year GROUP BY data_type
ORDER BY data_type, reuse_papers DESC
