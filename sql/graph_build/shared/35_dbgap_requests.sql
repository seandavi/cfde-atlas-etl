-- dbGaP approved requesters (#115) from the dbgap_requesters staging run
-- (flows.dbgap_requesters): one row per published request on a CFDE program's dbGaP study.
-- Requesters are published as "Last, First": keyed by name (person_key), like iCite authors.
-- Runs before 40_affiliation_org.sql, which adds their affiliations and staged ROR matches.
CREATE OR REPLACE TEMP TABLE dbgap_requests AS
SELECT person_key(CASE WHEN strpos(Requestor, ',') > 0
                       THEN left(Requestor, strpos(Requestor, ',') - 1) ELSE Requestor END,
                  CASE WHEN strpos(Requestor, ',') > 0
                       THEN substr(Requestor, strpos(Requestor, ',') + 1) END) AS person,
       Requestor AS requester,
       'dataset:dbgap:' || phs AS dataset, version,
       NULLIF(Affiliation, '') AS affiliation,
       Project AS project,
       strptime("Date of approval", '%b%d, %Y')::DATE AS approval_date,
       "Request status" AS status,
       "Public Research Use Statement" AS public_rus,
       "Technical Research Use Statement" AS technical_rus,
       (SELECT finished_at::TIMESTAMPTZ
        FROM read_json('{{staged:dbgap_requesters}}/manifest.json')) AS as_of
FROM read_json('{{staged:dbgap_requesters}}/requests.ndjson.gz',
               columns = {phs: 'VARCHAR', version: 'VARCHAR', Requestor: 'VARCHAR',
                          Affiliation: 'VARCHAR', Project: 'VARCHAR',
                          "Date of approval": 'VARCHAR', "Request status": 'VARCHAR',
                          "Public Research Use Statement": 'VARCHAR',
                          "Technical Research Use Statement": 'VARCHAR'});

-- ROR matches for requester affiliations (sources.ror.summarize rows). 40_affiliation_org
-- uses them only for strings raw.ror_affiliation_match does not cover.
CREATE OR REPLACE TEMP TABLE dbgap_ror AS
SELECT * FROM read_json('{{staged:dbgap_requesters}}/ror_matches.ndjson.gz',
                        columns = {affiliation: 'VARCHAR', chosen: 'BOOLEAN', ror_id: 'VARCHAR',
                                   ror_name: 'VARCHAR', country: 'VARCHAR',
                                   rejected: 'VARCHAR'});
