-- 0043 — load the C2M2 columns the loader dropped (#103).
--
-- Current bundles carry file.access_url (a DRS or HTTPS URL for the bytes) and
-- biosample.biofluid (an UBERON/... CURIE); 0030 had no column for either, so the
-- loader silently skipped them.

ALTER TABLE c2m2.file ADD COLUMN IF NOT EXISTS access_url TEXT;
ALTER TABLE c2m2.biosample ADD COLUMN IF NOT EXISTS biofluid TEXT;

COMMENT ON COLUMN c2m2.file.access_url IS
    'Where the file bytes can be fetched (drs://, https://, s3://). C2M2 file.access_url.';
COMMENT ON COLUMN c2m2.biosample.biofluid IS
    'Biofluid CURIE (UBERON or InterLex); join c2m2.biofluid.id for the label.';

-- The flow now replaces all of a DCC's rows when a newer bundle loads and marks the
-- older ledger rows 'superseded'. Forcing a re-ingest no longer means deleting rows.
COMMENT ON TABLE raw.c2m2_bundles IS
    'Ingest ledger for C2M2 datapackages. One row per (dcc_id, submission_date). '
    'The flow inserts status=in_progress before unzipping; flips to ok or failed on '
    'completion. row_counts is a JSON map of c2m2 table name -> rows inserted from '
    'this bundle. A newer bundle replaces all of its DCC''s rows and marks older ledger '
    'rows superseded. To force re-ingest: UPDATE ... SET bundle_sha256 = NULL '
    '(keep the rows: the flow uses them to find each DCC''s newest bundle).';
COMMENT ON COLUMN raw.c2m2_bundles.status IS
    'One of: ok, failed, in_progress, superseded (a newer submission of the same DCC replaced its rows).';
