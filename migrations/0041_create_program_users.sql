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
    'all | nih_funded: which open-access papers had full text read (GTEx: NIH-funded only).';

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
    'UL1, S10, R24, ...) | training (T*, F*, K*, R25, D43, ...) | other (OT2, R13, X01, '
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
    'program_users papers. Parent records only (no subproject_id), so award_amount sums to the '
    'grant total without double-counting P01/U54 components.';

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
    'no_fulltext, no_text_match.';
COMMENT ON COLUMN raw.program_users.sentence IS
    'The sentence the label rests on (first use / deposit / Methods sentence naming the program).';
COMMENT ON COLUMN raw.program_users.context IS
    'Every non-reference sentence naming the program, joined by " || ".';
COMMENT ON COLUMN raw.program_users.confidence IS 'Classifier confidence; NULL for heuristic-v1.';
COMMENT ON COLUMN raw.program_users.team_grants IS
    'The program''s own grants (raw.program_team_grants) the paper acknowledges.';

-- ---------------------------------------------------------------- analytics

CREATE OR REPLACE VIEW analytics.nih_grant_fy2023_2026 AS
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
    'award (total cost, parent records) over those years. A grant absent here had no FY2023-2026 '
    'award. FY2026 is incomplete in RePORTER.';
COMMENT ON COLUMN analytics.nih_grant_fy2023_2026.award_amount_fy2023_2026 IS
    'Sum of RePORTER award_amount (direct + indirect) over FY2023-2026 parent records.';
COMMENT ON COLUMN analytics.nih_grant_fy2023_2026.admin_ic IS
    'Administering institute in RePORTER, latest fiscal year.';


CREATE OR REPLACE VIEW analytics.program_users AS
WITH papers AS (
    SELECT DISTINCT ON (h.program, k.paper_id)
           h.program, k.paper_id, e.pmid, e.pmcid, e.pub_year, e.title,
           e.record -> 'journalInfo' -> 'journal' ->> 'title' AS journal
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
           array_agg(DISTINCT g.ic ORDER BY g.ic)  AS funding_ics,
           bool_or(c.core_project_number IS NOT NULL) AS cfde_grant
    FROM raw.paper_nih_grants g
    LEFT JOIN cfde_cores c ON c.core_project_number = g.core_project_number
    GROUP BY g.paper_id
)
SELECT p.program,
       pr.name                                               AS program_name,
       p.paper_id,
       p.pmid,
       p.pmcid,
       p.pub_year,
       p.title,
       p.journal,
       COALESCE(u.label, 'unclear')                          AS label,
       u.method,
       u.confidence,
       u.sentence,
       u.sections,
       u.cues,
       COALESCE(u.has_fulltext, FALSE)                       AS has_fulltext,
       u.team_grants,
       f.paper_id IS NOT NULL                                AS nih_funded,
       COALESCE(f.cfde_grant, FALSE)
           OR EXISTS (SELECT 1 FROM raw.reporter_publications rp
                      WHERE rp.pmid::TEXT = p.pmid)          AS cfde_awardee,
       f.funding_ics,
       u.label = 'uses' AND f.paper_id IS NOT NULL
           AND NOT (COALESCE(f.cfde_grant, FALSE)
                    OR EXISTS (SELECT 1 FROM raw.reporter_publications rp
                               WHERE rp.pmid::TEXT = p.pmid)) AS is_user,
       u.fetched_at                                          AS data_refreshed_at
FROM papers p
JOIN raw.program_user_programs pr USING (program)
LEFT JOIN raw.program_users u ON u.program = p.program AND u.paper_id = p.paper_id
LEFT JOIN funding f ON f.paper_id = p.paper_id;
COMMENT ON VIEW analytics.program_users IS
    'One row per (Common Fund program, paper naming it in Methods, 2023-2026, no preprints) with '
    'the use label, the sentence it rests on, and NIH funding. is_user = label uses AND NIH-funded '
    'AND not a CFDE-award paper: the benchmark''s "users". Labels are heuristic-v1 unless method '
    'says otherwise.';
