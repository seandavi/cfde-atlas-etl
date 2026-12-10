WITH seen AS (
    SELECT ao.org_node, au.source, au.fetched_at
    FROM authorship au JOIN affiliation_org ao ON ao.affiliation = au.affiliation
    UNION ALL
    SELECT ao.org_node, d.source, d.fetched_at
    FROM grant_details d
    JOIN affiliation_org ao ON ao.affiliation = reporter_org_affiliation(d.rec -> 'organization')
    UNION ALL
    SELECT ao.org_node, 'dbgap_requesters', r.as_of
    FROM dbgap_requests r JOIN affiliation_org ao USING (affiliation)
),
prov AS (
    SELECT org_node, list_sort(list_distinct(list(source))) AS source, max(fetched_at) AS as_of
    FROM seen GROUP BY org_node
),
-- mode() WITHIN GROUP (ORDER BY country): most frequent, ties to the smallest value
country AS (
    SELECT org_node, country FROM affiliation_org WHERE country IS NOT NULL GROUP BY org_node, country
    QUALIFY row_number() OVER (PARTITION BY org_node ORDER BY count(*) DESC, country) = 1
)
SELECT o.org_node AS node_id,
       min(o.org_label) AS label,
       min(o.ror_id) AS ror_id,
       any_value(c.country) AS country,
       any_value(o.method) AS method,
       any_value(p.source) AS source,
       any_value(p.as_of) AS as_of
FROM affiliation_org o
LEFT JOIN country c USING (org_node)
LEFT JOIN prov p USING (org_node)
GROUP BY o.org_node
