-- 0046 — ROR matching: record the query sent and the name guard (#127).
--
-- flows.ror_match now sends sources.ror.ror_query(affiliation) (HTML entities decoded,
-- NIH abbreviations spelled out in all-caps strings) and drops a chosen match whose org
-- shares no name word with the query (ROR matched every "... MED ..." string to College
-- Station Medical Center). Rows from before this migration have query NULL; the next
-- ror_match run re-matches those whose query would change and re-checks the rest.

ALTER TABLE raw.ror_affiliation_match
    ADD COLUMN IF NOT EXISTS query TEXT,
    ADD COLUMN IF NOT EXISTS rejected TEXT;
COMMENT ON COLUMN raw.ror_affiliation_match.query IS
    'String sent to ROR: sources.ror.ror_query(affiliation). NULL for rows matched before #127.';
COMMENT ON COLUMN raw.ror_affiliation_match.rejected IS
    'Guard that dropped ROR''s chosen match (chosen is then false, top_* keep ROR''s pick): '
    'no_shared_name = no name of the org shares a specific word with the query.';
COMMENT ON COLUMN raw.ror_affiliation_match.chosen IS
    'ROR''s own confidence flag (true when its matcher picks one org), unless the name guard '
    'rejected the pick (see rejected).';
