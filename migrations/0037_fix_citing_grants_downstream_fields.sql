-- 0037 — Fix analytics.citing_grants downstream_* columns (#85).
--
-- 0019 read organization/agency/activity from raw.reporter_citing_publications.source,
-- but those are RePORTER publication-link records (pmid, applid, coreproject) with no
-- such fields, so the columns were always NULL. Take them from the latest fiscal-year
-- row per core project in raw.reporter_citing_projects instead. Column names and types
-- are unchanged, so dependent views (citing_grants_rollup, citing_grants_full) keep working.

CREATE OR REPLACE VIEW analytics.citing_grants AS
WITH latest_project AS (
    SELECT DISTINCT ON (core_project_number)
        core_project_number,
        source
    FROM raw.reporter_citing_projects
    ORDER BY core_project_number, (source ->> 'fiscal_year')::INT DESC NULLS LAST, project_num DESC
)
SELECT
    c.cfde_pmid,
    c.citing_pmid,
    rcp.core_project_number                              AS downstream_core_project_number,
    lp.source ->> 'agency_code'                          AS downstream_agency_code,
    lp.source ->> 'activity_code'                        AS downstream_activity_code,
    lp.source -> 'organization' ->> 'org_name'           AS downstream_organization,
    rcp.fetched_at                                       AS data_refreshed_at
FROM raw.icite_citations c
JOIN raw.reporter_citing_publications rcp ON rcp.citing_pmid = c.citing_pmid
LEFT JOIN latest_project lp ON lp.core_project_number = rcp.core_project_number;

COMMENT ON VIEW analytics.citing_grants IS
    'For each CFDE pmid that gets cited, the downstream NIH grants the citing '
    'paper acknowledges. One row per (cfde_pmid, citing_pmid, downstream_core_project_number). '
    'Agency/activity/organization come from the latest fiscal year of the downstream core '
    'project in raw.reporter_citing_projects (NULL when RePORTER has no project record). '
    'Use to answer "what NIH-funded work builds on CFDE outputs?"';

COMMENT ON COLUMN analytics.citing_grants.downstream_organization IS
    'Institution that holds the downstream grant (latest fiscal year).';
