SELECT person_key(pi ->> 'last_name', pi ->> 'first_name') AS src,
       'grant:' || core_project_number AS dst,
       pi ->> 'profile_id' AS nih_profile_id,
       source,
       max(fetched_at) AS as_of
FROM (SELECT core_project_number, source, fetched_at,
             unnest(CAST(rec -> 'principal_investigators' AS JSON[])) AS pi
      FROM grant_details)
WHERE person_key(pi ->> 'last_name', pi ->> 'first_name') IS NOT NULL
GROUP BY ALL
