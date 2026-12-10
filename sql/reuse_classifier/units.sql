-- Classifier input (#136): one unit per (paper, dataset) and (paper, program) pair with mention
-- text. Reads the latest graph build ({{graph}}: its mentions / mentions_resource edges, nodes)
-- and, for the text the published edges leave out (#106), the staged full-text slice
-- ({{pmc}}) and raw.dataset_mentions (pg). Internal use only: the text goes to the model, the
-- staged predictions carry no text.
WITH ft AS (  -- full-text anchors -> their sentences, whatever the license
    SELECT e.src, e.dst, x.section_type AS section, x.sentence, x.exact, e.a.passage_index, e.a."start"
    FROM (SELECT src, dst, unnest(from_json(evidence -> 'anchors',
                 '[{"passage_sha":"VARCHAR","passage_index":"BIGINT","start":"BIGINT"}]')) AS a,
                 evidence ->> 'pmcid' AS pmcid
          FROM '{{graph}}/edges/mentions.parquet'
          WHERE primary_knowledge_source = 'cdsci:pmc_fulltext') e
    JOIN '{{pmc}}/dataset_mentions.parquet' x
      ON x.pmcid = e.pmcid AND x.passage_sha = e.a.passage_sha AND x.start_offset = e.a."start"
),
heur AS (
    SELECT 'pmid:' || pmid AS pid, 'epmc:PMC:' || pmcid AS cid, 'dataset:' || identifier AS dst,
           sections[1] AS section, sentence, raw_match AS exact, context
    FROM pg.raw.dataset_mentions
),
heur_edges AS (
    SELECT e.src, e.dst, h.section, h.sentence, h.exact, h.context
    FROM '{{graph}}/edges/mentions.parquet' e
    JOIN heur h ON e.dst = h.dst AND e.src IN (h.pid, h.cid)
    WHERE e.primary_knowledge_source = 'cfde-atlas:dataset_mentions'
),
ds_text AS (
    SELECT src, dst,
           list_distinct(list({section: section, sentence: sentence, exact: exact}
                              ORDER BY passage_index, "start")) AS mentions,
           NULL AS context
    FROM ft GROUP BY src, dst
    UNION ALL
    SELECT src, dst, [{section: section, sentence: sentence, exact: exact}], context FROM heur_edges
),
ds AS (
    SELECT src, dst, flatten(list(mentions)) AS mentions, max(context) AS context
    FROM ds_text GROUP BY src, dst
),
prog AS (  -- dataset -> program: asserted (C2M2, DCC-hosted) or predicted (repository routes)
    SELECT src AS dataset, dst AS program, method AS attribution_route FROM (
        SELECT src, dst, method,
               row_number() OVER (PARTITION BY src ORDER BY method = 'r1_c2m2' DESC, method) AS r
        FROM '{{graph}}/edges/attributed_to.parquet') WHERE r = 1
    UNION ALL
    SELECT DISTINCT h.src, h.dst, 'hosted_by'
    FROM '{{graph}}/edges/hosted_by.parquet' h
    JOIN '{{graph}}/nodes/resource.parquet' r ON r.node_id = h.dst AND r.resource_type = 'program'
    WHERE h.src NOT IN (SELECT src FROM '{{graph}}/edges/attributed_to.parquet')
),
pr AS (
    SELECT e.src, e.dst, list_distinct(list({section: x.section_type, sentence: x.sentence, exact: x.exact}
                                            ORDER BY x.passage_index, x.start_offset)) AS mentions
    FROM (SELECT src, dst, unnest(from_json(evidence -> 'anchors',
                 '[{"passage_sha":"VARCHAR","passage_index":"BIGINT","start":"BIGINT"}]')) AS a,
                 evidence ->> 'pmcid' AS pmcid
          FROM '{{graph}}/edges/mentions_resource.parquet') e
    JOIN '{{pmc}}/program_mentions.parquet' x
      ON x.pmcid = e.pmcid AND x.passage_sha = e.a.passage_sha AND x.start_offset = e.a."start"
    GROUP BY e.src, e.dst
)
SELECT 'dataset' AS kind, ds.src, ds.dst, p.label AS paper_title, d.label AS dataset_title,
       prog.program, prog.attribution_route, ds.mentions, ds.context
FROM ds
LEFT JOIN '{{graph}}/nodes/paper.parquet' p ON p.node_id = ds.src
LEFT JOIN '{{graph}}/nodes/dataset.parquet' d ON d.node_id = ds.dst
LEFT JOIN prog ON prog.dataset = ds.dst
UNION ALL
SELECT 'program', pr.src, pr.dst, p.label, NULL, pr.dst, NULL, pr.mentions, NULL
FROM pr LEFT JOIN '{{graph}}/nodes/paper.parquet' p ON p.node_id = pr.src
ORDER BY kind, src, dst
