-- GitHub repositories (#131), staged by flows.github as source github: the repos found by
-- searching each grant's core project number, which grant found which repo, and the DRC
-- code assets that are GitHub URLs (with the repo's current name).
-- Optional ({{staged?:github}}): with no staged run the software kinds are empty.
CREATE OR REPLACE TEMP TABLE github_run AS
    SELECT max(as_of) AS as_of
    FROM read_json('{{staged?:github}}/run.ndjson.gz', columns = {as_of: 'TIMESTAMPTZ'});
CREATE OR REPLACE MACRO github_as_of() AS (SELECT as_of FROM github_run);
CREATE OR REPLACE MACRO software_id(full_name) AS 'software:github:' || lower(full_name);

-- software -> grant: a topic equals the core project number
CREATE OR REPLACE TEMP TABLE software_grant AS
SELECT DISTINCT software_id(full_name) AS src, 'grant:' || "grant" AS dst, lower("grant") AS topic
FROM read_json('{{staged?:github}}/grant_hits.ndjson.gz',
    columns = {"grant": 'VARCHAR', full_name: 'VARCHAR', topic_match: 'BOOLEAN'})
WHERE topic_match;

-- software -> program: live DRC code assets, DCC id -> Workbench short_label -> registry program
CREATE OR REPLACE TEMP TABLE software_drc AS
SELECT software_id(c.full_name) AS src, 'resource:' || p.id AS dst,
       list_sort(list(DISTINCT c.asset_url)) AS asset_urls,
       list_sort(list(DISTINCT c.asset_type)) AS asset_types,
       bool_or(c.dcc_approved) AS dcc_approved, bool_or(c.drc_approved) AS drc_approved
FROM read_json('{{staged?:github}}/drc_code.ndjson.gz',
    columns = {asset_url: 'VARCHAR', asset_type: 'VARCHAR', dcc_id: 'VARCHAR', deleted: 'BOOLEAN',
               dcc_approved: 'BOOLEAN', drc_approved: 'BOOLEAN', full_name: 'VARCHAR'}) c
JOIN read_json('{{staged:cfde_programs}}/drc_dccs.ndjson.gz',
    columns = {id: 'VARCHAR', short_label: 'VARCHAR'}) d ON d.id = c.dcc_id
JOIN read_json('{{staged:cfde_programs}}/programs.ndjson.gz',
    columns = {id: 'VARCHAR', drc: 'VARCHAR'}) p ON p.drc = d.short_label
WHERE NOT c.deleted AND c.full_name IS NOT NULL
GROUP BY ALL;
