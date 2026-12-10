-- DCC deposit records from the latest staging runs (#106): Metabolomics Workbench studies
-- (flows.mw_studies, #98) and SPARC datasets on Pennsieve (flows.pennsieve, #99). as_of is
-- when the run finished. Feeds nodes/{dataset,paper,person,grant} and
-- edges/{mentions,created,derived_from,part_of,dataset_funded_by,hosted_by}.
-- Columns are declared, not inferred, so a small or odd run can't change their types.
CREATE OR REPLACE TEMP TABLE mw_studies AS
SELECT s.*, m.finished_at::TIMESTAMPTZ AS as_of
FROM read_json('{{staged:metabolomics_workbench}}/studies.ndjson.gz', format = 'newline_delimited',
               columns = {study_id: 'VARCHAR', project_id: 'VARCHAR', project_title: 'VARCHAR',
                          summary: 'STRUCT(study_title VARCHAR)', funding_source: 'VARCHAR',
                          publication_ids: 'STRUCT(dois VARCHAR[], pmids VARCHAR[], pmcids VARCHAR[])',
                          grant_ids: 'VARCHAR[]'}) s,
     read_json('{{staged:metabolomics_workbench}}/manifest.json',
               columns = {finished_at: 'VARCHAR'}) m;

CREATE OR REPLACE TEMP TABLE sparc_datasets AS
SELECT d.*, 'doi:' || lower(d.doi) AS identifier, m.finished_at::TIMESTAMPTZ AS as_of
FROM read_json('{{staged:pennsieve}}/datasets.ndjson.gz', format = 'newline_delimited',
               columns = {doi: 'VARCHAR', name: 'VARCHAR', sparc: 'BOOLEAN',
                          contributors: 'STRUCT(firstName VARCHAR, lastName VARCHAR, orcid VARCHAR)[]',
                          externalPublications: 'STRUCT(doi VARCHAR, relationshipType VARCHAR)[]'}) d,
     read_json('{{staged:pennsieve}}/manifest.json', columns = {finished_at: 'VARCHAR'}) m
WHERE d.sparc;

CREATE OR REPLACE MACRO _deposit_pubs(path) AS TABLE
SELECT * FROM read_json(path, format = 'newline_delimited',
                        columns = {id_type: 'VARCHAR', id: 'VARCHAR', pmid: 'VARCHAR',
                                   source: 'VARCHAR', epmc_id: 'VARCHAR', title: 'VARCHAR',
                                   pub_year: 'INTEGER'});

-- paper -> dataset as the DCC's record states it (the deposit paper), the paper resolved
-- by Europe PMC; ids Europe PMC doesn't know are left out.
CREATE OR REPLACE TEMP TABLE deposit_records AS
WITH recs AS (
    SELECT 'dcc_api:metabolomics' AS pks, 'mw:' || study_id AS identifier, as_of, t.*
    FROM mw_studies,
         LATERAL (SELECT unnest(flatten([
             list_transform(publication_ids.pmids, x -> {id_type: 'pmid', id: x}),
             list_transform(publication_ids.dois, x -> {id_type: 'doi', id: x}),
             list_transform(publication_ids.pmcids, x -> {id_type: 'pmcid', id: x})]),
             recursive := true)) t
    UNION ALL
    SELECT 'dcc_api:sparc', d.identifier, d.as_of, 'doi', lower(x.pub.doi)
    FROM sparc_datasets d, LATERAL (SELECT unnest(d.externalPublications) AS pub) x
    WHERE x.pub.relationshipType = 'IsDescribedBy'
),
pubs AS (
    SELECT 'dcc_api:metabolomics' AS pks, * REPLACE (lower(id) AS id)
    FROM _deposit_pubs('{{staged:metabolomics_workbench}}/publications.ndjson.gz')
    UNION ALL
    SELECT 'dcc_api:sparc', * REPLACE (lower(id) AS id)
    FROM _deposit_pubs('{{staged:pennsieve}}/publications.ndjson.gz')
)
SELECT epmc_paper_id(p.pmid, p.source, p.epmc_id) AS paper_id, r.identifier, r.pks,
       CASE WHEN r.id_type = 'pmid' THEN NULL ELSE r.id_type || '-epmc' END AS method,
       r.id_type, r.id, p.title, p.pub_year, r.as_of
FROM recs r
JOIN pubs p ON p.pks = r.pks AND p.id_type = r.id_type AND p.id = lower(r.id);

-- SPARC dataset -> the dataset it derives from (Pennsieve IsDerivedFrom; DOIs, mostly SPARC).
CREATE OR REPLACE TEMP TABLE sparc_derived_from AS
SELECT DISTINCT d.identifier AS src_identifier, 'doi:' || lower(x.pub.doi) AS dst_identifier,
       d.as_of
FROM sparc_datasets d, LATERAL (SELECT unnest(d.externalPublications) AS pub) x
WHERE x.pub.relationshipType = 'IsDerivedFrom';

-- SPARC contributors, ORCID-keyed when the record has a well-formed ORCID (#113).
CREATE OR REPLACE TEMP TABLE sparc_contributors AS
SELECT identifier, position, name, name_key, orcid,
       COALESCE('person:orcid:' || orcid, name_key) AS person, as_of
FROM (
    SELECT d.identifier, x.n AS position, orcid(x.c.orcid) AS orcid,
           concat_ws(' ', x.c.firstName, x.c.lastName) AS name,
           person_key(x.c.lastName, x.c.firstName) AS name_key, d.as_of
    FROM sparc_datasets d,
         LATERAL (SELECT unnest(d.contributors) AS c, generate_subscripts(d.contributors, 1) AS n) x
)
WHERE name_key IS NOT NULL OR orcid IS NOT NULL;

-- Metabolomics Workbench study -> NIH core project from the mwTab PR:FUNDING_SOURCE.
CREATE OR REPLACE TEMP TABLE mw_study_grants AS
SELECT 'mw:' || study_id AS identifier, core_project(g) AS core,
       list_sort(list(g)) AS raw_grant_ids, any_value(funding_source) AS funding_source,
       max(as_of) AS as_of
FROM (SELECT study_id, funding_source, as_of, unnest(grant_ids) AS g FROM mw_studies)
WHERE core_project(g) IS NOT NULL
GROUP BY ALL;
