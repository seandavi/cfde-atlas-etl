SELECT person AS src, paper AS dst,
       min(position) AS position,
       max(n_authors) AS n_authors,
       bool_or(position = n_authors) AS is_last,
       source,
       max(fetched_at) AS as_of
FROM authorship
GROUP BY person, paper, source
