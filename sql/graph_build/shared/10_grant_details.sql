-- graph.v_grant_details: one RePORTER record per core project, CFDE first, latest fiscal year.
-- project_num breaks ties (several records share a fiscal year); Postgres picks arbitrarily.
CREATE OR REPLACE TEMP TABLE grant_details AS
SELECT DISTINCT ON (core_project_number) core_project_number, rec, cfde, source, fetched_at
FROM (
    SELECT core_project_number, project_num, source AS rec, TRUE AS cfde, 'reporter' AS source, fetched_at
    FROM pg.raw.reporter_projects
    UNION ALL
    SELECT core_project_number, project_num, source, FALSE, 'reporter_citing', fetched_at
    FROM pg.raw.reporter_citing_projects
) g
ORDER BY core_project_number, cfde DESC, (rec ->> 'fiscal_year')::INT DESC NULLS LAST, project_num;
