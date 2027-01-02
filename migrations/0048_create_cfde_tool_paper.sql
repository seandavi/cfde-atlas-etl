-- 0048 — Papers that name a CFDE tool in their full text (#153). Written by flows.tool_papers.

CREATE TABLE IF NOT EXISTS raw.cfde_tool_paper (
    tool       TEXT NOT NULL,
    pmcid      TEXT NOT NULL,
    pmid       BIGINT,
    pub_year   INTEGER,
    in_methods BOOLEAN NOT NULL,
    n_mentions BIGINT NOT NULL,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tool, pmcid)
);
COMMENT ON TABLE raw.cfde_tool_paper IS
    'PMC open-access papers whose full text names a CFDE tool, one row per tool and paper '
    '(cdsci-lake lake.pmc.name_mention through scripts/stage_lake.py). Replaced on every load.';

CREATE OR REPLACE VIEW analytics.cfde_tool_use_by_year AS
WITH p AS (
    SELECT t.*, EXISTS (SELECT 1 FROM analytics.publications a WHERE a.pmid = t.pmid) AS awardee
    FROM raw.cfde_tool_paper t
)
SELECT
    tool,
    pub_year,
    count(*) FILTER (WHERE in_methods AND NOT awardee) AS methods_papers,
    count(*) FILTER (WHERE NOT awardee) AS papers,
    count(*) FILTER (WHERE in_methods AND awardee) AS awardee_methods_papers,
    count(*) FILTER (WHERE awardee) AS awardee_papers,
    max(fetched_at) AS data_refreshed_at
FROM p
GROUP BY tool, pub_year;
COMMENT ON VIEW analytics.cfde_tool_use_by_year IS
    'Papers that name a CFDE tool, per tool and publication year, without papers of CFDE awards. '
    'PMC open-access full text only, so a floor; the newest year is incomplete. Naming a tool in '
    'Methods usually means using it, but can also describe it. Papers that only cite a tool''s '
    'article or give its URL are missed. Validation: docs/graph.md.';
COMMENT ON COLUMN analytics.cfde_tool_use_by_year.tool IS
    'Tool name. Enrichr, Harmonizome, DrugCentral, GlyGen and SigCom LINCS predate or were not '
    'made by CFDE alone; the CFDE platform itself is CFDE Workbench, Data Distillery and '
    'Playbook Workflow Builder.';
COMMENT ON COLUMN analytics.cfde_tool_use_by_year.pub_year IS
    'Publication year (iCite). NULL when the paper has no known PMID.';
COMMENT ON COLUMN analytics.cfde_tool_use_by_year.methods_papers IS
    'Papers naming the tool in a Methods section, without CFDE awardee papers. The headline count.';
COMMENT ON COLUMN analytics.cfde_tool_use_by_year.papers IS
    'Papers naming the tool in any section, references included, without CFDE awardee papers.';
COMMENT ON COLUMN analytics.cfde_tool_use_by_year.awardee_methods_papers IS
    'Same as methods_papers, for papers in analytics.publications (linked to a CFDE award).';
COMMENT ON COLUMN analytics.cfde_tool_use_by_year.awardee_papers IS
    'Same as papers, for papers in analytics.publications (linked to a CFDE award).';
COMMENT ON COLUMN analytics.cfde_tool_use_by_year.data_refreshed_at IS 'When the rows were loaded.';
