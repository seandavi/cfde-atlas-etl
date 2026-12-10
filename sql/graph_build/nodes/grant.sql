WITH seen AS (
    SELECT core_project_number AS core, 'reporter' AS source, fetched_at FROM pg.raw.reporter_projects
    UNION ALL
    SELECT core_project_number, 'reporter_citing', fetched_at FROM pg.raw.reporter_citing_projects
    UNION ALL
    SELECT substr(dst, 7), source, as_of FROM funded_by
),
k AS (
    SELECT core, list_sort(list_distinct(list(source))) AS source, max(fetched_at) AS as_of
    FROM seen WHERE core IS NOT NULL GROUP BY core
)
SELECT 'grant:' || k.core AS node_id,
       d.rec ->> 'project_title' AS label,
       k.core AS core_project_number,
       COALESCE(d.cfde, FALSE) AS cfde,
       COALESCE(d.rec ->> 'activity_code', substr(k.core, 1, 3)) AS activity_code,
       d.rec ->> 'agency_code' AS agency_code,
       d.rec -> 'organization' ->> 'org_name' AS organization,
       d.rec -> 'organization' ->> 'org_country' AS org_country,
       (d.rec ->> 'fiscal_year')::INT AS fiscal_year,
       k.source,
       k.as_of
FROM k
LEFT JOIN grant_details d ON d.core_project_number = k.core
