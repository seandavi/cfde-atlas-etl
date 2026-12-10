SELECT au.person AS src, ao.org_node AS dst, au.paper, ao.country, au.source, ao.method,
       max(au.fetched_at) AS as_of
FROM authorship au
JOIN affiliation_org ao ON ao.affiliation = au.affiliation
GROUP BY ALL
