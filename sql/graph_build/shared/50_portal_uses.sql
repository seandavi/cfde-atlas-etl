-- Portal-curated publication lists (#116), staged by flows.portal_publications: one row
-- per (paper, resource) per list. {{staged?:<source>}} is the source's latest staging run;
-- every list is optional ({{staged?:...}}): an API can be down for days (IMPC), and a list
-- with no completed run contributes no rows (the manifest says "skipped: no staged run").
CREATE OR REPLACE TEMP TABLE portal_uses AS
SELECT * FROM read_json(
    ['{{staged?:impc_publications}}/uses.ndjson.gz',
     '{{staged?:lincs_publications}}/uses.ndjson.gz',
     '{{staged?:cfde_workbench_publications}}/uses.ndjson.gz',
     '{{staged?:hubmap_publications}}/uses.ndjson.gz',
     '{{staged?:kidsfirst_publications}}/uses.ndjson.gz'],
    format = 'newline_delimited',
    columns = {source: 'VARCHAR', paper_id: 'VARCHAR', title: 'VARCHAR', pub_year: 'INTEGER',
               resource: 'VARCHAR', consortium: 'BOOLEAN', komp_allele: 'BOOLEAN', allele_projects: 'VARCHAR[]', primary_knowledge_source: 'VARCHAR',
               knowledge_level: 'VARCHAR', agent_type: 'VARCHAR', method: 'VARCHAR',
               evidence: 'JSON', fetched_at: 'TIMESTAMPTZ'});
