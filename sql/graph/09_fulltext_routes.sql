-- Routes to "a paper mentions one of the resource's datasets", per program or repository (#135): the PMC
-- full-text scan (cdsci:pmc_fulltext), Europe PMC annotations (epmc), the Data Citation
-- Corpus (datacite:mdc) and the Europe PMC search + JATS scan of #86
-- (cfde-atlas:dataset_mentions). A dataset belongs to a program through hosted_by (DCC
-- portals) or attributed_to (repository datasets, tier-1 seed routes). Papers, not edges:
-- fulltext_only / epmc_only / mdc_only find the paper by that route alone. names_program:
-- papers whose full text names the program (mentions_resource), with or without a dataset id.
WITH program_dataset AS (
    SELECT DISTINCT src AS dataset, dst AS program
    FROM edge_routes WHERE kind IN ('hosted_by', 'attributed_to')
),
m AS (
    SELECT d.program, r.src AS paper,
           bool_or(r.primary_knowledge_source = 'cdsci:pmc_fulltext') AS ft,
           bool_or(r.primary_knowledge_source = 'epmc') AS epmc,
           bool_or(r.primary_knowledge_source = 'datacite:mdc') AS mdc,
           bool_or(r.primary_knowledge_source = 'cfde-atlas:dataset_mentions') AS dm
    FROM edge_routes r JOIN program_dataset d ON d.dataset = r.dst
    WHERE r.kind = 'mentions'
      AND r.primary_knowledge_source IN
          ('cdsci:pmc_fulltext', 'epmc', 'datacite:mdc', 'cfde-atlas:dataset_mentions')
    GROUP BY 1, 2
),
named AS (
    SELECT dst AS program, count(DISTINCT src) AS names_program
    FROM edge_routes WHERE kind = 'mentions_resource' GROUP BY 1
),
per_program AS (
    SELECT program,
           count(*) AS papers,
           count(*) FILTER (WHERE ft) AS fulltext,
           count(*) FILTER (WHERE epmc) AS epmc,
           count(*) FILTER (WHERE mdc) AS mdc,
           count(*) FILTER (WHERE dm) AS epmc_search_jats,
           count(*) FILTER (WHERE ft AND NOT (epmc OR mdc OR dm)) AS fulltext_only,
           count(*) FILTER (WHERE epmc AND NOT (ft OR mdc OR dm)) AS epmc_only,
           count(*) FILTER (WHERE mdc AND NOT (ft OR epmc OR dm)) AS mdc_only,
           count(*) FILTER (WHERE ft AND epmc) AS fulltext_and_epmc
    FROM m GROUP BY 1
)
SELECT replace(program, 'resource:', '') AS resource, p.* EXCLUDE (program), n.names_program
FROM per_program p FULL JOIN named n USING (program)
ORDER BY papers DESC NULLS LAST, names_program DESC
