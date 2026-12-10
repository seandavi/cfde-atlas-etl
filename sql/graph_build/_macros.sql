-- DuckDB ports of the Postgres graph.* helper functions (migrations 0039, 0040, 0042).
-- DuckDB regexes are RE2: no \m \M (use \b) and no lookahead, so core_project() matches
-- the trailing non-digit explicitly. Postgres \s also matches Unicode spaces (U+2005 in
-- "P. R. China"), hence [\s\pZ] there. Postgres has initcap(); DuckDB does not.

CREATE OR REPLACE MACRO initcap(s) AS
    array_to_string(list_transform(regexp_extract_all(s, '[\pL\pN]+|[^\pL\pN]+'),
                                   w -> upper(left(w, 1)) || lower(substr(w, 2))), '');

-- Person keys (#113): person:orcid:<ORCID> when the record carries a well-formed ORCID,
-- else person:name:<last name> <first initial> (graph.person_key() plus the name: prefix).
CREATE OR REPLACE MACRO person_key(last_name, first_name) AS
    CASE WHEN NULLIF(trim(last_name), '') IS NULL THEN NULL ELSE
        'person:name:' || lower(regexp_replace(trim(last_name), '\s+', ' ', 'g'))
        || COALESCE(' ' || lower(left(NULLIF(trim(first_name), ''), 1)), '')
    END;

-- Bare ORCID (0000-0002-1825-0097) from a bare or URL form; null when malformed
-- (Europe PMC has a few with the check digit cut off). ponytail: no checksum check.
CREATE OR REPLACE MACRO orcid(s) AS
    NULLIF(upper(regexp_extract(s, '(\d{4}-\d{4}-\d{4}-\d{3}[\dXx])(\D|$)', 1)), '');

CREATE OR REPLACE MACRO org_name(affiliation) AS (
    SELECT lower(regexp_replace(regexp_replace(seg, '^[\s\x{00a0}.]+|[\s\x{00a0}.]+$', '', 'g'),
                                '[\s\x{00a0}]+', ' ', 'g'))
    FROM (
        SELECT unnest(segs) AS seg, generate_subscripts(segs, 1) AS n
        FROM (SELECT regexp_split_to_array(regexp_replace(affiliation, '\S+@\S+', '', 'g'), '[,;]') AS segs)
    )
    WHERE regexp_matches(seg, '(universi|college|institut|hospital|clinic|foundation|academy|centre|center|school|laborator|national|inc\.?\s*$|corporation|ltd)', 'i')
      AND NOT regexp_matches(trim(seg), '^(the )?(department|dept|division|program|programme|section|unit|graduate|laboratory of|lab of)', 'i')
    ORDER BY CASE
                 WHEN regexp_matches(seg, '(universi|college)', 'i') THEN 1
                 WHEN regexp_matches(seg, '(institut|hospital|clinic|foundation|academy|national|inc|corporation|ltd)', 'i') THEN 2
                 ELSE 3
             END, n
    LIMIT 1
);

-- ponytail: indexes the email-stripped split by the unstripped segment count, as 0039 does.
CREATE OR REPLACE MACRO _org_country_seg(affiliation) AS
    regexp_replace(regexp_replace(
        list_extract(regexp_split_to_array(regexp_replace(affiliation, '\S+@\S+', '', 'g'), ','),
                     len(regexp_split_to_array(affiliation, ','))),
        '^[\s\x{00a0}.]+|[\s\x{00a0}.]+$', '', 'g'), '[\s\x{00a0}]+', ' ', 'g');

CREATE OR REPLACE MACRO org_country(affiliation) AS
    CASE
        WHEN regexp_matches(affiliation, '\b(USA|U\.S\.A|United States)\b', 'i')
          OR regexp_matches(affiliation, ',\s*[A-Z]{2}\s+\d{5}') THEN 'United States'
        WHEN regexp_matches(_org_country_seg(affiliation), '^(UK|U\.K|England|Scotland|Wales|Northern Ireland|United Kingdom)$', 'i') THEN 'United Kingdom'
        WHEN regexp_matches(_org_country_seg(affiliation), '^(P\.?[\s\pZ]*R\.?[\s\pZ]*China|People.s Republic of China|China)$', 'i') THEN 'China'
        WHEN regexp_matches(_org_country_seg(affiliation), '^(the )?Netherlands$', 'i') THEN 'Netherlands'
        WHEN regexp_matches(_org_country_seg(affiliation), '^(South Korea|Republic of Korea|Korea)$', 'i') THEN 'South Korea'
        ELSE NULLIF(initcap(_org_country_seg(affiliation)), '')
    END;

CREATE OR REPLACE MACRO _core_project_norm(grant_id) AS
    regexp_replace(upper(regexp_replace(coalesce(grant_id, ''), '\s+', '', 'g')), '^NIH', '');

CREATE OR REPLACE MACRO _core_project_part(grant_id, i) AS
    regexp_extract(_core_project_norm(grant_id),
                   '^[0-9]?([A-Z][0-9A-Z][0-9A-Z])-?([A-Z]{2})-?([0-9]{4,6})([^0-9]|$)', i);

CREATE OR REPLACE MACRO core_project(grant_id) AS
    CASE WHEN _core_project_part(grant_id, 1) <> '' THEN
        _core_project_part(grant_id, 1) || _core_project_part(grant_id, 2)
        || lpad(ltrim(_core_project_part(grant_id, 3), '0'), 6, '0')
    END;

CREATE OR REPLACE MACRO reporter_org_affiliation(org) AS
    NULLIF(concat_ws(', ', org ->> 'org_name', org ->> 'org_city', org ->> 'org_state',
                     org ->> 'org_country'), '');

CREATE OR REPLACE MACRO epmc_paper_id(pmid, source, epmc_id) AS
    CASE WHEN pmid IS NOT NULL THEN 'pmid:' || pmid ELSE 'epmc:' || source || ':' || epmc_id END;