COMMENT ON COLUMN analytics.program_users.label IS
    'uses | deposit | cites_only | program_team | unclear (unclear includes no open full text; '
    'see has_fulltext and cues).';
COMMENT ON COLUMN analytics.program_users.nih_funded IS
    'Paper acknowledges at least one NIH award (Europe PMC grantsList or RePORTER link).';
COMMENT ON COLUMN analytics.program_users.cfde_awardee IS
    'Paper acknowledges a CFDE award (raw.reporter_projects) or is a RePORTER-linked CFDE '
    'publication. Excluded from users, as in the benchmark.';
COMMENT ON COLUMN analytics.program_users.funding_ics IS
    'Institutes of the NIH awards the paper acknowledges (raw.paper_nih_grants.ic).';
COMMENT ON COLUMN analytics.program_users.is_user IS
    'Counted as a user paper: label uses, NIH-funded, not a CFDE-award paper.';


CREATE OR REPLACE VIEW analytics.program_user_grants AS
SELECT u.program,
       u.paper_id,
       u.pmid,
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
WHERE u.is_user
GROUP BY u.program, u.paper_id, u.pmid, g.grant_key, g.core_project_number, g.activity_code,
         g.ic, g.mechanism_class, a.award_amount_fy2023_2026, a.core_project_number, a.admin_ic,
         a.project_title, a.organization;
COMMENT ON VIEW analytics.program_user_grants IS
    'NIH awards acknowledged by user papers (analytics.program_users.is_user), one row per '
    '(program, paper, grant). award_amount_fy2023_2026 repeats on every paper citing the grant: '
    'de-duplicate on grant_key before summing (analytics.program_users_by_ic does).';
COMMENT ON COLUMN analytics.program_user_grants.ic IS
    'Institute from the grant number (the administering institute); Intramural for Z* awards.';
COMMENT ON COLUMN analytics.program_user_grants.active_fy2023_2026 IS
    'The grant had an award in FY2023-2026 (RePORTER).';
COMMENT ON COLUMN analytics.program_user_grants.via IS
    'Where the paper-grant link came from: epmc (grantsList) and/or reporter (publication link).';


CREATE OR REPLACE VIEW analytics.program_users_by_ic AS
WITH grants AS (
    SELECT DISTINCT program, ic, grant_key, mechanism_class, active_fy2023_2026,
           award_amount_fy2023_2026 AS award
    FROM analytics.program_user_grants
    UNION ALL
    SELECT DISTINCT 'All programs', ic, grant_key, mechanism_class, active_fy2023_2026,
           award_amount_fy2023_2026
    FROM analytics.program_user_grants
),
papers AS (
    SELECT program, ic, count(DISTINCT paper_id) AS user_papers
    FROM analytics.program_user_grants GROUP BY program, ic
    UNION ALL
    SELECT 'All programs', ic, count(DISTINCT (program, paper_id))
    FROM analytics.program_user_grants GROUP BY ic
),
by_grant AS (
    SELECT program, ic,
           count(*) FILTER (WHERE mechanism_class = 'research')                         AS research_grants,
           count(*) FILTER (WHERE mechanism_class = 'research' AND active_fy2023_2026)  AS research_grants_active,
           sum(award) FILTER (WHERE mechanism_class = 'research')                       AS research_award_fy2023_2026,
           count(*)                                                                     AS all_grants,
           sum(award)                                                                   AS all_award_fy2023_2026,
           sum(award) FILTER (WHERE mechanism_class = 'center')                         AS center_award_fy2023_2026,
           sum(award) FILTER (WHERE mechanism_class = 'training')                       AS training_award_fy2023_2026,
           sum(award) FILTER (WHERE mechanism_class = 'other')                          AS other_award_fy2023_2026
    FROM grants GROUP BY program, ic
)
SELECT p.program, p.ic, p.user_papers, g.research_grants, g.research_grants_active,
       g.research_award_fy2023_2026, g.all_grants, g.all_award_fy2023_2026,
       g.center_award_fy2023_2026, g.training_award_fy2023_2026, g.other_award_fy2023_2026
