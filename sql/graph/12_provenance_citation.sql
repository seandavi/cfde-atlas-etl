-- Provenance-citation rate (#154): of the papers that reuse a program's data, how many say which
-- data: a dataset identifier of the program (accession, portal id, DOI, dbGaP phs) or a numbered
-- data release (GTEx, IMPC only). Per program, CFDE-funded and independent papers apart, over all
-- years and for each of the last six; provenance_rate (`graph_pgq --shell`) has every year with
-- its counts. Only papers whose full text was scanned count: an abstract rarely gives an
-- accession. Identifiers in supplementary files aren't seen, so the rate is a floor.
CREATE OR REPLACE TEMP TABLE provenance AS
    WITH cited AS (
        SELECT DISTINCT c.src AS paper, p.program FROM cites_dataset c JOIN program_of p ON p.dataset = c.dst
        LEFT JOIN mention_attribution a ON a.src = c.src AND a.dst = c.dst
        WHERE coalesce(a.attribution_probability, 1) >= 0.5
    ),
    text AS (
        SELECT t.src AS paper, k.program, bool_or(accession) AS accession, bool_or(version) AS version
        FROM program_text t JOIN program_key k ON k.node_id = t.dst GROUP BY ALL
    )
    SELECT DISTINCT u.paper, u.program, p.pub_year AS year,
           CASE WHEN g.grp = 'independent' THEN 'independent' ELSE 'CFDE-funded' END AS grp,
           (c.paper IS NOT NULL OR coalesce(t.accession, FALSE)) AS identifier,
           coalesce(t.version, FALSE) AS release
    FROM program_use u
    JOIN paper p ON p.node_id = u.paper
    JOIN paper_group g ON g.paper = u.paper
    LEFT JOIN cited c ON c.paper = u.paper AND c.program = u.program
    LEFT JOIN text t ON t.paper = u.paper AND t.program = u.program
    WHERE u.use = 'reuse' AND u.paper IN (SELECT src FROM program_text);
CREATE OR REPLACE TEMP TABLE provenance_rate AS
    SELECT program, grp, year, count(*) AS reuse_papers,
           count(*) FILTER (WHERE identifier) AS with_identifier,
           count(*) FILTER (WHERE release) AS with_release,
           count(*) FILTER (WHERE identifier OR release) AS with_either,
           round(100.0 * with_either / reuse_papers, 1) AS pct
    FROM provenance GROUP BY program, grp, year;
SELECT r.label AS program, grp, sum(reuse_papers)::INT AS papers,
       sum(with_identifier)::INT AS with_id, sum(with_release)::INT AS with_release,
       sum(with_either)::INT AS "either", round(100.0 * sum(with_either) / sum(reuse_papers), 1) AS pct,
       max(pct) FILTER (WHERE year = 2021) AS y2021, max(pct) FILTER (WHERE year = 2022) AS y2022,
       max(pct) FILTER (WHERE year = 2023) AS y2023, max(pct) FILTER (WHERE year = 2024) AS y2024,
       max(pct) FILTER (WHERE year = 2025) AS y2025, max(pct) FILTER (WHERE year = 2026) AS y2026
FROM provenance_rate p JOIN resource r ON r.node_id = p.program
GROUP BY r.label, grp ORDER BY grp DESC, papers DESC
