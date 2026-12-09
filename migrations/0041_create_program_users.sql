-- 0041 — Users and depositors of Common Fund program data, by funding institute (#95).
--
-- flows.program_users reproduces the benchmark "Users of Common Fund data by funding
-- institute" (CF_users_by_IC_report.pdf): per program (program_users/programs.yaml) it
-- searches Europe PMC Methods sections for 2023-2026, lands the core records in
-- raw.epmc_papers, parses each paper's NIH grants, looks up the program's own grants and
-- the acknowledged grants' FY2023-2026 dollars in RePORTER, reads open-access full text and
-- labels each (paper, program) uses | deposit | cites_only | program_team | unclear.
-- See docs/program-users.md.

COMMENT ON TABLE raw.epmc_papers IS
    'Europe PMC core records (resultType=core: authors with ORCIDs and affiliations, grants, '
    'journal) for papers found by flows.dataset_mentions and flows.program_users. One row per '
    'Europe PMC record.';

-- ---------------------------------------------------------------- raw

CREATE TABLE IF NOT EXISTS raw.program_user_programs (
    program     TEXT        PRIMARY KEY,
    name        TEXT        NOT NULL,
    resource    TEXT,
    queries     TEXT[]      NOT NULL,
    fulltext    TEXT        NOT NULL,
    fetched_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMENT ON TABLE raw.program_user_programs IS
    'Common Fund programs searched by flows.program_users, as configured in '
    'program_users/programs.yaml at the last run: display name, repository slug, and the exact '
    'Europe PMC queries.';
COMMENT ON COLUMN raw.program_user_programs.resource IS
    'raw.dataset_mentions.resource slug of the program''s repository (deposits), if any.';
COMMENT ON COLUMN raw.program_user_programs.fulltext IS
    'all | nih_funded, with " (sample N)" when only a fixed random N of the NIH-funded, non-CFDE '
    'open-access papers were read (GTEx).';

CREATE TABLE IF NOT EXISTS raw.program_user_hits (
    program     TEXT        NOT NULL,
    epmc_query  TEXT        NOT NULL,
    source      TEXT        NOT NULL,
    epmc_id     TEXT        NOT NULL,
    fetched_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (program, epmc_query, source, epmc_id)
);
COMMENT ON TABLE raw.program_user_hits IS
    'Which program query returned which Europe PMC record (the record is in raw.epmc_papers). '
    'Replaced per program on each run, so it always reflects the current queries.';

CREATE TABLE IF NOT EXISTS raw.program_team_grants (
    program              TEXT        NOT NULL,
    core_project_number  TEXT        NOT NULL,
    project_title        TEXT,
    via                  TEXT        NOT NULL,
    fetched_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (program, core_project_number)
);
COMMENT ON TABLE raw.program_team_grants IS
    'A program''s own grants: RePORTER projects whose title (or abstract, for consortium '
    'programs) names the program, funded by OD (Common Fund), not a supplement and not a CFDE '
    'award; plus curated core projects. A paper acknowledging one is labeled program_team.';
COMMENT ON COLUMN raw.program_team_grants.via IS 'reporter_search | curated';

CREATE TABLE IF NOT EXISTS raw.paper_nih_grants (
    paper_id             TEXT        NOT NULL,
    grant_key            TEXT        NOT NULL,
    via                  TEXT        NOT NULL,
    pmid                 TEXT,
    core_project_number  TEXT,
    activity_code        TEXT,
    ic_code              TEXT,
    ic                   TEXT        NOT NULL,
    mechanism_class      TEXT        NOT NULL,
    grant_id             TEXT,
    agency               TEXT,
    fetched_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (paper_id, grant_key, via)
);
CREATE INDEX IF NOT EXISTS paper_nih_grants_core ON raw.paper_nih_grants (core_project_number);
COMMENT ON TABLE raw.paper_nih_grants IS
    'NIH awards acknowledged by papers in raw.epmc_papers, parsed by program_users/grants.py: '
    'Europe PMC grantsList entries (via = epmc) and RePORTER publication links (via = reporter). '
    'A paper with any row is NIH-funded.';
COMMENT ON COLUMN raw.paper_nih_grants.paper_id IS
    'Graph paper node id: pmid:<pmid>, else epmc:<source>:<id>.';
COMMENT ON COLUMN raw.paper_nih_grants.grant_key IS
    'Core project number (same rule as graph.core_project()), or nih:<id> for an NIH award '
    'whose number does not parse (contracts, bare serials).';
COMMENT ON COLUMN raw.paper_nih_grants.ic IS
    'Institute from the two-letter IC code in the number (RM -> OD), Intramural for Z* '
    'activity codes, else from the Europe PMC agency string ("NCI NIH HHS" -> NCI), else '
    'NIH (unspecified).';
COMMENT ON COLUMN raw.paper_nih_grants.mechanism_class IS
    'research (R01, R21, R35, U01, U19, P01, DP*, R00, ...) | center (P30, P50, U54, U24, U2C, '
    'UL1, NCATS UM1 CTSA hubs, S10, R24, ...) | training (T*, F*, K*, R25, D43, ...) | other (OT2, R13, X01, '
    'contracts, intramural, unparsed).';

CREATE TABLE IF NOT EXISTS raw.reporter_grant_fy_projects (
    project_num          TEXT        PRIMARY KEY,
    core_project_number  TEXT        NOT NULL,
    fiscal_year          INT         NOT NULL,
    source               JSONB       NOT NULL,
    fetched_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS reporter_grant_fy_projects_core
    ON raw.reporter_grant_fy_projects (core_project_number);
COMMENT ON TABLE raw.reporter_grant_fy_projects IS
    'RePORTER project records, fiscal years 2023-2026, for the core projects acknowledged by '
    'program_users papers, supplements included. Parent records only (no subproject_id), so '
    'award_amount sums to the grant total without double-counting P01/U54 components.';

CREATE TABLE IF NOT EXISTS raw.program_users (
    program       TEXT        NOT NULL,
    paper_id      TEXT        NOT NULL,
    source        TEXT        NOT NULL,
    epmc_id       TEXT        NOT NULL,
    pmid          TEXT,
    pmcid         TEXT,
    has_fulltext  BOOLEAN     NOT NULL,
    label         TEXT        NOT NULL,
    method        TEXT        NOT NULL,
    confidence    REAL,
    cues          TEXT[]      NOT NULL,
    sections      TEXT[]      NOT NULL,
    n_mentions    INT         NOT NULL,
    sentence      TEXT,
    context       TEXT,
    team_grants   TEXT[]      NOT NULL,
    fetched_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (program, paper_id)
);
COMMENT ON TABLE raw.program_users IS
    'One label per (program, paper) found by the program''s queries. A label written by a '
    'different method (a classifier) is kept when the heuristic re-runs.';
COMMENT ON COLUMN raw.program_users.label IS
    'uses | deposit | cites_only | program_team | unclear. heuristic-v1 rules: '
    'program_users/label.py.';
COMMENT ON COLUMN raw.program_users.cues IS
    'Evidence behind the label: use_sentence, deposit_sentence, mixed_sentence, cite_sentence, '
    'methods_mention (named in Methods with no cue), dataset_mentions_deposit, team_grant, '
    'no_fulltext, not_sampled (outside the program''s full-text sample), no_text_match.';
COMMENT ON COLUMN raw.program_users.sentence IS
    'The sentence the label rests on (first use / deposit / Methods sentence naming the program).';
COMMENT ON COLUMN raw.program_users.context IS
    'Every non-reference sentence naming the program, joined by " || ".';
-- Added after the first server apply; ADD COLUMN keeps the file re-runnable.
ALTER TABLE raw.program_users ADD COLUMN IF NOT EXISTS fulltext_source TEXT;
COMMENT ON COLUMN raw.program_users.fulltext_source IS
    'Where the full text came from: epmc (Europe PMC JATS, open access only) | pmc_lake '
    '(PMC BioC passages in cdsci-lake, scripts/export_pmc_passages.py) | NULL (not read).';
COMMENT ON COLUMN raw.program_users.confidence IS 'Classifier confidence; NULL for heuristic-v1.';
COMMENT ON COLUMN raw.program_users.team_grants IS
    'The program''s own grants (raw.program_team_grants) the paper acknowledges.';

-- ---------------------------------------------------------------- analytics

-- New in this migration; dropped first so the file can be re-applied while it evolves.
DROP VIEW IF EXISTS analytics.program_deposits_rollup, analytics.program_deposits,
    analytics.program_users_summary, analytics.program_users_by_ic,
    analytics.program_user_grants, analytics.program_users, analytics.nih_grant_fy2023_2026;

CREATE VIEW analytics.nih_grant_fy2023_2026 AS
SELECT core_project_number,
       sum(NULLIF(source ->> 'award_amount', '')::NUMERIC)                          AS award_amount_fy2023_2026,
       array_agg(DISTINCT fiscal_year ORDER BY fiscal_year)                          AS fiscal_years,
       (array_agg(source -> 'agency_ic_admin' ->> 'abbreviation' ORDER BY fiscal_year DESC))[1]
                                                                                     AS admin_ic,
       (array_agg(source ->> 'activity_code' ORDER BY fiscal_year DESC))[1]          AS activity_code,
       (array_agg(source ->> 'project_title' ORDER BY fiscal_year DESC))[1]          AS project_title,
       (array_agg(source -> 'organization' ->> 'org_name' ORDER BY fiscal_year DESC))[1]
                                                                                     AS organization,
       max(fetched_at)                                                               AS data_refreshed_at
FROM raw.reporter_grant_fy_projects
WHERE fiscal_year BETWEEN 2023 AND 2026
GROUP BY core_project_number;
COMMENT ON VIEW analytics.nih_grant_fy2023_2026 IS
    'NIH grants acknowledged by program_users papers that were funded in FY2023-2026, with total '
    'award (total cost, parent records and supplements) over those years. A grant absent here had '
    'no FY2023-2026 award. FY2026 is incomplete in RePORTER.';
COMMENT ON COLUMN analytics.nih_grant_fy2023_2026.award_amount_fy2023_2026 IS
    'Sum of RePORTER award_amount (direct + indirect) over FY2023-2026 parent records, '
    'supplements included.';
COMMENT ON COLUMN analytics.nih_grant_fy2023_2026.admin_ic IS
    'Administering institute in RePORTER, latest fiscal year.';


CREATE VIEW analytics.program_users AS
WITH papers AS (
    SELECT DISTINCT ON (h.program, k.paper_id)
           h.program, k.paper_id, e.pmid, e.pmcid, e.pub_year, e.title,
           e.record -> 'journalInfo' -> 'journal' ->> 'title' AS journal,
           e.pmcid IS NOT NULL AND e.record ->> 'isOpenAccess' = 'Y' AS open_access
    FROM (SELECT DISTINCT program, source, epmc_id FROM raw.program_user_hits) h
    JOIN raw.epmc_papers e USING (source, epmc_id)
    CROSS JOIN LATERAL (
        SELECT CASE WHEN e.pmid IS NOT NULL THEN 'pmid:' || e.pmid
                    ELSE 'epmc:' || e.source || ':' || e.epmc_id END AS paper_id
    ) k
    ORDER BY h.program, k.paper_id, e.source = 'MED' DESC
),
cfde_cores AS (
    SELECT DISTINCT core_project_number FROM raw.reporter_projects
),
funding AS (
    SELECT g.paper_id,
           array_agg(DISTINCT g.ic ORDER BY g.ic)     AS funding_ics,
           bool_or(g.via = 'epmc')                    AS nih_funded_epmc,
           bool_or(c.core_project_number IS NOT NULL) AS cfde_grant
    FROM raw.paper_nih_grants g
    LEFT JOIN cfde_cores c ON c.core_project_number = g.core_project_number
    GROUP BY g.paper_id
),
base AS (
    SELECT p.program,
           pr.name                                               AS program_name,
           p.paper_id,
           p.pmid,
           p.pmcid,
           p.pub_year,
           p.title,
           p.journal,
           p.open_access,
           COALESCE(u.label, 'unclear')                          AS label,
           u.method,
           u.confidence,
           u.sentence,
           u.sections,
           u.cues,
           COALESCE(u.has_fulltext, FALSE)                       AS has_fulltext,
           u.fulltext_source,
           COALESCE('not_sampled' = ANY (u.cues), FALSE)         AS not_sampled,
           u.team_grants,
           f.paper_id IS NOT NULL                                AS nih_funded,
           COALESCE(f.nih_funded_epmc, FALSE)                    AS nih_funded_epmc,
           COALESCE(f.cfde_grant, FALSE)
               OR EXISTS (SELECT 1 FROM raw.reporter_publications rp
                          WHERE rp.pmid::TEXT = p.pmid)          AS cfde_awardee,
           f.funding_ics,
           u.fetched_at                                          AS data_refreshed_at
    FROM papers p
    JOIN raw.program_user_programs pr USING (program)
    LEFT JOIN raw.program_users u ON u.program = p.program AND u.paper_id = p.paper_id
    LEFT JOIN funding f ON f.paper_id = p.paper_id
)
SELECT b.*,
       b.label = 'uses' AND b.nih_funded AND NOT b.cfde_awardee AS is_user
FROM base b;
COMMENT ON VIEW analytics.program_users IS
    'One row per (Common Fund program, paper naming it in Methods, 2023-2026, no preprints) with '
    'the use label, the sentence it rests on, and NIH funding. is_user = label uses AND NIH-funded '
    'AND not a CFDE-award paper: the benchmark''s "users". Labels are heuristic-v1 unless method '
    'says otherwise.';
COMMENT ON COLUMN analytics.program_users.open_access IS
    'Europe PMC isOpenAccess = Y with a PMCID: the only papers whose full text can be read.';
COMMENT ON COLUMN analytics.program_users.label IS
    'uses | deposit | cites_only | program_team | unclear (unclear includes no open full text '
    'and papers outside a full-text sample; see has_fulltext, not_sampled and cues).';
COMMENT ON COLUMN analytics.program_users.not_sampled IS
    'Open-access paper left out of the program''s fixed full-text sample (programs.yaml '
    'fulltext_sample, GTEx); its use is estimated, not labeled.';
COMMENT ON COLUMN analytics.program_users.nih_funded IS
    'Paper acknowledges at least one NIH award (Europe PMC grantsList or RePORTER link).';
COMMENT ON COLUMN analytics.program_users.nih_funded_epmc IS
    'NIH award in the Europe PMC grantsList (the benchmark''s only source of grants).';
COMMENT ON COLUMN analytics.program_users.cfde_awardee IS
    'Paper acknowledges a CFDE award (raw.reporter_projects) or is a RePORTER-linked CFDE '
    'publication. Excluded from users, as in the benchmark.';
COMMENT ON COLUMN analytics.program_users.funding_ics IS
    'Institutes of the NIH awards the paper acknowledges (raw.paper_nih_grants.ic).';
COMMENT ON COLUMN analytics.program_users.is_user IS
    'Counted as a user paper: label uses, NIH-funded, not a CFDE-award paper.';


CREATE VIEW analytics.program_user_grants AS
SELECT u.program,
       u.paper_id,
       u.pmid,
       u.not_sampled,
       g.grant_key,
       g.core_project_number,
       g.activity_code,
       g.ic,
       g.mechanism_class,
       a.award_amount_fy2023_2026,
       a.core_project_number IS NOT NULL            AS active_fy2023_2026,
       a.admin_ic,
       a.project_title,
       a.organization,
       array_agg(DISTINCT g.via ORDER BY g.via)     AS via
FROM analytics.program_users u
JOIN raw.paper_nih_grants g ON g.paper_id = u.paper_id
LEFT JOIN analytics.nih_grant_fy2023_2026 a ON a.core_project_number = g.core_project_number
WHERE u.is_user OR (u.not_sampled AND u.nih_funded AND NOT u.cfde_awardee)
GROUP BY u.program, u.paper_id, u.pmid, u.not_sampled, g.grant_key, g.core_project_number,
         g.activity_code, g.ic, g.mechanism_class, a.award_amount_fy2023_2026,
         a.core_project_number, a.admin_ic, a.project_title, a.organization;
COMMENT ON VIEW analytics.program_user_grants IS
    'NIH awards acknowledged by user papers (analytics.program_users.is_user), one row per '
    '(program, paper, grant); plus, flagged not_sampled, the awards of NIH-funded papers outside a '
    'program''s full-text sample (GTEx), which give the benchmark''s high-end dollars. '
    'award_amount_fy2023_2026 repeats on every paper citing the grant: de-duplicate on grant_key '
    'before summing (the rollups do).';
COMMENT ON COLUMN analytics.program_user_grants.not_sampled IS
    'The paper is outside the program''s full-text sample, so not a checked user.';
COMMENT ON COLUMN analytics.program_user_grants.ic IS
    'Institute from the grant number (the administering institute); Intramural for Z* awards.';
COMMENT ON COLUMN analytics.program_user_grants.active_fy2023_2026 IS
    'The grant had an award in FY2023-2026 (RePORTER).';
COMMENT ON COLUMN analytics.program_user_grants.via IS
    'Where the paper-grant link came from: epmc (grantsList) and/or reporter (publication link).';


CREATE VIEW analytics.program_users_by_ic AS
WITH scale AS (
    -- Programs with a full-text sample: users per checked paper, applied to the open-access pool.
    SELECT program,
           CASE WHEN bool_or(not_sampled)
                THEN count(*) FILTER (WHERE open_access AND nih_funded AND NOT cfde_awardee)::NUMERIC
                     / NULLIF(count(*) FILTER (WHERE has_fulltext AND nih_funded AND NOT cfde_awardee), 0)
                ELSE 1 END AS factor
    FROM analytics.program_users GROUP BY program
),
grants AS (
    SELECT DISTINCT program, ic, grant_key, mechanism_class, active_fy2023_2026, not_sampled,
           award_amount_fy2023_2026 AS award
    FROM analytics.program_user_grants
    UNION ALL
    SELECT DISTINCT 'All programs', ic, grant_key, mechanism_class, active_fy2023_2026,
           not_sampled, award_amount_fy2023_2026
    FROM analytics.program_user_grants
),
papers AS (
    SELECT program, ic, count(DISTINCT paper_id) AS user_papers
    FROM analytics.program_user_grants WHERE NOT not_sampled GROUP BY program, ic
    UNION ALL
    SELECT 'All programs', ic, count(DISTINCT (program, paper_id))
    FROM analytics.program_user_grants WHERE NOT not_sampled GROUP BY ic
),
-- A grant cited by both a checked user and an unsampled paper appears twice in `grants`;
-- the users-only figures take the checked rows, the incl_unsampled figures each grant once.
users_only AS (
    SELECT program, ic,
           count(DISTINCT grant_key) FILTER (WHERE mechanism_class = 'research')                        AS research_grants,
           count(DISTINCT grant_key) FILTER (WHERE mechanism_class = 'research' AND active_fy2023_2026) AS research_grants_active,
           sum(award) FILTER (WHERE mechanism_class = 'research')                                      AS research_award_fy2023_2026,
           count(DISTINCT grant_key)                                                                   AS all_grants,
           sum(award)                                                                                  AS all_award_fy2023_2026
    FROM (SELECT DISTINCT program, ic, grant_key, mechanism_class, active_fy2023_2026, award
          FROM grants WHERE NOT not_sampled) x
    GROUP BY program, ic
),
incl_unsampled AS (
    SELECT program, ic,
           count(*) FILTER (WHERE mechanism_class = 'research') AS research_grants_incl_unsampled,
           sum(award) FILTER (WHERE mechanism_class = 'research') AS research_award_incl_unsampled
    FROM (SELECT DISTINCT program, ic, grant_key, mechanism_class, award FROM grants) x
    GROUP BY program, ic
)
SELECT p.program, p.ic, p.user_papers,
       round(p.user_papers * COALESCE(s.factor, 1))     AS user_papers_est,
       g.research_grants, g.research_grants_active, g.research_award_fy2023_2026,
       g.all_grants, g.all_award_fy2023_2026,
       i.research_grants_incl_unsampled, i.research_award_incl_unsampled
FROM papers p
JOIN users_only g USING (program, ic)
LEFT JOIN incl_unsampled i USING (program, ic)
LEFT JOIN scale s USING (program);
COMMENT ON VIEW analytics.program_users_by_ic IS
    'User papers and the NIH grants behind them, per (program, funding institute); program = '
    '''All programs'' counts each grant once across programs and each paper once per program. '
    'A paper with grants from several institutes counts under each. Dollars are FY2023-2026 '
    'award totals of the acknowledged grants, not money spent on Common Fund data.';
COMMENT ON COLUMN analytics.program_users_by_ic.user_papers IS
    'Checked user papers acknowledging a grant of this institute.';
COMMENT ON COLUMN analytics.program_users_by_ic.user_papers_est IS
    'user_papers scaled to the open-access NIH-funded pool for programs read from a sample '
    '(GTEx); equal to user_papers otherwise. Not meaningful on the All programs row.';
COMMENT ON COLUMN analytics.program_users_by_ic.research_grants IS
    'Distinct research project grants (R01, R21, R35, U01, U19, P01, DP*, R00, ...) acknowledged '
    'by checked user papers.';
COMMENT ON COLUMN analytics.program_users_by_ic.research_grants_active IS
    'Of those, grants with an award in FY2023-2026.';
COMMENT ON COLUMN analytics.program_users_by_ic.research_award_fy2023_2026 IS
    'FY2023-2026 award total of those research grants, each grant once (the low end for GTEx).';
COMMENT ON COLUMN analytics.program_users_by_ic.research_award_incl_unsampled IS
    'Same, adding grants of NIH-funded papers outside the full-text sample (the benchmark''s high '
    'end for GTEx); equal to research_award_fy2023_2026 for fully read programs.';


CREATE VIEW analytics.program_users_summary AS
WITH per_program AS (
    SELECT program,
           count(*)                                                                         AS papers,
           count(*) FILTER (WHERE nih_funded)                                               AS nih_funded,
           count(*) FILTER (WHERE nih_funded_epmc)                                          AS nih_funded_epmc,
           count(*) FILTER (WHERE nih_funded AND cfde_awardee)                              AS cfde_awardee,
           count(*) FILTER (WHERE nih_funded AND NOT cfde_awardee AND open_access)          AS open_access_pool,
           count(*) FILTER (WHERE nih_funded AND NOT cfde_awardee AND has_fulltext)         AS fulltext_read,
           count(*) FILTER (WHERE nih_funded AND NOT cfde_awardee AND not_sampled)          AS not_sampled,
           count(*) FILTER (WHERE is_user)                                                  AS users,
           count(*) FILTER (WHERE nih_funded AND NOT cfde_awardee AND label = 'deposit')      AS excluded_deposit,
           count(*) FILTER (WHERE nih_funded AND NOT cfde_awardee AND label = 'program_team') AS excluded_program_team,
           count(*) FILTER (WHERE nih_funded AND NOT cfde_awardee AND label = 'cites_only')   AS cites_only,
           count(*) FILTER (WHERE nih_funded AND NOT cfde_awardee AND label = 'unclear')      AS unclear
    FROM analytics.program_users GROUP BY program
),
grants AS (
    SELECT DISTINCT program, grant_key, mechanism_class, active_fy2023_2026, not_sampled,
           award_amount_fy2023_2026 AS award
    FROM analytics.program_user_grants
    UNION ALL
    SELECT DISTINCT 'All programs', grant_key, mechanism_class, active_fy2023_2026, not_sampled,
           award_amount_fy2023_2026
    FROM analytics.program_user_grants
),
users_only AS (
    SELECT program,
           count(*) FILTER (WHERE mechanism_class = 'research')                        AS research_grants,
           count(*) FILTER (WHERE mechanism_class = 'research' AND active_fy2023_2026) AS research_grants_active,
           sum(award) FILTER (WHERE mechanism_class = 'research')                      AS research_award_fy2023_2026,
           sum(award)                                                                  AS all_award_fy2023_2026
    FROM (SELECT DISTINCT program, grant_key, mechanism_class, active_fy2023_2026, award
          FROM grants WHERE NOT not_sampled) x
    GROUP BY program
),
incl_unsampled AS (
    SELECT program,
           count(*) FILTER (WHERE mechanism_class = 'research')                        AS research_grants_incl_unsampled,
           count(*) FILTER (WHERE mechanism_class = 'research' AND active_fy2023_2026) AS research_grants_active_incl_unsampled,
           sum(award) FILTER (WHERE mechanism_class = 'research')                      AS research_award_incl_unsampled,
           sum(award)                                                                  AS all_award_incl_unsampled
    FROM (SELECT DISTINCT program, grant_key, mechanism_class, active_fy2023_2026, award
          FROM grants) x
    GROUP BY program
),
programs AS (
    SELECT p.*,
           round(p.users::NUMERIC / NULLIF(p.fulltext_read, 0), 3) AS use_rate,
           CASE WHEN p.not_sampled > 0
                THEN round(p.users::NUMERIC / NULLIF(p.fulltext_read, 0) * p.open_access_pool)
                ELSE p.users END                                   AS users_est
    FROM per_program p
)
SELECT p.*, g.research_grants, g.research_grants_active, g.research_award_fy2023_2026,
       g.all_award_fy2023_2026, i.research_grants_incl_unsampled,
       i.research_grants_active_incl_unsampled, i.research_award_incl_unsampled,
       i.all_award_incl_unsampled
FROM programs p
LEFT JOIN users_only g USING (program)
LEFT JOIN incl_unsampled i USING (program)
UNION ALL
SELECT 'All programs', sum(papers), sum(nih_funded), sum(nih_funded_epmc), sum(cfde_awardee),
       sum(open_access_pool), sum(fulltext_read), sum(not_sampled), sum(users),
       sum(excluded_deposit), sum(excluded_program_team), sum(cites_only), sum(unclear), NULL,
       sum(users_est), g.research_grants, g.research_grants_active, g.research_award_fy2023_2026,
       g.all_award_fy2023_2026, i.research_grants_incl_unsampled,
       i.research_grants_active_incl_unsampled, i.research_award_incl_unsampled,
       i.all_award_incl_unsampled
FROM programs
CROSS JOIN (SELECT * FROM users_only WHERE program = 'All programs') g
CROSS JOIN (SELECT * FROM incl_unsampled WHERE program = 'All programs') i
GROUP BY g.research_grants, g.research_grants_active, g.research_award_fy2023_2026,
         g.all_award_fy2023_2026, i.research_grants_incl_unsampled,
         i.research_grants_active_incl_unsampled, i.research_award_incl_unsampled,
         i.all_award_incl_unsampled;
COMMENT ON VIEW analytics.program_users_summary IS
    'The benchmark''s Table 1: per program, papers naming it in Methods (2023-2026), NIH-funded '
    'papers, users, exclusions, and the research / all grants behind the users with FY2023-2026 '
    'dollars. Paper counts on the ''All programs'' row are summed over programs (a paper naming '
    'two programs counts twice, as in the benchmark); grants are counted once.';
COMMENT ON COLUMN analytics.program_users_summary.nih_funded_epmc IS
    'NIH-funded by the Europe PMC grantsList alone (the benchmark''s definition); nih_funded adds '
    'RePORTER publication links.';
COMMENT ON COLUMN analytics.program_users_summary.open_access_pool IS
    'NIH-funded, non-CFDE papers with open-access full text in Europe PMC: the papers that can be '
    'labeled.';
COMMENT ON COLUMN analytics.program_users_summary.fulltext_read IS
    'Of those, papers whose full text was read and labeled (all, or the sample for GTEx).';
COMMENT ON COLUMN analytics.program_users_summary.not_sampled IS
    'Open-access pool papers left out of the program''s full-text sample.';
COMMENT ON COLUMN analytics.program_users_summary.cfde_awardee IS
    'NIH-funded papers that acknowledge a CFDE award; excluded before counting users.';
COMMENT ON COLUMN analytics.program_users_summary.use_rate IS
    'users / fulltext_read.';
COMMENT ON COLUMN analytics.program_users_summary.users_est IS
    'users, or for sampled programs use_rate x open_access_pool.';
COMMENT ON COLUMN analytics.program_users_summary.excluded_deposit IS
    'NIH-funded, non-CFDE papers labeled deposit (put their own data in; no use cue).';
COMMENT ON COLUMN analytics.program_users_summary.excluded_program_team IS
    'NIH-funded, non-CFDE papers acknowledging the program''s own grants.';
COMMENT ON COLUMN analytics.program_users_summary.research_award_fy2023_2026 IS
    'FY2023-2026 award total of the research grants behind checked user papers, each grant once.';
COMMENT ON COLUMN analytics.program_users_summary.research_award_incl_unsampled IS
    'Same, adding grants of NIH-funded papers outside the full-text sample (benchmark high end).';


CREATE VIEW analytics.program_deposits AS
WITH c2m2 AS MATERIALIZED (  -- computed once, not per deposit row
    SELECT DISTINCT identifier FROM analytics.c2m2_dataset_ids
),
text_deposits AS (
    SELECT u.program, u.paper_id, u.pmid, u.pmcid, 'text' AS via,
           u.label = 'program_team' AS program_team
    FROM raw.program_users u
    -- A "uses" paper with a mixed or availability sentence is usually a reuser saying where
    -- the data are (GTEx: "available from the GTEx portal"), so only deposit labels, program-
    -- team papers with a deposit cue, and identifier-level deposits count.
    WHERE (u.label = 'deposit'
           OR 'dataset_mentions_deposit' = ANY (u.cues)
           OR (u.label = 'program_team'
               AND u.cues && ARRAY['deposit_sentence', 'mixed_sentence']))
      AND EXISTS (SELECT 1 FROM raw.program_user_hits h
                  WHERE h.program = u.program AND h.source = u.source AND h.epmc_id = u.epmc_id)
),
mention_deposits AS (
    SELECT pr.program, COALESCE('pmid:' || m.pmid, 'epmc:PMC:' || m.pmcid) AS paper_id,
           m.pmid, m.pmcid, 'dataset_mentions' AS via,
           array_agg(DISTINCT m.identifier ORDER BY m.identifier) AS identifiers
    FROM raw.dataset_mentions m
    JOIN raw.program_user_programs pr ON pr.resource = m.resource
    WHERE m.relation = 'deposit'
    GROUP BY pr.program, m.pmid, m.pmcid
),
deposits AS (
    SELECT x.program, x.paper_id, max(x.pmid) AS pmid, max(x.pmcid) AS pmcid,
           array_agg(DISTINCT x.via ORDER BY x.via) AS via, bool_or(x.program_team) AS program_team
    FROM (
        SELECT program, paper_id, pmid, pmcid, via, program_team FROM text_deposits
        UNION ALL
        SELECT program, paper_id, pmid, pmcid, via, FALSE FROM mention_deposits
    ) x
    GROUP BY x.program, x.paper_id
),
funding AS (
    SELECT g.paper_id, array_agg(DISTINCT g.ic ORDER BY g.ic) AS funding_ics,
           bool_or(g.core_project_number IN (SELECT core_project_number FROM raw.reporter_projects))
               AS cfde_grant
    FROM raw.paper_nih_grants g GROUP BY g.paper_id
)
SELECT d.program,
       d.paper_id,
       d.pmid,
       d.pmcid,
       e.pub_year,
       e.title,
       d.via,
       md.identifiers,
       (SELECT count(*) FROM unnest(md.identifiers) i
        WHERE i IN (SELECT identifier FROM c2m2))                         AS identifiers_in_c2m2,
       d.program_team,
       la.au ->> 'fullName'                                               AS last_author,
       graph.person_key(la.au ->> 'lastName', la.au ->> 'firstName')      AS last_author_key,
       CASE WHEN la.au -> 'authorId' ->> 'type' = 'ORCID'
            THEN la.au -> 'authorId' ->> 'value' END                      AS last_author_orcid,
       aff.affiliation                                                    AS last_author_affiliation,
       COALESCE(r.ror_name, graph.org_name(aff.affiliation))              AS institution,
       r.ror_id,
       COALESCE(r.country, graph.org_country(aff.affiliation))            AS country,
       f.paper_id IS NOT NULL                                             AS nih_funded,
       COALESCE(f.cfde_grant, FALSE)                                      AS cfde_awardee,
       f.funding_ics
FROM deposits d
LEFT JOIN mention_deposits md ON md.program = d.program AND md.paper_id = d.paper_id
LEFT JOIN LATERAL (
    SELECT c.pub_year, c.title, c.record FROM (
        SELECT ep.*, 0 AS pref FROM raw.epmc_papers ep WHERE ep.pmid = d.pmid
        UNION ALL
        SELECT ep.*, 1 FROM raw.epmc_papers ep WHERE ep.pmcid = d.pmcid
    ) c
    ORDER BY c.pref, c.source = 'MED' DESC LIMIT 1
) e ON TRUE
LEFT JOIN LATERAL (
    SELECT a.au FROM jsonb_array_elements(COALESCE(e.record -> 'authorList' -> 'author', '[]'))
                     WITH ORDINALITY a(au, n)
    ORDER BY a.n DESC LIMIT 1
) la ON TRUE
LEFT JOIN LATERAL (
    SELECT la.au -> 'authorAffiliationDetailsList' -> 'authorAffiliation' -> 0 ->> 'affiliation'
               AS affiliation
) aff ON TRUE
LEFT JOIN raw.ror_affiliation_match r ON r.affiliation = aff.affiliation AND r.chosen
LEFT JOIN funding f ON f.paper_id = d.paper_id;
COMMENT ON VIEW analytics.program_deposits IS
    'Papers that deposited their own data into a Common Fund program''s repository, one row per '
    '(program, paper): from the full-text label (label deposit, or a program-team paper with a '
    'deposit / mixed sentence naming the program) and from raw.dataset_mentions (relation '
    'deposit for the program''s resource). Depositors are described by the last author.';
COMMENT ON COLUMN analytics.program_deposits.via IS
    'text (a sentence naming the program reads as a deposit) and/or dataset_mentions (an '
    'identifier of the program''s repository in a deposit context).';
COMMENT ON COLUMN analytics.program_deposits.identifiers IS
    'Deposited dataset identifiers (canonical form, raw.dataset_mentions), when known.';
COMMENT ON COLUMN analytics.program_deposits.identifiers_in_c2m2 IS
    'How many of the identifiers match a C2M2 record (analytics.c2m2_dataset_ids).';
COMMENT ON COLUMN analytics.program_deposits.institution IS
    'Last author''s institution: ROR name when ROR matched the affiliation, else the heuristic '
    'graph.org_name().';
COMMENT ON COLUMN analytics.program_deposits.nih_funded IS
    'Paper acknowledges an NIH award. NOT nih_funded = deposit from a group without NIH (or '
    'CFDE) funding.';


CREATE VIEW analytics.program_deposits_rollup AS
WITH d AS MATERIALIZED (SELECT * FROM analytics.program_deposits),
c2m2 AS MATERIALIZED (SELECT DISTINCT identifier FROM analytics.c2m2_dataset_ids),
base AS (
    SELECT program, pub_year, GROUPING(pub_year) = 1                AS all_years,
           count(*)                                               AS deposit_papers,
           count(*) FILTER (WHERE program_team)                   AS program_team_papers,
           count(DISTINCT last_author_key)                        AS last_authors,
           count(DISTINCT COALESCE(ror_id, institution))          AS institutions,
           count(DISTINCT country)                                AS countries,
           count(*) FILTER (WHERE NOT nih_funded)                 AS no_nih_funding_papers,
           round(avg((NOT nih_funded)::INT), 3)                   AS share_no_nih_funding
    FROM d GROUP BY GROUPING SETS ((program, pub_year), (program))
),
ics AS (
    SELECT program, pub_year, GROUPING(pub_year) = 1 AS all_years, count(DISTINCT ic) AS funding_ics
    FROM d, unnest(COALESCE(d.funding_ics, '{}')) ic
    GROUP BY GROUPING SETS ((program, pub_year), (program))
),
datasets AS (
    SELECT program, pub_year, GROUPING(pub_year) = 1 AS all_years, count(DISTINCT i) AS datasets,
           count(DISTINCT i) FILTER (WHERE i IN (SELECT identifier FROM c2m2))
               AS datasets_in_c2m2
    FROM d, unnest(COALESCE(d.identifiers, '{}')) i
    GROUP BY GROUPING SETS ((program, pub_year), (program))
)
SELECT b.program, b.pub_year, b.all_years, b.deposit_papers, b.program_team_papers, b.last_authors,
       b.institutions, b.countries, COALESCE(i.funding_ics, 0) AS funding_ics,
       b.no_nih_funding_papers, b.share_no_nih_funding,
       COALESCE(s.datasets, 0) AS datasets, COALESCE(s.datasets_in_c2m2, 0) AS datasets_in_c2m2
FROM base b
LEFT JOIN ics i ON i.program = b.program AND i.all_years = b.all_years
                 AND i.pub_year IS NOT DISTINCT FROM b.pub_year
LEFT JOIN datasets s ON s.program = b.program AND s.all_years = b.all_years
                      AND s.pub_year IS NOT DISTINCT FROM b.pub_year;
COMMENT ON VIEW analytics.program_deposits_rollup IS
    'Deposits into Common Fund repositories per program and publication year (all_years = one row '
    'over every year): papers, distinct depositors (last authors), institutions, countries and '
    'funding institutes, the share from groups with no NIH funding, and datasets (matched to '
    'C2M2). Text deposits are 2023-2026 (the program queries); raw.dataset_mentions deposits '
    'are any year.';
COMMENT ON COLUMN analytics.program_deposits_rollup.all_years IS
    'TRUE on the per-program total row; pub_year is then NULL. pub_year NULL with all_years FALSE '
    'is papers of unknown year.';
COMMENT ON COLUMN analytics.program_deposits_rollup.share_no_nih_funding IS
    'Fraction of deposit papers that acknowledge no NIH award (so no CFDE award either).';
COMMENT ON COLUMN analytics.program_deposits_rollup.datasets_in_c2m2 IS
    'Deposited identifiers that match a C2M2 record.';