FROM papers p
JOIN by_grant g USING (program, ic);
COMMENT ON VIEW analytics.program_users_by_ic IS
    'User papers and the NIH grants behind them, per (program, funding institute); program = '
    '''All programs'' counts each grant once across programs and each paper once per program. '
    'A paper with grants from several institutes counts under each. Dollars are FY2023-2026 '
    'award totals of the acknowledged grants, not money spent on Common Fund data.';
COMMENT ON COLUMN analytics.program_users_by_ic.research_grants IS
    'Distinct research project grants (R01, R21, R35, U01, U19, P01, DP*, R00, ...) acknowledged.';
COMMENT ON COLUMN analytics.program_users_by_ic.research_grants_active IS
    'Of those, grants with an award in FY2023-2026.';
COMMENT ON COLUMN analytics.program_users_by_ic.research_award_fy2023_2026 IS
    'FY2023-2026 award total of the research grants, each grant once.';


CREATE OR REPLACE VIEW analytics.program_users_summary AS
WITH per_program AS (
    SELECT program,
           count(*)                                                                    AS papers,
           count(*) FILTER (WHERE nih_funded)                                          AS nih_funded,
           count(*) FILTER (WHERE nih_funded AND has_fulltext)                         AS nih_funded_fulltext,
           count(*) FILTER (WHERE nih_funded AND cfde_awardee)                         AS cfde_awardee,
           count(*) FILTER (WHERE is_user)                                             AS users,
           count(*) FILTER (WHERE nih_funded AND NOT cfde_awardee AND label = 'deposit')      AS excluded_deposit,
           count(*) FILTER (WHERE nih_funded AND NOT cfde_awardee AND label = 'program_team') AS excluded_program_team,
           count(*) FILTER (WHERE nih_funded AND NOT cfde_awardee AND label = 'cites_only')   AS cites_only,
           count(*) FILTER (WHERE nih_funded AND NOT cfde_awardee AND label = 'unclear')      AS unclear
    FROM analytics.program_users GROUP BY program
    UNION ALL
    SELECT 'All programs', count(*), count(*) FILTER (WHERE nih_funded),
           count(*) FILTER (WHERE nih_funded AND has_fulltext),
           count(*) FILTER (WHERE nih_funded AND cfde_awardee),
           count(*) FILTER (WHERE is_user),
           count(*) FILTER (WHERE nih_funded AND NOT cfde_awardee AND label = 'deposit'),
           count(*) FILTER (WHERE nih_funded AND NOT cfde_awardee AND label = 'program_team'),
           count(*) FILTER (WHERE nih_funded AND NOT cfde_awardee AND label = 'cites_only'),
           count(*) FILTER (WHERE nih_funded AND NOT cfde_awardee AND label = 'unclear')
    FROM analytics.program_users
),
grants AS (
    SELECT DISTINCT program, grant_key, mechanism_class, active_fy2023_2026,
           award_amount_fy2023_2026 AS award
    FROM analytics.program_user_grants
    UNION ALL
    SELECT DISTINCT 'All programs', grant_key, mechanism_class, active_fy2023_2026,
           award_amount_fy2023_2026
    FROM analytics.program_user_grants
),
by_grant AS (
    SELECT program,
           count(*) FILTER (WHERE mechanism_class = 'research')                        AS research_grants,
           count(*) FILTER (WHERE mechanism_class = 'research' AND active_fy2023_2026) AS research_grants_active,
           sum(award) FILTER (WHERE mechanism_class = 'research')                      AS research_award_fy2023_2026,
           sum(award)                                                                  AS all_award_fy2023_2026
    FROM grants GROUP BY program
)
SELECT p.*, g.research_grants, g.research_grants_active, g.research_award_fy2023_2026,
       g.all_award_fy2023_2026
FROM per_program p
LEFT JOIN by_grant g USING (program);
COMMENT ON VIEW analytics.program_users_summary IS
    'The benchmark''s Table 1: per program, papers naming it in Methods (2023-2026), NIH-funded '
    'papers, users, exclusions, and the research / all grants behind the users with FY2023-2026 '
    'dollars. The ''All programs'' row counts each grant once.';
COMMENT ON COLUMN analytics.program_users_summary.nih_funded_fulltext IS
    'NIH-funded papers with open full text in Europe PMC (the only ones that can be labeled).';
COMMENT ON COLUMN analytics.program_users_summary.cfde_awardee IS
    'NIH-funded papers that acknowledge a CFDE award; excluded before counting users.';
COMMENT ON COLUMN analytics.program_users_summary.excluded_deposit IS
    'NIH-funded, non-CFDE papers labeled deposit (put their own data in; no use cue).';
COMMENT ON COLUMN analytics.program_users_summary.excluded_program_team IS
    'NIH-funded, non-CFDE papers acknowledging the program''s own grants.';


CREATE OR REPLACE VIEW analytics.program_deposits AS
WITH text_deposits AS (
    SELECT u.program, u.paper_id, u.pmid, u.pmcid, 'text' AS via,
           u.label = 'program_team' AS program_team
    FROM raw.program_users u
    WHERE (u.label = 'deposit'
           OR u.cues && ARRAY['deposit_sentence', 'mixed_sentence', 'dataset_mentions_deposit'])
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
        WHERE i IN (SELECT identifier FROM analytics.c2m2_dataset_ids))   AS identifiers_in_c2m2,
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
    '(program, paper): from the full-text label (deposit / mixed sentences naming the program, '
    'including program-team papers) and from raw.dataset_mentions (relation deposit for the '
    'program''s resource). Depositors are described by the last author.';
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


CREATE OR REPLACE VIEW analytics.program_deposits_rollup AS
WITH d AS (SELECT * FROM analytics.program_deposits),
base AS (
    SELECT program, pub_year,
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
    SELECT program, pub_year, count(DISTINCT ic) AS funding_ics
    FROM d, unnest(COALESCE(d.funding_ics, '{}')) ic
    GROUP BY GROUPING SETS ((program, pub_year), (program))
),
datasets AS (
    SELECT program, pub_year, count(DISTINCT i) AS datasets,
           count(DISTINCT i) FILTER (WHERE i IN (SELECT identifier FROM analytics.c2m2_dataset_ids))
               AS datasets_in_c2m2
    FROM d, unnest(COALESCE(d.identifiers, '{}')) i
    GROUP BY GROUPING SETS ((program, pub_year), (program))
)
SELECT b.program, b.pub_year, b.deposit_papers, b.program_team_papers, b.last_authors,
       b.institutions, b.countries, COALESCE(i.funding_ics, 0) AS funding_ics,
       b.no_nih_funding_papers, b.share_no_nih_funding,
       COALESCE(s.datasets, 0) AS datasets, COALESCE(s.datasets_in_c2m2, 0) AS datasets_in_c2m2
FROM base b
LEFT JOIN ics i ON i.program = b.program AND i.pub_year IS NOT DISTINCT FROM b.pub_year
LEFT JOIN datasets s ON s.program = b.program AND s.pub_year IS NOT DISTINCT FROM b.pub_year;
COMMENT ON VIEW analytics.program_deposits_rollup IS
    'Deposits into Common Fund repositories per program and publication year (pub_year NULL = all '
    'years): papers, distinct depositors (last authors), institutions, countries and funding '
    'institutes, the share from groups with no NIH funding, and datasets (matched to C2M2).';
COMMENT ON COLUMN analytics.program_deposits_rollup.share_no_nih_funding IS
    'Fraction of deposit papers that acknowledge no NIH award (so no CFDE award either).';
COMMENT ON COLUMN analytics.program_deposits_rollup.datasets_in_c2m2 IS
    'Deposited identifiers that match a C2M2 record.';
