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
