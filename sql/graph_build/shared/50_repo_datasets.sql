-- Repository datasets (dbGaP, GEO, BioProject, SRA study) from the repo_datasets staging run
-- (scripts/stage_repo_datasets.py, #114). Node ids: dataset:dbgap:phs000424 (no version),
-- dataset:geo:GSE…, dataset:bioproject:PRJNA…, dataset:sra:SRP…
CREATE OR REPLACE MACRO repo_ns(accession_type) AS
    CASE accession_type WHEN 'dbgap_study' THEN 'dbgap' WHEN 'geo_series' THEN 'geo'
                        WHEN 'bioproject' THEN 'bioproject' WHEN 'sra_study' THEN 'sra' END;
CREATE OR REPLACE MACRO repo_ns_of(accession) AS
    CASE WHEN accession LIKE 'phs%' THEN 'dbgap' WHEN accession LIKE 'GSE%' THEN 'geo'
         WHEN accession LIKE 'PRJ%' THEN 'bioproject' ELSE 'sra' END;
-- as_of for rows from this staging run: when the run finished (its manifest).
CREATE OR REPLACE TEMP TABLE repo_run AS
    SELECT finished_at::TIMESTAMPTZ AS as_of FROM read_json('{{staged:repo_datasets}}/manifest.json');
CREATE OR REPLACE MACRO repo_as_of() AS (SELECT as_of FROM repo_run);

CREATE OR REPLACE TEMP TABLE repo_datasets AS
    SELECT 'dataset:' || repo_ns(accession_type) || ':' || accession AS node_id, *,
           repo_ns(accession_type) || ':' || accession AS identifier,
           repo_as_of() AS as_of
    FROM '{{staged:repo_datasets}}/datasets.parquet';

-- Tier-1, non-excluded seed rows of repository datasets: the program attribution routes.
CREATE OR REPLACE TEMP TABLE repo_seed AS
    SELECT d.node_id, s.program, p.slug, s.route, s.evidence
    FROM '{{staged:repo_datasets}}/seed.parquet' s
    JOIN repo_datasets d ON d.accession = s.accession AND d.accession_type = s.accession_type
    JOIN '{{staged:repo_datasets}}/programs.parquet' p USING (program)
    WHERE s.tier = 1 AND NOT s.excluded;

CREATE OR REPLACE TEMP TABLE repo_links AS
    SELECT 'pmid:' || l.pmid AS src, d.node_id AS dst, l.route, l.detail, l.pmcid
    FROM '{{staged:repo_datasets}}/links.parquet' l
    JOIN repo_datasets d USING (accession);
