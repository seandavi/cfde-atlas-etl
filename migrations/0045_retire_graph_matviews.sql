-- Retire the graph.refresh() materialized views (#120).
--
-- graph.nodes / graph.edges become plain views over the typed graph.n_<kind> /
-- graph.e_<kind> tables, (re)created by `python -m cfde_atlas_etl.graph_build load-pg`
-- from the LinkML schema, so new kinds appear without a migration. Run load-pg right
-- after this migration: until then graph.nodes / graph.edges do not exist.
--
-- Kept: graph.v_authorship and graph.v_grant_details (flows.ror_match reads them) and
-- the functions person_key / org_name / org_country / core_project /
-- reporter_org_affiliation (analytics.program_deposits and those views use them).

BEGIN;
DROP FUNCTION IF EXISTS graph.refresh();
DROP VIEW IF EXISTS graph.dangling_edges;
DROP MATERIALIZED VIEW IF EXISTS graph.edges;
DROP MATERIALIZED VIEW IF EXISTS graph.nodes;
-- Inputs of the matviews only.
DROP VIEW IF EXISTS graph.v_papers, graph.v_grants, graph.v_datasets, graph.v_funded_by,
    graph.v_affiliation_org;
COMMIT;
