WITH p AS (
    SELECT person, orcid, source, fetched_at FROM authorship
    UNION ALL
    SELECT person_key(pi ->> 'last_name', pi ->> 'first_name'), NULL, source, fetched_at
    FROM (SELECT source, fetched_at, unnest(CAST(rec -> 'principal_investigators' AS JSON[])) AS pi
          FROM grant_details)
)
SELECT person AS node_id,
       person AS label,
       list_sort(list_distinct(list(orcid))) AS orcids,
       list_sort(list_distinct(list(source))) AS source,
       max(fetched_at) AS as_of
FROM p
WHERE person IS NOT NULL
GROUP BY person
