-- graph.v_affiliation_org: affiliation string -> org:ror:<id> when ROR chose a match,
-- else org:<heuristic name>. ROR matches: raw.ror_affiliation_match, else the dbGaP
-- requesters run's own (#115) for strings it does not cover.
CREATE OR REPLACE TEMP TABLE affiliation_org AS
SELECT a.affiliation,
       COALESCE('org:ror:' || regexp_extract(r.ror_id, '[^/]+$'), 'org:' || a.org_name) AS org_node,
       COALESCE(r.ror_name, a.org_name) AS org_label,
       COALESCE(r.country, org_country(a.affiliation)) AS country,
       r.ror_id,
       CASE WHEN r.ror_id IS NOT NULL THEN 'ror' ELSE 'heuristic' END AS method
FROM (
    WITH base AS (
        SELECT DISTINCT affiliation, org_name(affiliation) AS org_name
        FROM authorship WHERE affiliation IS NOT NULL
        UNION
        SELECT DISTINCT reporter_org_affiliation(rec -> 'organization'),
               lower(rec -> 'organization' ->> 'org_name')
        FROM grant_details WHERE rec -> 'organization' ->> 'org_name' IS NOT NULL
    )
    SELECT * FROM base
    UNION ALL
    -- dbGaP requester affiliations name one institution ("23ANDME, INC."), so the
    -- heuristic name is the whole string, not org_name()'s comma segment
    SELECT DISTINCT affiliation, lower(regexp_replace(trim(affiliation), '\s+', ' ', 'g'))
    FROM dbgap_requests
    WHERE affiliation IS NOT NULL AND affiliation NOT IN (SELECT affiliation FROM base)
) a
LEFT JOIN (
    SELECT affiliation, ror_id, ror_name, country, chosen FROM pg.raw.ror_affiliation_match
    UNION ALL
    SELECT affiliation, ror_id, ror_name, country, chosen FROM dbgap_ror d
    WHERE NOT EXISTS (SELECT 1 FROM pg.raw.ror_affiliation_match p WHERE p.affiliation = d.affiliation)
) r ON r.affiliation = a.affiliation AND r.chosen
WHERE r.ror_id IS NOT NULL OR a.org_name IS NOT NULL;
