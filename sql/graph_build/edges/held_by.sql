SELECT 'grant:' || d.core_project_number AS src, ao.org_node AS dst, ao.country, d.source,
       ao.method, max(d.fetched_at) AS as_of
FROM grant_details d
JOIN affiliation_org ao ON ao.affiliation = reporter_org_affiliation(d.rec -> 'organization')
GROUP BY ALL
