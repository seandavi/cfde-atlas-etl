-- 0039 — Property-graph model over papers, grants, datasets, people and orgs (#87).
--
-- graph.nodes(node_id, kind, label, props) and graph.edges(src, dst, kind, props) are
-- materialized views unioned from per-kind views over raw.*; refresh with
-- graph.refresh() (flows.refresh_graph runs it at the end of load_all).
--
-- Node ids are namespaced strings:
--   paper     pmid:<pmid>  (else epmc:<source>:<id> for records without a PMID)
--   grant     grant:<core project number>          e.g. grant:R01CA123456
--   dataset   dataset:<canonical identifier>       e.g. dataset:doi:10.35079/hbm733.rlxg.597
--   resource  resource:<slug>                      e.g. resource:hubmap
--   person    person:<last name> <first initial>   lower-cased; ORCIDs kept in props
--   org       org:<lower-cased institution name>   heuristic; ROR ids later (#89)
--
-- Person and org keys are deliberately simple v1 heuristics: common names collide
-- ("person:wang y") and institution strings vary ("university of california"
-- collapses campuses). Treat person/org counts as approximate until #89.

CREATE SCHEMA IF NOT EXISTS graph;
COMMENT ON SCHEMA graph IS
    'Property-graph model (nodes + typed edges) over papers, grants, datasets, people and '
    'organizations. See docs/graph.md.';

-- ---------------------------------------------------------------- helpers

CREATE OR REPLACE FUNCTION graph.person_key(last_name TEXT, first_name TEXT)
RETURNS TEXT LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN NULLIF(trim(last_name), '') IS NULL THEN NULL ELSE
        'person:' || lower(regexp_replace(trim(last_name), '\s+', ' ', 'g'))
        || COALESCE(' ' || lower(left(NULLIF(trim(first_name), ''), 1)), '')
    END
$$;
COMMENT ON FUNCTION graph.person_key(TEXT, TEXT) IS
    'person:<last name> <first initial>, lower-cased. v1 identity key; collides for common names.';

CREATE OR REPLACE FUNCTION graph.org_name(affiliation TEXT)
RETURNS TEXT LANGUAGE sql IMMUTABLE AS $$
    SELECT lower(regexp_replace(regexp_replace(seg, '^[\s\u00a0.]+|[\s\u00a0.]+$', '', 'g'), '[\s\u00a0]+', ' ', 'g'))
    FROM regexp_split_to_table(regexp_replace(affiliation, '\S+@\S+', '', 'g'), '[,;]')
         WITH ORDINALITY AS t(seg, n)
    WHERE seg ~* '(universi|college|institut|hospital|clinic|foundation|academy|centre|center|school|laborator|national|inc\.?\s*$|corporation|ltd)'
      AND trim(seg) !~* '^(the )?(department|dept|division|program|programme|section|unit|graduate|laboratory of|lab of)'
    ORDER BY CASE
                 WHEN seg ~* '(universi|college)' THEN 1
                 WHEN seg ~* '(institut|hospital|clinic|foundation|academy|national|inc|corporation|ltd)' THEN 2
                 ELSE 3
             END, n
    LIMIT 1
$$;
COMMENT ON FUNCTION graph.org_name(TEXT) IS
    'Heuristic institution name from a free-text affiliation: the most institution-like '
    'comma segment, lower-cased. Replaced by ROR matching in #89.';

CREATE OR REPLACE FUNCTION graph.org_country(affiliation TEXT)
RETURNS TEXT LANGUAGE sql IMMUTABLE AS $$
    WITH last AS (
        SELECT regexp_replace(regexp_replace(
                   (regexp_split_to_array(regexp_replace(affiliation, '\S+@\S+', '', 'g'), ','))[
                       array_length(regexp_split_to_array(affiliation, ','), 1)],
                   '^[\s\u00a0.]+|[\s\u00a0.]+$', '', 'g'), '[\s\u00a0]+', ' ', 'g') AS seg
    )
    SELECT CASE
        WHEN affiliation ~* '\m(USA|U\.S\.A|United States)\M'
          OR affiliation ~ ',\s*[A-Z]{2}\s+\d{5}' THEN 'United States'
        WHEN seg ~* '^(UK|U\.K|England|Scotland|Wales|Northern Ireland|United Kingdom)$' THEN 'United Kingdom'
        WHEN seg ~* '^(P\.?\s*R\.?\s*China|People.s Republic of China|China)$' THEN 'China'
        WHEN seg ~* '^(the )?Netherlands$' THEN 'Netherlands'
        WHEN seg ~* '^(South Korea|Republic of Korea|Korea)$' THEN 'South Korea'
        ELSE NULLIF(initcap(seg), '')
    END
    FROM last
$$;
COMMENT ON FUNCTION graph.org_country(TEXT) IS
    'Heuristic country: United States when the affiliation says so or has a state + ZIP, '
    'else the last comma segment.';

CREATE OR REPLACE FUNCTION graph.core_project(grant_id TEXT)
RETURNS TEXT LANGUAGE sql IMMUTABLE AS $$
    SELECT m[1] || m[2] || lpad(m[3], 6, '0')
    FROM regexp_match(
        regexp_replace(upper(regexp_replace(grant_id, '[^A-Za-z0-9]', '', 'g')), '^NIH', ''),
        '^[0-9]?([A-Z][0-9A-Z][0-9A-Z])([A-Z]{2})0*([0-9]{4,6})'
    ) AS m
$$;
COMMENT ON FUNCTION graph.core_project(TEXT) IS
    'NIH core project number (activity + IC + 6-digit serial) from a free-text grant id, '
    'e.g. "5 U54 DK134302-03" -> U54DK134302. NULL when it does not look like an NIH award.';

-- ---------------------------------------------------------------- papers

CREATE OR REPLACE VIEW graph.v_papers AS
WITH src AS (
    SELECT 'pmid:' || p.pmid AS node_id, p.title, p.year AS pub_year, 'reporter' AS src,
           TRUE AS cfde_awardee
    FROM analytics.publications p
    UNION ALL
    SELECT 'pmid:' || c.pmid, c.source ->> 'title', (c.source ->> 'year')::INT, 'icite_citing', FALSE
    FROM raw.icite_citing_pubs c
    UNION ALL
    SELECT CASE WHEN e.pmid IS NOT NULL THEN 'pmid:' || e.pmid
                ELSE 'epmc:' || e.source || ':' || e.epmc_id END,
           e.title, e.pub_year, 'epmc', FALSE
    FROM raw.epmc_papers e
    UNION ALL
    SELECT 'pmid:' || ps.pmid, ps.title, ps.pub_year, 'pubsearch', FALSE
    FROM analytics.pubsearch_current ps WHERE ps.pmid IS NOT NULL
)
SELECT node_id,
       'paper' AS kind,
       (array_agg(title ORDER BY title IS NULL))[1] AS label,
       jsonb_build_object(
           'pub_year', max(pub_year),
           'cfde_awardee', bool_or(cfde_awardee),
           'sources', to_jsonb(array_agg(DISTINCT src))
       ) AS props
FROM src
GROUP BY node_id;

-- ---------------------------------------------------------------- grants

CREATE OR REPLACE VIEW graph.v_grant_details AS
SELECT DISTINCT ON (core_project_number)
       core_project_number, source, cfde
FROM (
    SELECT core_project_number, source, TRUE AS cfde FROM raw.reporter_projects
    UNION ALL
    SELECT core_project_number, source, FALSE FROM raw.reporter_citing_projects
) g
ORDER BY core_project_number, cfde DESC, (source ->> 'fiscal_year')::INT DESC NULLS LAST;

CREATE OR REPLACE VIEW graph.v_funded_by AS
SELECT DISTINCT 'pmid:' || pmid AS src, 'grant:' || core_project_number AS dst, 'reporter' AS via
FROM raw.reporter_publications WHERE core_project_number IS NOT NULL
UNION
SELECT DISTINCT 'pmid:' || citing_pmid, 'grant:' || core_project_number, 'reporter'
FROM raw.reporter_citing_publications WHERE core_project_number IS NOT NULL
UNION
SELECT DISTINCT
       CASE WHEN e.pmid IS NOT NULL THEN 'pmid:' || e.pmid ELSE 'epmc:' || e.source || ':' || e.epmc_id END,
       'grant:' || graph.core_project(g ->> 'grantId'),
       'epmc'
FROM raw.epmc_papers e,
     jsonb_array_elements(COALESCE(e.record -> 'grantsList' -> 'grant', '[]')) g
WHERE graph.core_project(g ->> 'grantId') IS NOT NULL;

CREATE OR REPLACE VIEW graph.v_grants AS
SELECT 'grant:' || k.core AS node_id,
       'grant' AS kind,
       d.source ->> 'project_title' AS label,
       jsonb_strip_nulls(jsonb_build_object(
           'core_project_number', k.core,
           'cfde', COALESCE(d.cfde, FALSE),
           'activity_code', COALESCE(d.source ->> 'activity_code', substr(k.core, 1, 3)),
           'agency_code', d.source ->> 'agency_code',
           'organization', d.source -> 'organization' ->> 'org_name',
           'org_country', d.source -> 'organization' ->> 'org_country',
           'fiscal_year', (d.source ->> 'fiscal_year')::INT
       )) AS props
FROM (
    SELECT core_project_number AS core FROM graph.v_grant_details
    UNION
    SELECT substr(dst, 7) FROM graph.v_funded_by
) k
LEFT JOIN graph.v_grant_details d ON d.core_project_number = k.core;

-- ---------------------------------------------------------------- authorship

-- One row per (paper, author position) from iCite (CFDE + citing papers) and Europe PMC.
CREATE OR REPLACE VIEW graph.v_authorship AS
WITH icite AS (
    SELECT 'pmid:' || x.pmid AS paper, a.ord::INT AS position,
           jsonb_array_length(x.source -> 'authors') AS n_authors,
           graph.person_key(a.au ->> 'lastName', a.au ->> 'firstName') AS person,
           NULL::TEXT AS orcid,
           a.au -> 'affiliations' ->> 0 AS affiliation, 1 AS pref
    FROM (SELECT pmid, source FROM raw.icite UNION ALL SELECT pmid, source FROM raw.icite_citing_pubs) x,
         jsonb_array_elements(COALESCE(x.source -> 'authors', '[]')) WITH ORDINALITY a(au, ord)
),
epmc AS (
    SELECT CASE WHEN e.pmid IS NOT NULL THEN 'pmid:' || e.pmid ELSE 'epmc:' || e.source || ':' || e.epmc_id END,
           a.ord::INT,
           jsonb_array_length(e.record -> 'authorList' -> 'author'),
           graph.person_key(a.au ->> 'lastName', a.au ->> 'firstName'),
           CASE WHEN a.au -> 'authorId' ->> 'type' = 'ORCID' THEN a.au -> 'authorId' ->> 'value' END,
           a.au -> 'authorAffiliationDetailsList' -> 'authorAffiliation' -> 0 ->> 'affiliation',
           0
    FROM raw.epmc_papers e,
         jsonb_array_elements(COALESCE(e.record -> 'authorList' -> 'author', '[]')) WITH ORDINALITY a(au, ord)
)
SELECT DISTINCT ON (paper, position) paper, position, n_authors, person, orcid, affiliation
FROM (SELECT * FROM icite UNION ALL SELECT * FROM epmc) u
WHERE person IS NOT NULL
ORDER BY paper, position, pref;

-- ---------------------------------------------------------------- datasets

CREATE OR REPLACE VIEW graph.v_datasets AS
SELECT 'dataset:' || m.identifier AS node_id,
       'dataset' AS kind,
       COALESCE(max(c.name), m.identifier) AS label,
       jsonb_strip_nulls(jsonb_build_object(
           'identifier', m.identifier,
           'resource', min(m.resource),
           'in_c2m2', bool_or(c.dcc_id IS NOT NULL),
           'c2m2_dcc_id', max(c.dcc_id)
       )) AS props
FROM raw.dataset_mentions m
LEFT JOIN analytics.c2m2_dataset_ids c ON c.identifier = m.identifier
GROUP BY m.identifier;

-- ---------------------------------------------------------------- nodes

CREATE MATERIALIZED VIEW IF NOT EXISTS graph.nodes AS
SELECT node_id, kind, label, props FROM graph.v_papers
UNION ALL
SELECT node_id, kind, label, props FROM graph.v_grants
UNION ALL
SELECT node_id, kind, label, props FROM graph.v_datasets
UNION ALL
SELECT DISTINCT 'resource:' || resource, 'resource', resource, '{}'::JSONB FROM raw.dataset_mentions
UNION ALL
SELECT person, 'person', min(person),
       jsonb_strip_nulls(jsonb_build_object('orcids', to_jsonb(array_remove(array_agg(DISTINCT orcid), NULL))))
FROM (
    SELECT person, orcid FROM graph.v_authorship
    UNION ALL
    SELECT graph.person_key(pi ->> 'last_name', pi ->> 'first_name'), NULL
    FROM graph.v_grant_details d, jsonb_array_elements(COALESCE(d.source -> 'principal_investigators', '[]')) pi
) p
WHERE person IS NOT NULL
GROUP BY person
UNION ALL
SELECT 'org:' || org, 'org', org, '{}'::JSONB
FROM (
    SELECT graph.org_name(affiliation) AS org FROM graph.v_authorship
    UNION
    SELECT lower(source -> 'organization' ->> 'org_name') FROM graph.v_grant_details
) o
WHERE org IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS nodes_pk ON graph.nodes (node_id);
CREATE INDEX IF NOT EXISTS nodes_kind ON graph.nodes (kind);
COMMENT ON MATERIALIZED VIEW graph.nodes IS
    'All graph nodes. kind: paper | grant | dataset | resource | person | org. node_id is a '
    'namespaced string (pmid:…, grant:…, dataset:…, resource:…, person:…, org:…). '
    'props carries kind-specific attributes (paper.cfde_awardee, grant.cfde, dataset.in_c2m2, ...).';

-- ---------------------------------------------------------------- edges

CREATE MATERIALIZED VIEW IF NOT EXISTS graph.edges AS
-- citing paper -> CFDE paper
SELECT DISTINCT 'pmid:' || citing_pmid AS src, 'pmid:' || cfde_pmid AS dst, 'cites' AS kind,
       '{}'::JSONB AS props
FROM raw.icite_citations
UNION ALL
SELECT src, dst, 'funded_by', jsonb_build_object('via', min(via))
FROM graph.v_funded_by GROUP BY src, dst
UNION ALL
SELECT person, paper, 'authored',
       jsonb_build_object('position', min(position), 'n_authors', max(n_authors),
                          'last', bool_or(position = n_authors))
FROM graph.v_authorship GROUP BY person, paper
UNION ALL
-- person -> org, one edge per (person, org, paper)
SELECT DISTINCT person, 'org:' || graph.org_name(affiliation), 'affiliated',
       jsonb_strip_nulls(jsonb_build_object('paper', paper, 'country', graph.org_country(affiliation)))
FROM graph.v_authorship
WHERE graph.org_name(affiliation) IS NOT NULL
UNION ALL
SELECT DISTINCT graph.person_key(pi ->> 'last_name', pi ->> 'first_name'), 'grant:' || d.core_project_number,
       'pi_of', jsonb_strip_nulls(jsonb_build_object('nih_profile_id', pi ->> 'profile_id'))
FROM graph.v_grant_details d, jsonb_array_elements(COALESCE(d.source -> 'principal_investigators', '[]')) pi
WHERE graph.person_key(pi ->> 'last_name', pi ->> 'first_name') IS NOT NULL
UNION ALL
SELECT 'grant:' || core_project_number, 'org:' || lower(source -> 'organization' ->> 'org_name'), 'held_by',
       jsonb_strip_nulls(jsonb_build_object('country', source -> 'organization' ->> 'org_country'))
FROM graph.v_grant_details
WHERE source -> 'organization' ->> 'org_name' IS NOT NULL
UNION ALL
SELECT DISTINCT ON (1, 2)
       COALESCE('pmid:' || m.pmid, 'epmc:PMC:' || m.pmcid), 'dataset:' || m.identifier, 'mentions',
       jsonb_build_object('relation', m.relation, 'method', m.method, 'sections', to_jsonb(m.sections))
FROM raw.dataset_mentions m
UNION ALL
SELECT DISTINCT 'dataset:' || identifier, 'resource:' || resource, 'hosted_by', '{}'::JSONB
FROM raw.dataset_mentions;

CREATE INDEX IF NOT EXISTS edges_src ON graph.edges (src, kind);
CREATE INDEX IF NOT EXISTS edges_dst ON graph.edges (dst, kind);
COMMENT ON MATERIALIZED VIEW graph.edges IS
    'All graph edges (src -> dst). kind: cites (paper->paper), funded_by (paper->grant), '
    'authored (person->paper; props position, n_authors, last), affiliated (person->org; props '
    'paper, country), pi_of (person->grant), held_by (grant->org), mentions (paper->dataset; '
    'props relation deposit|reuse|mixed|reference|unclear), hosted_by (dataset->resource).';

-- Edge endpoints not present as nodes (should be empty; checked by tests/docs).
CREATE OR REPLACE VIEW graph.dangling_edges AS
SELECT e.* FROM graph.edges e
WHERE NOT EXISTS (SELECT 1 FROM graph.nodes n WHERE n.node_id = e.src)
   OR NOT EXISTS (SELECT 1 FROM graph.nodes n WHERE n.node_id = e.dst);

CREATE OR REPLACE FUNCTION graph.refresh() RETURNS VOID LANGUAGE sql AS $$
    REFRESH MATERIALIZED VIEW graph.nodes;
    REFRESH MATERIALIZED VIEW graph.edges;
$$;
COMMENT ON FUNCTION graph.refresh() IS 'Rebuild graph.nodes and graph.edges from raw.*.';
