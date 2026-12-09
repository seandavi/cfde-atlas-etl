-- 0040 — Institutions as ROR organizations in the graph (#89).
--
-- flows.ror_match sends each distinct affiliation string (paper authors) and each
-- RePORTER organization (as "NAME, CITY, STATE, COUNTRY") to the ROR v2 affiliation
-- matcher and caches the answer here. The graph then keys an org as org:ror:<id>
-- when ROR chose a match, else falls back to the v1 heuristic org:<name>.

CREATE TABLE IF NOT EXISTS raw.ror_affiliation_match (
    affiliation  TEXT        PRIMARY KEY,
    chosen       BOOLEAN     NOT NULL,
    ror_id       TEXT,
    ror_name     TEXT,
    country      TEXT,
    score        DOUBLE PRECISION,
    top_ror_id   TEXT,
    top_score    DOUBLE PRECISION,
    response     JSONB,
    fetched_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMENT ON TABLE raw.ror_affiliation_match IS
    'ROR v2 affiliation-matching results, one row per affiliation string sent. Written by '
    'flows.ror_match. ror_id/ror_name/country are set only when ROR marked a match as chosen; '
    'top_* record the best candidate either way.';
COMMENT ON COLUMN raw.ror_affiliation_match.affiliation IS
    'Exact string sent: an author affiliation from graph.v_authorship, or '
    'graph.reporter_org_affiliation(organization) for a RePORTER grant.';
COMMENT ON COLUMN raw.ror_affiliation_match.chosen IS
    'ROR''s own confidence flag: true when its matcher is confident enough to pick one org.';

CREATE OR REPLACE FUNCTION graph.reporter_org_affiliation(org JSONB)
RETURNS TEXT LANGUAGE sql IMMUTABLE AS $$
    SELECT NULLIF(concat_ws(', ', org ->> 'org_name', org ->> 'org_city', org ->> 'org_state',
                            org ->> 'org_country'), '')
$$;
COMMENT ON FUNCTION graph.reporter_org_affiliation(JSONB) IS
    'RePORTER organization rendered as an affiliation string for ROR matching.';

-- Affiliation string -> org node, ROR-aware.
CREATE OR REPLACE VIEW graph.v_affiliation_org AS
SELECT a.affiliation,
       COALESCE('org:ror:' || substring(r.ror_id FROM '[^/]+$'), 'org:' || a.org_name) AS org_node,
       COALESCE(r.ror_name, a.org_name)                                          AS org_label,
       COALESCE(r.country, graph.org_country(a.affiliation))                     AS country,
       r.ror_id
FROM (
    SELECT DISTINCT affiliation, graph.org_name(affiliation) AS org_name
    FROM graph.v_authorship WHERE affiliation IS NOT NULL
    UNION
    SELECT DISTINCT graph.reporter_org_affiliation(source -> 'organization'),
           lower(source -> 'organization' ->> 'org_name')
    FROM graph.v_grant_details WHERE source -> 'organization' ->> 'org_name' IS NOT NULL
) a
LEFT JOIN raw.ror_affiliation_match r ON r.affiliation = a.affiliation AND r.chosen
WHERE r.ror_id IS NOT NULL OR a.org_name IS NOT NULL;
COMMENT ON VIEW graph.v_affiliation_org IS
    'Affiliation string -> org node id: org:ror:<id> when ROR chose a match, else org:<heuristic name>.';

-- Rebuild the graph materialized views with ROR-aware orgs.
DROP MATERIALIZED VIEW IF EXISTS graph.edges CASCADE;
DROP MATERIALIZED VIEW IF EXISTS graph.nodes CASCADE;

CREATE MATERIALIZED VIEW graph.nodes AS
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
SELECT org_node, 'org', min(org_label),
       jsonb_strip_nulls(jsonb_build_object('ror_id', min(ror_id), 'country', mode() WITHIN GROUP (ORDER BY country)))
FROM graph.v_affiliation_org
GROUP BY org_node;

CREATE UNIQUE INDEX nodes_pk ON graph.nodes (node_id);
CREATE INDEX nodes_kind ON graph.nodes (kind);
COMMENT ON MATERIALIZED VIEW graph.nodes IS
    'All graph nodes. kind: paper | grant | dataset | resource | person | org. node_id is a '
    'namespaced string (pmid:…, grant:…, dataset:…, resource:…, person:…, org:ror:<id> or '
    'org:<name>). props carries kind-specific attributes (paper.cfde_awardee, grant.cfde, '
    'dataset.in_c2m2, org.ror_id/country, ...).';

CREATE MATERIALIZED VIEW graph.edges AS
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
SELECT DISTINCT au.person, ao.org_node, 'affiliated',
       jsonb_strip_nulls(jsonb_build_object('paper', au.paper, 'country', ao.country))
FROM graph.v_authorship au
JOIN graph.v_affiliation_org ao ON ao.affiliation = au.affiliation
UNION ALL
SELECT DISTINCT graph.person_key(pi ->> 'last_name', pi ->> 'first_name'), 'grant:' || d.core_project_number,
       'pi_of', jsonb_strip_nulls(jsonb_build_object('nih_profile_id', pi ->> 'profile_id'))
FROM graph.v_grant_details d, jsonb_array_elements(COALESCE(d.source -> 'principal_investigators', '[]')) pi
WHERE graph.person_key(pi ->> 'last_name', pi ->> 'first_name') IS NOT NULL
UNION ALL
SELECT 'grant:' || d.core_project_number, ao.org_node, 'held_by',
       jsonb_strip_nulls(jsonb_build_object('country', ao.country))
FROM graph.v_grant_details d
JOIN graph.v_affiliation_org ao ON ao.affiliation = graph.reporter_org_affiliation(d.source -> 'organization')
UNION ALL
SELECT DISTINCT ON (1, 2)
       COALESCE('pmid:' || m.pmid, 'epmc:PMC:' || m.pmcid), 'dataset:' || m.identifier, 'mentions',
       jsonb_build_object('relation', m.relation, 'method', m.method, 'sections', to_jsonb(m.sections))
FROM raw.dataset_mentions m
UNION ALL
SELECT DISTINCT 'dataset:' || identifier, 'resource:' || resource, 'hosted_by', '{}'::JSONB
FROM raw.dataset_mentions;

CREATE INDEX edges_src ON graph.edges (src, kind);
CREATE INDEX edges_dst ON graph.edges (dst, kind);
COMMENT ON MATERIALIZED VIEW graph.edges IS
    'All graph edges (src -> dst). kind: cites (paper->paper), funded_by (paper->grant), '
    'authored (person->paper; props position, n_authors, last), affiliated (person->org; props '
    'paper, country), pi_of (person->grant), held_by (grant->org), mentions (paper->dataset; '
    'props relation deposit|reuse|mixed|reference|unclear), hosted_by (dataset->resource).';

CREATE OR REPLACE VIEW graph.dangling_edges AS
SELECT e.* FROM graph.edges e
WHERE NOT EXISTS (SELECT 1 FROM graph.nodes n WHERE n.node_id = e.src)
   OR NOT EXISTS (SELECT 1 FROM graph.nodes n WHERE n.node_id = e.dst);
