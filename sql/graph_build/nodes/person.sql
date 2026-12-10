-- ORCID-keyed people (author records with an ORCID) and name-keyed people (the rest,
-- RePORTER PIs and dbGaP requesters). label: the name key, the most frequent one for an ORCID.
WITH p AS (
    SELECT person, name_key, orcid, source, fetched_at FROM authorship
    UNION ALL
    SELECT person_key(pi ->> 'last_name', pi ->> 'first_name'),
           person_key(pi ->> 'last_name', pi ->> 'first_name'), NULL, source, fetched_at
    FROM (SELECT source, fetched_at, unnest(CAST(rec -> 'principal_investigators' AS JSON[])) AS pi
          FROM grant_details)
    UNION ALL
    -- DCC deposit records (#118): portal contributors, DataCite creators, exRNA PIs
    SELECT person, name_key, orcid, source, fetched_at FROM dcc_creator
    UNION ALL
    -- dbGaP approved requesters (#115), name-keyed
    SELECT person, person, NULL, 'dbgap_requesters', as_of FROM dbgap_requests
    UNION ALL
    -- SPARC dataset contributors (#99)
    SELECT person, name_key, orcid, 'pennsieve', as_of FROM sparc_contributors
)
SELECT person AS node_id,
       substr(mode(name_key ORDER BY name_key), length('person:name:') + 1) AS label,
       any_value(orcid) AS orcid,
       CASE WHEN any_value(orcid) IS NULL THEN 'name' ELSE 'orcid' END AS method,
       list_sort(list_distinct(list(source))) AS source,
       max(fetched_at) AS as_of
FROM p
WHERE person IS NOT NULL
GROUP BY person
