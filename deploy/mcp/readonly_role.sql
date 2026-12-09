-- Read-only role for the data MCP server (#96). Run as a superuser against cfde_atlas_dev:
--   psql -v pw="'<password from GSM cfde-atlas-mcp-ro-db-password-onclappc02>'" -f readonly_role.sql
-- Re-runnable: it creates the role once and (re)applies grants and the password.

SELECT 'CREATE ROLE cfde_atlas_mcp_ro LOGIN' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cfde_atlas_mcp_ro')
\gexec
ALTER ROLE cfde_atlas_mcp_ro WITH LOGIN PASSWORD :pw NOSUPERUSER NOCREATEDB NOCREATEROLE;
ALTER ROLE cfde_atlas_mcp_ro SET default_transaction_read_only = on;
ALTER ROLE cfde_atlas_mcp_ro SET statement_timeout = '30s';
ALTER ROLE cfde_atlas_mcp_ro SET temp_file_limit = '1GB';  -- superuser-only GUC, so set here, not by the client
ALTER ROLE cfde_atlas_mcp_ro CONNECTION LIMIT 20;

GRANT CONNECT ON DATABASE cfde_atlas_dev TO cfde_atlas_mcp_ro;
-- analytics views read raw.* and c2m2.* as their owner, so the role only needs the schemas it queries.
GRANT USAGE ON SCHEMA analytics, graph, c2m2 TO cfde_atlas_mcp_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA analytics, graph, c2m2 TO cfde_atlas_mcp_ro;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA graph TO cfde_atlas_mcp_ro;
-- New relations created by the ETL owner become readable too.
ALTER DEFAULT PRIVILEGES FOR ROLE cfde_atlas_dev IN SCHEMA analytics, graph, c2m2 GRANT SELECT ON TABLES TO cfde_atlas_mcp_ro;
ALTER DEFAULT PRIVILEGES FOR ROLE cfde_atlas_dev IN SCHEMA graph GRANT EXECUTE ON FUNCTIONS TO cfde_atlas_mcp_ro;
