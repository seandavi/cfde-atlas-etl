-- DCC deposit records (#118; flows.dcc_deposits, staged files): HuBMAP and SenNet search
-- API entities, DataCite DOIs of the DCC clients, exRNA Atlas analyses.

-- Portal entities (published datasets and collections; retracted ones are not deposits).
-- Datasets with a DOI are keyed by it (as C2M2 and the mentions are); processed datasets
-- mostly have none and are keyed by the portal id (hubmap:HBM..., sennet:SNT...).
CREATE OR REPLACE TEMP TABLE portal_entity AS
WITH e AS (
    SELECT CASE WHEN hubmap_id IS NOT NULL THEN 'hubmap' ELSE 'sennet' END AS portal,
           coalesce(hubmap_id, sennet_id) AS portal_id, *
    FROM read_json(['{{staged:hubmap_entities}}/entities.ndjson.gz',
                    '{{staged:sennet_entities}}/entities.ndjson.gz'],
                   format = 'newline_delimited',
                   columns = {hubmap_id: 'VARCHAR', sennet_id: 'VARCHAR', uuid: 'VARCHAR',
                              entity_type: 'VARCHAR', registered_doi: 'VARCHAR', title: 'VARCHAR',
                              status: 'VARCHAR', creation_action: 'VARCHAR',
                              immediate_ancestor_ids: 'VARCHAR[]', dbgap_study_url: 'VARCHAR',
                              dbgap_sra_experiment_url: 'VARCHAR', datasets: 'STRUCT(uuid VARCHAR)[]',
                              contributors: 'STRUCT(name VARCHAR, first_name VARCHAR, last_name VARCHAR,
                                  orcid_id VARCHAR, orcid VARCHAR, affiliation VARCHAR, is_contact VARCHAR)[]',
                              fetched_at: 'VARCHAR'})
)
SELECT portal, uuid, portal_id, entity_type, title, creation_action,
       CASE WHEN registered_doi IS NOT NULL THEN 'doi:' || lower(registered_doi)
            ELSE portal || ':' || portal_id END AS identifier,
       contributors, immediate_ancestor_ids, dbgap_study_url, dbgap_sra_experiment_url,
       datasets, fetched_at::TIMESTAMPTZ AS fetched_at
FROM e
WHERE coalesce(status, 'Published') = 'Published';

-- exRNA Atlas analyses (studiesGrData.json, one record per EXR-...-AN analysis).
CREATE OR REPLACE TEMP TABLE exrna_analysis AS
SELECT 'exrna:' || "AnalysisID" AS identifier, 'exrna:' || "StudyID" AS study,
       "StudyTitle" AS title, "PI" AS pi, "Organization" AS organization, "Grant" AS award,
       list_sort(list_distinct(list_transform(
           regexp_extract_all(upper(coalesce("ExtDBRefs", '')), '\b(GSE\d+|PHS\d{6}|PRJ[A-Z]{2}\d+|SRP\d+)\b', 1),
           a -> replace(a, 'PHS', 'phs')))) AS accessions,
       list_sort(list_distinct(regexp_extract_all(coalesce("Reference", ''), 'pubmed/(\d+)', 1))) AS pmids,
       fetched_at::TIMESTAMPTZ AS fetched_at
FROM read_json('{{staged:exrna}}/studies.ndjson.gz', format = 'newline_delimited',
               columns = {"AnalysisID": 'VARCHAR', "StudyID": 'VARCHAR', "StudyTitle": 'VARCHAR',
                          "PI": 'VARCHAR', "Organization": 'VARCHAR', "Grant": 'VARCHAR',
                          "ExtDBRefs": 'VARCHAR', "Reference": 'VARCHAR', fetched_at: 'VARCHAR'});

-- Dataset nodes from these sources (portal entities, exRNA analyses and studies, and the
-- repository records they name).
CREATE OR REPLACE TEMP TABLE dcc_dataset AS
SELECT identifier, portal AS resource, title AS name, portal AS source, fetched_at
FROM portal_entity
UNION ALL
SELECT identifier, 'exrna', title, 'exrna', fetched_at FROM exrna_analysis
UNION ALL
SELECT DISTINCT study, 'exrna', NULL, 'exrna', fetched_at FROM exrna_analysis
UNION ALL
SELECT repo_ns_of(a) || ':' || a, repo_ns_of(a), a, 'exrna', fetched_at
FROM (SELECT unnest(accessions) AS a, fetched_at FROM exrna_analysis)
UNION ALL
SELECT 'dbgap:' || p, 'dbgap', p, portal, fetched_at
FROM (SELECT regexp_extract(dbgap_study_url, 'phs\d{6}') AS p, portal, fetched_at FROM portal_entity)
WHERE p <> '';

-- Who made a dataset (created edges): portal contributors, DataCite creators of the
-- portal DOIs, the exRNA PI. person is ORCID-keyed when there is a well-formed ORCID.
CREATE OR REPLACE TEMP TABLE dcc_creator AS
WITH c AS (
    SELECT 'dataset:' || identifier AS dst, 'dcc_api:' || portal AS primary_knowledge_source,
           person_key(c.last_name, c.first_name) AS name_key,
           orcid(coalesce(c.orcid_id, c.orcid)) AS orcid,
           {name: coalesce(c.name, concat_ws(' ', c.first_name, c.last_name)),
            affiliation: c.affiliation, is_contact: c.is_contact} AS ev,
           portal AS source, fetched_at
    FROM (SELECT *, unnest(contributors) AS c FROM portal_entity)
    UNION ALL
    SELECT 'dataset:doi:' || lower(d.doi), 'datacite', person_key(c.familyName, c.givenName),
           orcid(list_filter(c.nameIdentifiers, i -> i.nameIdentifierScheme = 'ORCID')[1].nameIdentifier),
           {name: c.name, affiliation: c.affiliation[1].name, is_contact: NULL},
           'datacite', d.fetched_at::TIMESTAMPTZ
    FROM (SELECT *, unnest(creators) AS c
          FROM read_json('{{staged:datacite_dcc}}/dois.ndjson.gz', format = 'newline_delimited',
                         columns = {client_id: 'VARCHAR', doi: 'VARCHAR', fetched_at: 'VARCHAR',
                                    creators: 'STRUCT(name VARCHAR, nameType VARCHAR,
                                        givenName VARCHAR, familyName VARCHAR,
                                        affiliation STRUCT(name VARCHAR)[],
                                        nameIdentifiers STRUCT(nameIdentifier VARCHAR,
                                            nameIdentifierScheme VARCHAR)[])[]'})
          WHERE client_id IN ('psc.hubmap', 'psc.sennet')) d
    WHERE c.nameType = 'Personal'  -- and only the DOIs the portal lists as published
      AND 'doi:' || lower(d.doi) IN (SELECT identifier FROM portal_entity)
    UNION ALL
    -- exRNA names the PI as "First [Middle] Last"
    SELECT 'dataset:' || identifier, 'dcc_api:exrna',
           person_key(split_part(pi, ' ', -1), split_part(pi, ' ', 1)), NULL,
           {name: pi, affiliation: organization, is_contact: NULL}, 'exrna', fetched_at
    FROM exrna_analysis
)
SELECT c.* EXCLUDE (ev), coalesce('person:orcid:' || c.orcid, c.name_key) AS person, c.ev
FROM c
WHERE coalesce(c.orcid, c.name_key) IS NOT NULL;
