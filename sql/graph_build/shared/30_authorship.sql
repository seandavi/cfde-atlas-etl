-- graph.v_authorship: one row per (paper, author position); Europe PMC wins over iCite.
-- person: person:orcid:<ORCID> when the record has one, else the name key (#113);
-- name_key: always the name key, for same_as and coauthor matching.
CREATE OR REPLACE TEMP TABLE authorship AS
WITH icite AS (
    SELECT 'pmid:' || pmid AS paper, ord::INT AS position, n_authors,
           person_key(au ->> 'lastName', au ->> 'firstName') AS person, NULL::VARCHAR AS orcid,
           au -> 'affiliations' ->> 0 AS affiliation, 1 AS pref, source, fetched_at
    FROM (
        SELECT pmid, src AS source, fetched_at, json_array_length(authors)::INT AS n_authors,
               unnest(CAST(authors AS JSON[])) AS au,
               generate_subscripts(CAST(authors AS JSON[]), 1) AS ord
        FROM (SELECT pmid, source -> 'authors' AS authors, 'icite' AS src, fetched_at FROM pg.raw.icite
              UNION ALL
              SELECT pmid, source -> 'authors', 'icite_citing', fetched_at FROM pg.raw.icite_citing_pubs)
    )
),
epmc AS (
    SELECT paper, ord::INT, n_authors,
           person_key(au ->> 'lastName', au ->> 'firstName'),
           CASE WHEN au -> 'authorId' ->> 'type' = 'ORCID' THEN orcid(au -> 'authorId' ->> 'value') END,
           au -> 'authorAffiliationDetailsList' -> 'authorAffiliation' -> 0 ->> 'affiliation',
           0, 'epmc', fetched_at
    FROM (
        SELECT epmc_paper_id(pmid, source, epmc_id) AS paper, fetched_at,
               json_array_length(authors)::INT AS n_authors,
               unnest(CAST(authors AS JSON[])) AS au,
               generate_subscripts(CAST(authors AS JSON[]), 1) AS ord
        FROM (SELECT *, record -> 'authorList' -> 'author' AS authors FROM pg.raw.epmc_papers)
    )
)
SELECT DISTINCT ON (paper, position) paper, position, n_authors,
       COALESCE('person:orcid:' || u.orcid, u.person) AS person, u.person AS name_key, u.orcid,
       affiliation, source, fetched_at
FROM (SELECT * FROM icite UNION ALL SELECT * FROM epmc) u
WHERE u.person IS NOT NULL
ORDER BY paper, position, pref, source;
