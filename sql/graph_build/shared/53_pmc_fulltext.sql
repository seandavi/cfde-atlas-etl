-- PMC open-access full-text mentions (#135) from the pmc_fulltext_mentions staging run
-- (scripts/stage_lake.py over cdsci-lake lake.pmc.accession_mention / name_mention): one row per
-- occurrence with W3C Web Annotation anchors. Text is republished only where the article's
-- license allows (#106): CC BY and CC0; never author manuscripts, NO-CC CODE or ND; NC licenses
-- not yet decided, so not published.
CREATE OR REPLACE TEMP TABLE pmc_run AS
    SELECT finished_at::TIMESTAMPTZ AS as_of
    FROM read_json('{{staged:pmc_fulltext_mentions}}/manifest.json');
CREATE OR REPLACE MACRO pmc_as_of() AS (SELECT as_of FROM pmc_run);

CREATE OR REPLACE TEMP TABLE pmc_papers AS
    SELECT COALESCE('pmid:' || pmid, 'epmc:PMC:' || pmcid) AS paper_id, *,
           COALESCE(license IN ('CC BY', 'CC0'), FALSE) AS text_ok
    FROM '{{staged:pmc_fulltext_mentions}}/papers.parquet';

-- One anchor per occurrence; the text fields are NULL unless the license allows them.
CREATE OR REPLACE MACRO pmc_anchor(m, ok) AS
    {passage_sha: m.passage_sha, passage_index: m.passage_index, section_type: m.section_type,
     "start": m.start_offset, "end": m.end_offset, quote_sha: m.quote_sha,
     exact: CASE WHEN ok THEN m.exact END, prefix: CASE WHEN ok THEN m.prefix END,
     suffix: CASE WHEN ok THEN m.suffix END, sentence: CASE WHEN ok THEN m.sentence END};

-- Edges as table macros: they read n_dataset, which the node step builds after shared/, and
-- both nodes/paper.sql (papers with an edge) and the edge files call them.
-- ponytail: up to 10 anchors per edge (n_mentions counts them all); a paper listing one
-- accession in 50 table rows would otherwise carry 50 sentences.
CREATE OR REPLACE MACRO pmc_dataset_edges() AS TABLE
    WITH m AS (
        SELECT p.paper_id, p.pmcid, p.license, p.text_ok,
               COALESCE(d1.node_id, d2.node_id) AS dst, x
        FROM '{{staged:pmc_fulltext_mentions}}/dataset_mentions.parquet' x
        JOIN pmc_papers p USING (pmcid)
        LEFT JOIN n_dataset d1 ON d1.node_id = 'dataset:' || x.identifier
        LEFT JOIN n_dataset d2 ON d2.node_id = 'dataset:' || x.alt_identifier
    )
    SELECT paper_id AS src, dst, min(pmcid) AS pmcid, min(license) AS license,
           list_sort(list_distinct(list(x.section_type))) AS sections,
           list_sort(list_distinct(list(x.accession))) AS names,
           count(*) AS n_mentions,
           list(pmc_anchor(x, text_ok) ORDER BY x.passage_index, x.start_offset)[1:10] AS anchors
    FROM m WHERE dst IS NOT NULL
    GROUP BY paper_id, dst;

-- Data release a sentence states for a program: GTEx 4, 6, 6p, 7, 8, 9, 10 and the IMPC's numbered
-- data releases (KOMP2); NULL elsewhere (#154). The other programs' version strings are mostly
-- software versions or 16S regions (HMP "V1-V3"), so they aren't read. Portal URLs are dropped
-- first: "GTEx portal (https://gtexportal.org, v8)".
CREATE OR REPLACE MACRO program_version(program, s) AS nullif(lower(CASE program
    WHEN 'gtex' THEN
        coalesce(nullif(regexp_extract(
            regexp_replace(s, '(?:https?://|www\.)?[a-z0-9.-]*gtexportal\.org[^\s);,]*', ' ', 'gi'),
            '(?i)(?:GTEx|Genotype[- ]Tissue Expression)(?:\.|[^.;]{0,60}?[^A-Za-z0-9.])'
            || '(?:v|ver|version|release)[\s_.-]{0,2}v?(4|6p?|7|8|9|10)(?:\.0)?(?:[^.\dA-Za-z]|\.?\s|\.?$)', 1), ''),
          regexp_extract(s, '(?i)\b(?:v|version|release)[\s_.-]{0,2}v?(4|6p?|7|8|9|10)(?:\.0)?\)? '
            || '(?:release )?(?:of|from) (?:the )?(?:GTEx|Genotype[- ]Tissue)', 1))
    WHEN 'komp2' THEN regexp_extract(s, '(?i)\b(?:data[ -]releases?|(?:IMPC|Consortium)\)?,? \(?release|DR'
            || '|\(release|releases/release)[\s_.-]{0,3}(?:DR|v)?\s?([12]?\d(?:\.\d)?)\b(?:[^-\d]|$)', 1)
    END), '');

-- Program names: only the mentions the stage judged to name the program (an unambiguous name,
-- or an ambiguous acronym with context or the full name in the same paper), plus DCC portal ids
-- that identify one program. `kinds` says which anchor kinds back the edge (#152): name | url |
-- umbrella_alias (IMPC for KOMP2, the Connectivity Map for LINCS) | accession.
CREATE OR REPLACE MACRO pmc_program_edges() AS TABLE
    SELECT p.paper_id AS src, 'resource:' || x.program AS dst, min(p.pmcid) AS pmcid,
           min(p.license) AS license,
           list_sort(list_distinct(list(x.section_type))) AS sections,
           list_sort(list_distinct(list(x.name))) AS names,
           list_sort(list_distinct(list(x.kind))) AS kinds,
           coalesce(list_sort(list_distinct(list(program_version(x.program, x.sentence))
               FILTER (WHERE program_version(x.program, x.sentence) IS NOT NULL))), []) AS versions,
           count(*) AS n_mentions,
           list(pmc_anchor(x, p.text_ok) ORDER BY x.passage_index, x.start_offset)[1:10] AS anchors
    FROM '{{staged:pmc_fulltext_mentions}}/program_mentions.parquet' x
    JOIN pmc_papers p USING (pmcid)
    WHERE x.judgment IN ('unambiguous', 'context', 'full_name_in_paper')
    GROUP BY p.paper_id, x.program;
