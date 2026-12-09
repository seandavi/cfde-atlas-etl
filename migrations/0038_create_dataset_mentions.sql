-- 0038 — Dataset identifier mentions in the literature (#86).
--
-- flows.dataset_mentions searches Europe PMC for CFDE dataset identifiers
-- (mentions/registry.py), lands each candidate paper's core record, then finds
-- the identifiers in JATS full text with the sentence around them and a
-- heuristic deposit/reuse label. analytics.dataset_mentions joins them to C2M2.

CREATE TABLE IF NOT EXISTS raw.epmc_papers (
    epmc_id     TEXT        NOT NULL,
    source      TEXT        NOT NULL,
    pmid        TEXT,
    pmcid       TEXT,
    doi         TEXT,
    pub_year    INT,
    title       TEXT,
    record      JSONB       NOT NULL,
    fetched_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (source, epmc_id)
);
CREATE INDEX IF NOT EXISTS epmc_papers_pmid ON raw.epmc_papers (pmid);
CREATE INDEX IF NOT EXISTS epmc_papers_pmcid ON raw.epmc_papers (pmcid);
COMMENT ON TABLE raw.epmc_papers IS
    'Europe PMC core records (resultType=core: authors with ORCIDs and affiliations, '
    'grants, journal) for papers found by flows.dataset_mentions. One row per Europe PMC record.';
COMMENT ON COLUMN raw.epmc_papers.record IS 'Europe PMC core result, verbatim.';

CREATE TABLE IF NOT EXISTS raw.dataset_mention_hits (
    pattern_id  TEXT        NOT NULL,
    epmc_query  TEXT        NOT NULL,
    source      TEXT        NOT NULL,
    epmc_id     TEXT        NOT NULL,
    fetched_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (pattern_id, epmc_query, source, epmc_id)
);
COMMENT ON TABLE raw.dataset_mention_hits IS
    'Which Europe PMC query of which identifier pattern returned which paper. Papers '
    'without open full text appear here but can have no rows in raw.dataset_mentions.';

CREATE TABLE IF NOT EXISTS raw.dataset_mentions (
    pmcid          TEXT        NOT NULL,
    pmid           TEXT,
    identifier     TEXT        NOT NULL,
    pattern_id     TEXT        NOT NULL,
    resource       TEXT        NOT NULL,
    raw_match      TEXT        NOT NULL,
    sections       TEXT[]      NOT NULL,
    n_occurrences  INT         NOT NULL,
    sentence       TEXT,
    context        TEXT,
    relation       TEXT        NOT NULL,
    method         TEXT        NOT NULL,
    fetched_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (pmcid, identifier)
);
CREATE INDEX IF NOT EXISTS dataset_mentions_identifier ON raw.dataset_mentions (identifier);
COMMENT ON TABLE raw.dataset_mentions IS
    'One row per (paper, dataset identifier) found in Europe PMC JATS full text. '
    'identifier is canonical (doi:<lower doi> or <scheme>:<id>, see mentions/registry.py).';
COMMENT ON COLUMN raw.dataset_mentions.relation IS
    'deposit | reuse | mixed | reference | unclear. Heuristic from context keywords when '
    'method = heuristic-v1; triage signal, not a verdict.';
COMMENT ON COLUMN raw.dataset_mentions.sections IS
    'JATS sections the identifier appears in (Methods, Results, References, ...).';
COMMENT ON COLUMN raw.dataset_mentions.sentence IS
    'Sentence holding the identifier, from the most informative section.';
COMMENT ON COLUMN raw.dataset_mentions.context IS
    'Every non-reference occurrence with its preceding sentence, joined by " || ".';


-- C2M2 collections / studies rendered in the same canonical identifier form.
CREATE OR REPLACE VIEW analytics.c2m2_dataset_ids AS
SELECT DISTINCT ON (identifier) identifier, dcc_id, kind, local_id, name
FROM (
    SELECT 'doi:' || lower(regexp_replace(persistent_id, '^https?://(dx\.)?doi\.org/', '')) AS identifier,
           dcc_id, 'collection' AS kind, local_id, name
    FROM c2m2.collection
    WHERE persistent_id ~* '(doi\.org/|^doi:)10\.'
    UNION ALL
    SELECT 'lincs:' || local_id, dcc_id, 'collection', local_id, name
    FROM c2m2.collection WHERE dcc_id = 'cfde_registry_dcc:lincs'
    UNION ALL
    SELECT 'exrna:' || local_id, dcc_id, 'collection', local_id, name
    FROM c2m2.collection WHERE dcc_id = 'cfde_registry_dcc:exrna'
    UNION ALL
    SELECT 'exrna:' || project_local_id, dcc_id, 'project', project_local_id, name
    FROM c2m2.project WHERE dcc_id = 'cfde_registry_dcc:exrna'
    UNION ALL
    SELECT '4dn:' || substring(persistent_id FROM '4DN[A-Z]{2}[A-Z0-9]{7}'), dcc_id, 'file', local_id, filename
    FROM c2m2.file
    WHERE dcc_id = 'cfde_registry_dcc:4dn' AND persistent_id ~ '4DN[A-Z]{2}[A-Z0-9]{7}'
    UNION ALL
    SELECT DISTINCT 'mw:' || substring(local_id FROM 'ST\d{6}'), dcc_id, 'study',
           substring(local_id FROM 'ST\d{6}'), NULL
    FROM c2m2.file
    WHERE dcc_id = 'cfde_registry_dcc:metabolomics' AND local_id ~ 'ST\d{6}'
) ids
ORDER BY identifier, kind;
COMMENT ON VIEW analytics.c2m2_dataset_ids IS
    'C2M2 collections, projects, 4DN files and Metabolomics Workbench studies keyed by the canonical '
    'identifier form used in raw.dataset_mentions (doi:..., lincs:..., exrna:..., mw:...).';


CREATE OR REPLACE VIEW analytics.dataset_mentions AS
SELECT
    m.pmid,
    m.pmcid,
    p.pub_year,
    p.title,
    p.record -> 'journalInfo' -> 'journal' ->> 'title' AS journal,
    m.resource,
    m.identifier,
    m.relation,
    m.method,
    m.sections,
    m.n_occurrences,
    m.sentence,
    c.dcc_id IS NOT NULL                               AS in_c2m2,
    c.dcc_id                                           AS c2m2_dcc_id,
    c.name                                             AS c2m2_name,
    m.fetched_at                                       AS data_refreshed_at
FROM raw.dataset_mentions m
LEFT JOIN LATERAL (
    SELECT * FROM raw.epmc_papers ep WHERE ep.pmcid = m.pmcid ORDER BY ep.source LIMIT 1
) p ON TRUE
LEFT JOIN analytics.c2m2_dataset_ids c ON c.identifier = m.identifier;
COMMENT ON VIEW analytics.dataset_mentions IS
    'Papers that mention a CFDE dataset identifier, with the heuristic relation '
    '(deposit | reuse | mixed | reference | unclear) and whether the identifier matches a C2M2 '
    'record. Use relation=reuse/mixed for candidate secondary use; deposit for data sharing.';
