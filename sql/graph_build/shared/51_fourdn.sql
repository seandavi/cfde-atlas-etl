-- 4DN experiment sets from the portal's search API (#117; flows.fourdn, staged files).
CREATE OR REPLACE TEMP TABLE fourdn_set AS
SELECT * FROM read_json('{{staged:4dn}}/experiment_sets.ndjson.gz',
    format = 'newline_delimited',
    columns = {accession: 'VARCHAR', display_title: 'VARCHAR',
               award: 'STRUCT(name VARCHAR, project VARCHAR)',
               lab: 'STRUCT(display_title VARCHAR)',
               produced_in_pub: 'STRUCT("ID" VARCHAR)',
               publications_of_set: 'STRUCT("ID" VARCHAR)[]',
               experiments_in_set: 'STRUCT(accession VARCHAR)[]',
               external_references: 'STRUCT(ref VARCHAR, uri VARCHAR)[]',
               public_release: 'VARCHAR', fetched_at: 'TIMESTAMPTZ'});

-- Datasets the sets name: the set, its experiments, its GEO / SRA / ENCODE records.
CREATE OR REPLACE TEMP TABLE fourdn_dataset AS
SELECT '4dn:' || accession AS identifier, '4dn' AS resource, display_title AS name, fetched_at
FROM fourdn_set
UNION ALL
SELECT DISTINCT '4dn:' || e.accession, '4dn', e.accession, fetched_at
FROM (SELECT unnest(experiments_in_set) AS e, fetched_at FROM fourdn_set)
UNION ALL
SELECT DISTINCT lower(split_part(r.ref, ':', 1)) || ':' || split_part(r.ref, ':', 2),
       lower(split_part(r.ref, ':', 1)), split_part(r.ref, ':', 2), fetched_at
FROM (SELECT unnest(external_references) AS r, fetched_at FROM fourdn_set);

-- Papers that list a set: produced_in_pub (deposit) and publications_of_set (the rest use
-- it). IDs are PMID:<n> or doi:<doi>; DOIs map to papers through Europe PMC records.
CREATE OR REPLACE TEMP TABLE fourdn_paper AS
WITH pubs AS (
    SELECT accession, produced_in_pub."ID" AS id, TRUE AS produced, fetched_at
    FROM fourdn_set WHERE produced_in_pub."ID" IS NOT NULL
    UNION ALL
    SELECT accession, unnest(publications_of_set)."ID", FALSE, fetched_at FROM fourdn_set
),
doi AS (
    SELECT DISTINCT ON (lower(doi)) lower(doi) AS doi, epmc_paper_id(pmid, source, epmc_id) AS paper
    FROM pg.raw.epmc_papers WHERE doi IS NOT NULL
    ORDER BY lower(doi), pmid IS NULL, epmc_id
)
SELECT p.accession, p.id,
       CASE WHEN p.id ILIKE 'PMID:%' THEN 'pmid:' || substr(p.id, 6) ELSE d.paper END AS paper,
       bool_or(p.produced) AS produced, max(p.fetched_at) AS fetched_at
FROM pubs p
LEFT JOIN doi d ON p.id ILIKE 'doi:%' AND d.doi = lower(substr(p.id, 5))
GROUP BY ALL;
