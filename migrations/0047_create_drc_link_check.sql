-- 0047 — Do the assets registered with the DRC resolve (#155)? Written by flows.drc_links.

CREATE TABLE IF NOT EXISTS raw.drc_link_check (
    link           TEXT NOT NULL,
    checked_on     DATE NOT NULL,
    asset_kind     TEXT NOT NULL,
    host           TEXT,
    program        TEXT,
    asset_type     TEXT,
    file_date      DATE,
    outcome        TEXT NOT NULL,
    http_status    INTEGER,
    method         TEXT,
    content_length BIGINT,
    error          TEXT,
    checked_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (link, checked_on)
);
COMMENT ON TABLE raw.drc_link_check IS
    'HTTP check of every file and code URL registered with the CFDE DRC, one row per URL per '
    'check date (flows.drc_links). A URL that leaves the registry keeps its old rows.';

CREATE OR REPLACE VIEW analytics.drc_link_health AS
SELECT
    c.link AS url,
    c.asset_kind,
    c.program,
    c.asset_type,
    c.file_date,
    c.host,
    c.outcome,
    c.http_status,
    c.content_length,
    f.size_bytes AS registered_size_bytes,
    c.error,
    c.checked_at AS data_refreshed_at
FROM raw.drc_link_check c
LEFT JOIN raw.drc_file f USING (link)
WHERE c.checked_on = (SELECT max(checked_on) FROM raw.drc_link_check);
COMMENT ON VIEW analytics.drc_link_health IS
    'Latest check of every URL registered with the CFDE DRC (files and code/API assets): does it '
    'resolve? A resolvable URL exists; that does not make it current or valid. Summary: '
    'analytics.drc_link_health_summary.';
COMMENT ON COLUMN analytics.drc_link_health.url IS 'Registered URL, as registered. PK.';
COMMENT ON COLUMN analytics.drc_link_health.asset_kind IS 'file or code (the DRC manifest it is in).';
COMMENT ON COLUMN analytics.drc_link_health.program IS
    'CFDE Workbench program name read from the URL folder. NULL for code assets and for folders '
    'that are not a program.';
COMMENT ON COLUMN analytics.drc_link_health.asset_type IS
    'DRC file type (C2M2, XMT, KG Assertions, Attribute Table), with KG edge files (*.edges.csv) '
    'split out as KG Edges; for code assets the DRC code type.';
COMMENT ON COLUMN analytics.drc_link_health.file_date IS
    'Version date from the URL folder (when it was registered), not from inside the file.';
COMMENT ON COLUMN analytics.drc_link_health.host IS 'URL host.';
COMMENT ON COLUMN analytics.drc_link_health.outcome IS
    'resolvable (2xx), access_denied (401/403), not_found (404/410), malformed_url (not requested), '
    'template (has a placeholder such as {gene.symbol}; not requested), '
    'or error (other status, timeout, TLS or DNS failure, after one retry). S3 can answer 403 for '
    'a file that no longer exists, and some sites answer 403 to any script. '
    'An API base URL can answer 404 and still work at its endpoints.';
COMMENT ON COLUMN analytics.drc_link_health.http_status IS 'Final HTTP status after redirects.';
COMMENT ON COLUMN analytics.drc_link_health.content_length IS 'Bytes the server reports.';
COMMENT ON COLUMN analytics.drc_link_health.registered_size_bytes IS
    'Bytes in the DRC manifest; a mismatch with content_length means the file changed after it '
    'was registered, or was registered with a wrong size.';
COMMENT ON COLUMN analytics.drc_link_health.error IS 'Network error, when there was no response.';
COMMENT ON COLUMN analytics.drc_link_health.data_refreshed_at IS 'When the URL was checked.';

CREATE OR REPLACE VIEW analytics.drc_link_health_summary AS
SELECT
    asset_kind,
    asset_type,
    program,
    count(*) AS urls,
    count(*) FILTER (WHERE outcome = 'resolvable') AS resolvable,
    round(count(*) FILTER (WHERE outcome = 'resolvable')::numeric
        / nullif(count(*) FILTER (WHERE outcome <> 'template'), 0), 3) AS share_resolvable,
    count(*) FILTER (WHERE outcome = 'access_denied') AS access_denied,
    count(*) FILTER (WHERE outcome = 'not_found') AS not_found,
    count(*) FILTER (WHERE outcome = 'malformed_url') AS malformed_url,
    count(*) FILTER (WHERE outcome = 'template') AS templates,
    count(*) FILTER (WHERE outcome = 'error') AS errors,
    max(file_date) AS latest_file_date,
    max(file_date) FILTER (WHERE outcome = 'resolvable') AS latest_resolvable_file_date,
    sum(coalesce(content_length, registered_size_bytes)) FILTER (WHERE asset_kind = 'file') AS total_bytes,
    count(DISTINCT host) AS hosts,
    max(data_refreshed_at) AS data_refreshed_at
FROM analytics.drc_link_health
GROUP BY asset_kind, asset_type, program;
COMMENT ON VIEW analytics.drc_link_health_summary IS
    'Registry health per asset type and CFDE program at the latest check: how many registered '
    'URLs resolve, and the newest version. All registered versions count, not only the newest, '
    'and a file registered under two spellings of its URL counts twice.';
COMMENT ON COLUMN analytics.drc_link_health_summary.asset_kind IS 'file or code.';
COMMENT ON COLUMN analytics.drc_link_health_summary.asset_type IS 'See analytics.drc_link_health.';
COMMENT ON COLUMN analytics.drc_link_health_summary.program IS
    'CFDE Workbench program name. NULL for code assets and non-program folders.';
COMMENT ON COLUMN analytics.drc_link_health_summary.urls IS 'Registered URLs (all versions).';
COMMENT ON COLUMN analytics.drc_link_health_summary.resolvable IS 'URLs that answered 2xx.';
COMMENT ON COLUMN analytics.drc_link_health_summary.share_resolvable IS 'resolvable / (urls - templates).';
COMMENT ON COLUMN analytics.drc_link_health_summary.access_denied IS 'URLs that answered 401/403.';
COMMENT ON COLUMN analytics.drc_link_health_summary.not_found IS 'URLs that answered 404/410.';
COMMENT ON COLUMN analytics.drc_link_health_summary.malformed_url IS 'Registered strings that are not usable URLs.';
COMMENT ON COLUMN analytics.drc_link_health_summary.templates IS 'URLs with a placeholder, not requested.';
COMMENT ON COLUMN analytics.drc_link_health_summary.errors IS 'Other failures, after one retry.';
COMMENT ON COLUMN analytics.drc_link_health_summary.latest_file_date IS 'Newest version date in the URLs.';
COMMENT ON COLUMN analytics.drc_link_health_summary.latest_resolvable_file_date IS
    'Newest version date among URLs that resolve.';
COMMENT ON COLUMN analytics.drc_link_health_summary.total_bytes IS
    'Total size of the files (server-reported, else the manifest''s), all versions. NULL for code.';
COMMENT ON COLUMN analytics.drc_link_health_summary.hosts IS
    'Distinct URL hosts; 1 means every file of this type depends on one host.';
COMMENT ON COLUMN analytics.drc_link_health_summary.data_refreshed_at IS 'When the check ran.';
