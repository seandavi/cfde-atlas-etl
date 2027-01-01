-- CFDE program and center registry (#130), staged by flows.cfde_programs from
-- src/cfde_atlas_etl/cfde_programs.yaml: resource nodes, their grants, and the CFDE Workbench
-- integration-matrix columns (cfde.cloud/data/matrix) from analytics.drc_dcc_assets.
CREATE OR REPLACE TEMP TABLE registry_run AS
    SELECT finished_at::TIMESTAMPTZ AS as_of FROM read_json('{{staged:cfde_programs}}/manifest.json');
CREATE OR REPLACE MACRO registry_as_of() AS (SELECT as_of FROM registry_run);

-- Live (not deleted) DRC assets per DCC short_label and asset type, as the matrix shows them
-- (a cell is filled when the DCC has at least one live asset of the type).
CREATE OR REPLACE TEMP TABLE drc_matrix AS
SELECT d.short_label AS drc, coalesce(f.filetype, c.asset_type) AS asset_type, count(*) AS n,
       max(a.data_refreshed_at) AS as_of
FROM pg.analytics.drc_dcc_assets a
JOIN read_json('{{staged:cfde_programs}}/drc_dccs.ndjson.gz', columns = {id: 'VARCHAR', short_label: 'VARCHAR'}) d
  ON d.id = a.dcc_id
LEFT JOIN pg.analytics.drc_files f ON f.file_url = a.asset_url
LEFT JOIN pg.analytics.drc_code c ON c.code_url = a.asset_url
WHERE NOT coalesce(a.deleted, FALSE) AND coalesce(f.filetype, c.asset_type) IS NOT NULL
GROUP BY ALL;

CREATE OR REPLACE TEMP TABLE registry_resource AS
WITH p AS (
    SELECT * FROM read_json('{{staged:cfde_programs}}/programs.ndjson.gz',
        columns = {id: 'VARCHAR', name: 'VARCHAR', full_name: 'VARCHAR', drc: 'VARCHAR',
                   archived: 'BOOLEAN', last_cf_support_fy: 'INTEGER', data_type: 'VARCHAR',
                   portals: 'VARCHAR[]', components: 'STRUCT(id VARCHAR, name VARCHAR)[]'})
),
m AS (
    SELECT drc, list_sort(list(asset_type)) AS drc_asset_types,
           to_json(map_from_entries(list((asset_type, n) ORDER BY asset_type))) AS drc_assets,
           max(as_of) AS as_of
    FROM drc_matrix GROUP BY drc
)
SELECT 'resource:' || p.id AS node_id, p.name AS label, 'program' AS resource_type, p.id AS program,
       p.portals[1] AS homepage, coalesce(m.drc_asset_types, []) AS drc_asset_types,
       coalesce(m.drc_assets, '{}'::JSON) AS drc_assets, p.archived, p.last_cf_support_fy, p.data_type
FROM p LEFT JOIN m USING (drc)
UNION ALL
SELECT 'resource:' || c.id, c.name, 'program_component', p.id, NULL, NULL, NULL, NULL, NULL, NULL
FROM p, unnest(p.components) t(c)
UNION ALL
SELECT 'resource:' || id, name, 'center', NULL, homepage, NULL, NULL, NULL, NULL, NULL
FROM read_json('{{staged:cfde_programs}}/centers.ndjson.gz',
    columns = {id: 'VARCHAR', name: 'VARCHAR', homepage: 'VARCHAR'});

-- resource -> grant (resource_funded_by edges, grant nodes)
CREATE OR REPLACE TEMP TABLE registry_grant AS
SELECT 'resource:' || id AS src, 'grant:' || g.core AS dst, g.role
FROM read_json('{{staged:cfde_programs}}/programs.ndjson.gz',
    columns = {id: 'VARCHAR', grants: 'STRUCT(core VARCHAR, role VARCHAR)[]'}), unnest(grants) t(g)
UNION ALL
SELECT 'resource:' || id, 'grant:' || "grant", 'center'
FROM read_json('{{staged:cfde_programs}}/centers.ndjson.gz', columns = {id: 'VARCHAR', "grant": 'VARCHAR'});
