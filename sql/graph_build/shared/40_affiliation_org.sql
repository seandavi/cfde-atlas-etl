-- graph.v_affiliation_org: affiliation string -> org:ror:<id> when ROR chose a match,
-- else org:<heuristic name>.
CREATE OR REPLACE TEMP TABLE affiliation_org AS
SELECT a.affiliation,
       COALESCE('org:ror:' || regexp_extract(r.ror_id, '[^/]+$'), 'org:' || a.org_name) AS org_node,
       COALESCE(r.ror_name, a.org_name) AS org_label,
       COALESCE(r.country, org_country(a.affiliation)) AS country,
       r.ror_id,
       CASE WHEN r.ror_id IS NOT NULL THEN 'ror' ELSE 'heuristic' END AS method
FROM (
    SELECT DISTINCT affiliation, org_name(affiliation) AS org_name
    FROM authorship WHERE affiliation IS NOT NULL
    UNION
    SELECT DISTINCT reporter_org_affiliation(rec -> 'organization'),
           lower(rec -> 'organization' ->> 'org_name')
    FROM grant_details WHERE rec -> 'organization' ->> 'org_name' IS NOT NULL
) a
LEFT JOIN pg.raw.ror_affiliation_match r ON r.affiliation = a.affiliation AND r.chosen
WHERE r.ror_id IS NOT NULL OR a.org_name IS NOT NULL;
