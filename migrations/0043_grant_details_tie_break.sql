-- 0043 — graph.v_grant_details: break fiscal-year ties on the lowest project_num.
--
-- Several RePORTER records of a grant can share its latest fiscal year; 0039 then
-- picked one arbitrarily. The parquet build (sql/graph_build/shared/10_grant_details.sql)
-- takes the lowest project_num, so graph.* and the graph files now agree exactly.

CREATE OR REPLACE VIEW graph.v_grant_details AS
SELECT DISTINCT ON (core_project_number)
       core_project_number, source, cfde
FROM (
    SELECT core_project_number, project_num, source, TRUE AS cfde FROM raw.reporter_projects
    UNION ALL
    SELECT core_project_number, project_num, source, FALSE FROM raw.reporter_citing_projects
) g
ORDER BY core_project_number, cfde DESC, (source ->> 'fiscal_year')::INT DESC NULLS LAST, project_num;
