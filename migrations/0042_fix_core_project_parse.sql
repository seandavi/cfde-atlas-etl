-- 0042 — graph.core_project(): don't swallow the year suffix into the serial.
--
-- 0039 stripped every non-alphanumeric first, so "R01 HG012345-02" became
-- "R01HG01234502" and `0*([0-9]{4,6})` read the serial as 123450. Keep the
-- separators while matching, take the serial as the digits up to the first
-- non-digit, and left-pad to 6 (found in the #95 review).

CREATE OR REPLACE FUNCTION graph.core_project(grant_id TEXT)
RETURNS TEXT LANGUAGE sql IMMUTABLE AS $$
    SELECT m[1] || m[2] || lpad(ltrim(m[3], '0'), 6, '0')
    FROM regexp_match(
        regexp_replace(upper(regexp_replace(coalesce(grant_id, ''), '\s+', '', 'g')), '^NIH', ''),
        '^[0-9]?([A-Z][0-9A-Z][0-9A-Z])-?([A-Z]{2})-?([0-9]{4,6})(?![0-9])'
    ) AS m
$$;
COMMENT ON FUNCTION graph.core_project(TEXT) IS
    'NIH core project number (activity + IC + 6-digit serial) from a free-text grant id, '
    'e.g. "5 U54 DK134302-03" -> U54DK134302, "R01 HG012345-02" -> R01HG012345. '
    'NULL when it does not look like an NIH award.';
