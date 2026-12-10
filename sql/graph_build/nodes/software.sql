-- GitHub repositories with a software_funded_by or software_attributed_to edge (#131)
SELECT software_id(full_name) AS node_id, full_name AS label,
       stargazers_count AS stars, forks_count AS forks, pushed_at AS last_push_at,
       license ->> 'spdx_id' AS license, topics,
       ['github'] AS source, github_as_of() AS as_of
FROM read_json('{{staged?:github}}/repos.ndjson.gz',
    columns = {full_name: 'VARCHAR', stargazers_count: 'INTEGER', forks_count: 'INTEGER',
               pushed_at: 'TIMESTAMPTZ', license: 'JSON', topics: 'VARCHAR[]'})
WHERE software_id(full_name) IN (SELECT src FROM software_grant UNION SELECT src FROM software_drc)
