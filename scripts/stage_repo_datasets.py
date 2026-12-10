"""Stage the CFDE slice of repository datasets (dbGaP, GEO, BioProject, SRA) from cdsci-lake (#114).

The lake-reading stage of the repository-dataset graph kinds: it writes files with
`cfde_atlas_etl.staging.stage("repo_datasets")`, and the graph build reads only those
files (sql/graph_build, `staged('repo_datasets', ...)`). Ported from experiments/reuse
(build_seed.py, mdc_route.py, mentions.py; docs/reuse/cfde-dataset-inventory.md).
Runs in the cdsci-lake environment (DuckDB >= 1.5 with ducklake), not this package's:

    cd ~/Documents/git/cdsci-lake
    set -a; . ~/Documents/git/cfde-atlas-etl/.env; set +a      # DATABASE_URL (atlas, read-only)
    CU_OPENALEX_LAKE_BACKEND=postgres uv run python \\
        <cfde-atlas-etl>/scripts/stage_repo_datasets.py

Reads (read-only): lake.reporter.{projects,publink}, lake.omicidx.{geo_series,bioproject,
sra_study,publication_accession_linkage}, lake.europepmc.annotations, lake.icite.metadata;
atlas Postgres c2m2.* and analytics.{core_projects,publications}; the DataCite/MDC Data
Citation Corpus parquet (MDC_CORPUS); config.yaml (CFDE ecosystem FOAs);
dbgap_flagship.tsv next to this script. Writes <DATA_DIR>/raw/repo_datasets/<date>/:

  programs         program, slug                             slug = resource:<slug> node (C2M2 DCC id)
  program_grants   program, core_project_num, how            program grant set
  program_pmids    program, pmid                              RePORTER publink of those grants
  seed             program, repository, accession, accession_type, route, evidence, tier, excluded
                   every route and tier, as build_seed.py (land whole; the build filters)
  datasets         accession, accession_type, repository, title, in_seed
                   tier-1, non-excluded GEO/BioProject/SRA-study/dbGaP seeds plus their
                   one-hop part_of partners (BioProject, SRA study, SuperSeries)
  part_of          child, parent, relation, source           GSE/SRP -> BioProject, GSE -> SuperSeries
  links            pmid, pmcid, accession, route, detail     one row per paper, dataset and route:
                   epmc (detail = annotation database), mdc (detail = MDC source),
                   repo_link (detail = linkage source)
  papers           pmid, doi, title, year                    iCite metadata of the linked papers

The manifest records the lake snapshot and each table's snapshot_version.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import yaml
from cdsci.lake import lake_connect

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
from cfde_atlas_etl.staging import stage  # noqa: E402

MDC = os.environ.get(
    "MDC_CORPUS",
    "/data/davsean/data/data-citation-corpus/v4.1/data_citation_corpus_v4.1.parquet",
)
REPO_TYPES = ("geo_series", "bioproject", "sra_study", "dbgap_study")

# program: (C2M2 dcc_id suffix or None, RePORTER title regex); experiments/reuse/programs.py
PROGRAMS = {
    "4DN": ("4dn", r"4D Nucleome|\b4DN\b"),
    "Bridge2AI-CM4AI": ("cm4ai", r"CM4AI|Cell Maps for Artificial Intelligence"),
    "Bridge2AI-Voice": ("b2ai_voice", r"Bridge2AI.{0,40}Voice|Voice as a Biomarker"),
    "exRNA": ("exrna", r"exRNA|[Ee]xtracellular RNA|ERCC|Extracellular Communication"),
    "GlyGen": ("glygen", r"GlyGen"),
    "GTEx": ("gtex", r"GTEx|Genotype-Tissue Expression|Genotype Tissue Expression"),
    "HMP": ("hmp", r"Human Microbiome Project|\biHMP\b|\bHMP\b"),
    "HuBMAP": ("hubmap", r"HuBMAP|Human BioMolecular Atlas"),
    "IDG": ("idg", r"Illuminating the Druggable Genome|\bIDG\b"),
    "Kids First": ("kidsfirst", r"Kids First|Gabriella Miller"),
    "LINCS": ("lincs", r"LINCS|Library of Integrated Network"),
    "Metabolomics": (
        "metabolomics",
        r"Metabolomics Workbench|Metabolomics Data Repository|Common Fund Metabolomics|Regional Comprehensive Metabolomics",
    ),
    "SCGE": ("scge", r"Somatic Cell Genome Editing|\bSCGE\b"),
    "SenNet": ("sennet", r"SenNet|Cellular Senescence Network"),
    "SPARC": ("sparc", r"\bSPARC\b|Stimulating Peripheral Activity"),
    "MoTrPAC": (None, r"MoTrPAC|Molecular Transducers of Physical Activity"),
    "KOMP2": (None, r"KOMP2?\b|Knockout Mouse Phenotyping"),
}
# Parent cohorts an exRNA xref points to: a mention is about the cohort, not exRNA data.
EXCLUDE_SEEDS = {("exRNA", "phs000007"), ("exRNA", "phs001692"), ("exRNA", "phs001695")}
# Title matches only through a one-year supplement; the parent award is not program work.
EXCLUDE_GRANTS = {"P51RR000166", "P41GM108569"}
# Strict program names in repository free text (r3_name, tier 2).
NAME_RE = {
    "4DN": r"4D Nucleome|\b4DN\b",
    "HuBMAP": r"HuBMAP|Human BioMolecular Atlas",
    "SenNet": r"SenNet|Cellular Senescence Network",
    "GTEx": r"\bGTEx\b|Genotype-Tissue Expression",
    "HMP": r"Human Microbiome Project|\biHMP\b",
    "Kids First": r"Kids First|Gabriella Miller",
    "LINCS": r"\bLINCS\b",
    "MoTrPAC": r"MoTrPAC|Molecular Transducers of Physical Activity",
    "exRNA": r"Extracellular RNA Communication|\bERCC2?\b Consortium|exRNA Atlas",
    "SCGE": r"Somatic Cell Genome Editing",
    "KOMP2": r"\bKOMP2?\b|Knockout Mouse Phenotyping",
    "Bridge2AI-CM4AI": r"CM4AI|Bridge2AI",
    "SPARC": r"\bSPARC (program|consortium|portal)|Stimulating Peripheral Activity",
    "IDG": r"Illuminating the Druggable Genome",
    "Metabolomics": r"Metabolomics Workbench",
}

# C2M2 routes (r1): run inside Postgres, where the regex filters push down.
R1_C2M2 = r"""
select p.program, p.repository, p.accession, p.accession_type, 'r1_c2m2' route, p.evidence from (
  select case when dcc_id like '%hubmap' then 'HuBMAP' when dcc_id like '%sennet' then 'SenNet'
              when dcc_id like '%sparc' then 'SPARC' else 'Bridge2AI-CM4AI' end program,
         'DataCite' repository, lower(substring(persistent_id from '10\.\d{4,}/\S+')) accession, 'doi' accession_type,
         'c2m2.collection.persistent_id' evidence
  from c2m2.collection where persistent_id ~* '10\.\d{4,}/' and dcc_id ~ '(hubmap|sennet|sparc|cm4ai)'
  union select 'Bridge2AI-CM4AI', 'DataCite', lower(substring(persistent_id from '10\.\d{4,}/\S+')), 'doi', 'c2m2.file.persistent_id'
  from c2m2.file where dcc_id like '%cm4ai' and persistent_id ~* '10\.\d{4,}/'
  union select case when dcc_id like '%kidsfirst' then 'Kids First' when dcc_id like '%hubmap' then 'HuBMAP' else 'HMP' end,
         'dbGaP', substring(dbgap_study_id from 'phs\d{6}'), 'dbgap_study', 'c2m2.file.dbgap_study_id'
  from (select distinct dcc_id, dbgap_study_id from c2m2.file where dbgap_study_id ~ 'phs\d{6}') f
  union select 'exRNA', case when x like 'geo:%' then 'GEO' else 'dbGaP' end,
         substring(x from '(GSE\d+|phs\d{6})'), case when x like 'geo:%' then 'geo_series' else 'dbgap_study' end,
         'c2m2.collection.persistent_id xref'
  from (select unnest(string_to_array(persistent_id, ',')) x from c2m2.collection where dcc_id like '%exrna') e
  where x ~ '(GSE\d+|phs\d{6})'
  union select 'HMP', 'SRA', substring(local_id from 'SRS\d+'), 'sra_sample', 'c2m2.collection.local_id'
  from c2m2.collection where dcc_id like '%hmp' and local_id ~ 'SRS\d+'
  union select 'HMP', 'SRA', substring(local_id from 'SRR\d+'), 'sra_run', 'c2m2.file.local_id'
  from c2m2.file where dcc_id like '%hmp' and local_id ~ 'SRR\d+'
  union select 'GEO-DCC (not a program)', 'GEO', substring(project_local_id from 'GSE\d+'), 'geo_series', 'c2m2.biosample.project_local_id'
  from c2m2.biosample where dcc_id like '%ncbigeo' and project_local_id ~ 'GSE\d+'
  union select 'GEO-DCC (not a program)', 'GEO', substring(local_id||' '||coalesce(filename,'') from 'GSE\d+'), 'geo_series', 'c2m2.file.local_id'
  from c2m2.file where dcc_id like '%ncbigeo' and local_id||' '||coalesce(filename,'') ~ 'GSE\d+'
  union select 'Metabolomics', 'Metabolomics Workbench', substring(local_id from 'ST\d{6}'), 'mw_study', 'c2m2.file.local_id'
  from c2m2.file where dcc_id like '%metabolomics' and local_id ~ 'ST\d{6}'
  union select 'LINCS', 'LINCS Data Portal', local_id, 'lincs_dataset', 'c2m2.collection.local_id'
  from c2m2.collection where dcc_id like '%lincs' and local_id ~ '^LDG-'
  union select '4DN', '4DN Data Portal', substring(persistent_id from '4DNFI[0-9A-Z]+'), '4dn_file', 'c2m2.file.persistent_id'
  from c2m2.file where dcc_id like '%4dn' and persistent_id ~ '4DNFI'
  union select 'exRNA', 'exRNA Atlas', project_local_id, 'exrna_study', 'c2m2.project.project_local_id'
  from c2m2.project where dcc_id like '%exrna' and project_local_id ~ '^EXR-'
  union select 'Kids First', 'Kids First DRC', project_local_id, 'kf_study', 'c2m2.file.project_local_id'
  from (select distinct project_local_id from c2m2.file where dcc_id like '%kidsfirst') k where project_local_id ~ '^SD_'
  union select 'SCGE', 'SCGE Toolkit', substring(persistent_id from 'experiment/(\d+)'), 'scge_experiment', 'c2m2.biosample.persistent_id'
  from c2m2.biosample where dcc_id like '%scge' and persistent_id ~ 'experiment/\d+'
) p where p.accession is not null
"""


def values(rows: list[tuple[str, ...]], cols: str) -> str:
    """A VALUES table of string literals."""
    lit = lambda s: "'" + s.replace("'", "''") + "'"  # noqa: E731
    return f"(VALUES {', '.join('(' + ', '.join(map(lit, r)) + ')' for r in rows)}) t({cols})"


def build_seed(con) -> None:
    """Temp tables program_grants, program_pmids, seed (build_seed.py, unchanged logic)."""
    con.sql(
        "create temp table prog as select * from "
        + values([(p, d or "", rx) for p, (d, rx) in PROGRAMS.items()], "program, dcc, title_re")
    )
    cfde_foas = [
        o["id"] for o in yaml.safe_load((REPO / "config.yaml").read_text())["opportunities"]
    ]
    con.sql("""create temp table rp as
      select core_project_num, string_agg(distinct project_title, ' | ') title, list(distinct foa_number) foas,
             bool_or(funding_ics like '%OD:%') od
      from lake.reporter.projects group by 1""")
    # Program grant set: OD-funded projects whose title matches the program, expanded to the
    # program's own FOAs (not the CFDE ecosystem FOAs; not DP1/2/5, which share RFA-RM FOAs).
    con.execute(
        """create temp table program_grants as
    with t as (select program, core_project_num from prog join rp on regexp_matches(rp.title, prog.title_re) where od),
    f as (select distinct t.program, foa from t join (select core_project_num, unnest(foas) foa from rp) u using (core_project_num)
          where regexp_matches(foa, '^(RFA|OTA)-') and foa not in (select unnest(?::varchar[]))),
    e as (select distinct f.program, u.core_project_num from f join (select core_project_num, unnest(foas) foa, od from rp) u using (foa)
          where od and not regexp_matches(u.core_project_num, '^DP[125]')),
    c as (select prog.program, c.core_project_number core_project_num from atlas.analytics.core_projects c
          join prog on regexp_matches(c.core_project_title, prog.title_re))
    select program, core_project_num, string_agg(distinct how, '+' order by how) how from (
      select *, 'title' how from t union all select *, 'foa' from e union all select *, 'cfde_core' from c)
    -- CFDE R03/R25 awards fund reuse of program data; their papers are never the program's own.
    where core_project_num not in (select core_project_number from atlas.analytics.core_projects where activity_code in ('R03', 'R25'))
      and core_project_num not in (select unnest(?::varchar[]))
    group by all""",
        [cfde_foas, sorted(EXCLUDE_GRANTS)],
    )
    con.sql("""create temp table program_pmids as
      select distinct g.program, l.pmid from program_grants g join lake.reporter.publink l on l.project_number = g.core_project_num""")

    con.sql(f"create temp table r1 as select * from postgres_query('atlas', $q${R1_C2M2}$q$)")
    # r2_link: repository-side paper links of program-funded papers; accessions linked to >10
    # papers are umbrella/RefSeq projects (PRJNA33175: 13k papers), not deposits.
    con.sql("""create temp table r2_link as
    select pp.program, case l.accession_type when 'geo_series' then 'GEO' when 'sra_study' then 'SRA' else 'BioProject' end repository,
           l.accession, l.accession_type, 'r2_link' route, 'omicidx.publication_accession_linkage pmid ' || min(l.pmid) evidence
    from lake.omicidx.publication_accession_linkage l join program_pmids pp using (pmid)
    where l.accession not in (select accession from lake.omicidx.publication_accession_linkage group by 1 having count(distinct pmid) > 10)
    group by all""")
    # r2_epmc (tier 2): accessions Europe PMC found in program-funded papers (includes reused data).
    con.sql("""create temp table r2_epmc as
    with a as (
      select pp.program, a.database, upper(a.accession) acc, a.accession raw, a.pmid
      from lake.europepmc.annotations a join program_pmids pp using (pmid)
      where a.database in ('geo','bioproject','dbgap','ega','arrayexpress','gen','metagenomics','doi'))
    select program,
      case when database='geo' then 'GEO' when database='bioproject' then 'BioProject' when database='dbgap' then 'dbGaP'
           when database='ega' then 'EGA' when database='arrayexpress' then 'ArrayExpress' when database='doi' then 'DataCite' else 'SRA' end repository,
      case when database='doi' then lower(raw) when database='dbgap' then regexp_extract(acc, 'PHS\\d{6}').lower() else acc end accession,
      case when database='geo' then 'geo_series' when database='bioproject' then 'bioproject' when database='dbgap' then 'dbgap_study'
           when database='ega' then 'ega' when database='arrayexpress' then 'arrayexpress' when database='doi' then 'doi'
           when acc like '_RP%' then 'sra_study' else 'sra_sample' end accession_type,
      'r2_epmc' route, count(distinct pmid) || ' program-funded paper(s)' evidence
    from a
    where (database='geo' and regexp_matches(acc, '^GSE\\d+$'))
       or database in ('bioproject','dbgap','ega','arrayexpress')
       or (database in ('gen','metagenomics') and regexp_matches(acc, '^[SED]R[PS]\\d+$'))
       or (database='doi' and regexp_matches(lower(raw), '^10\\.(35079|60586|26275|21228|18119)/'))
    group by all""")
    # r3: program grant numbers (tier 1) or strict program names (tier 2) in repository text.
    con.sql(
        "create temp table namere as select * from " + values(list(NAME_RE.items()), "program, re")
    )
    con.sql("""create temp table repotext as
      select 'GEO' repository, accession, 'geo_series' accession_type,
             concat_ws(' ', title, summary, overall_design) txt from lake.omicidx.geo_series
      union all select 'BioProject', accession, 'bioproject', concat_ws(' ', title, description, name) from lake.omicidx.bioproject
      union all select 'SRA', accession, 'sra_study', concat_ws(' ', title, abstract, description) from lake.omicidx.sra_study""")
    con.sql("""create temp table r3 as
    with g as (
      select r.repository, r.accession, r.accession_type, unnest(regexp_extract_all(r.txt, '[A-Z][0-9]{2}[A-Z]{2}[0-9]{6}')) gn
      from repotext r where regexp_matches(r.txt, '[A-Z][0-9]{2}[A-Z]{2}[0-9]{6}'))
    select distinct pg.program, g.repository, g.accession, g.accession_type, 'r3_grant' route, 'grant ' || g.gn || ' in record text' evidence
    from g join program_grants pg on pg.core_project_num = g.gn
    union all
    select n.program, r.repository, r.accession, r.accession_type, 'r3_name', 'program name in record text'
    from repotext r join namere n on regexp_matches(r.txt, n.re)""")
    # r4: dbGaP studies named for the program (dbgap_flagship.tsv, E-utilities study names).
    tsv = Path(__file__).with_name("dbgap_flagship.tsv")
    con.sql(f"""create temp table r4 as select program, 'dbGaP' repository, phs accession, 'dbgap_study' accession_type,
      'r4_dbgap_name' route, 'dbGaP study name: ' || study_name evidence
      from read_csv('{tsv}', delim='\t', header=true)""")
    con.sql(
        "create temp table excl as select * from "
        + values(sorted(EXCLUDE_SEEDS), "program, accession")
    )
    con.sql("""create temp table seed as
      select s.*, case when route in ('r2_epmc', 'r3_name') then 2 else 1 end tier,
             s.program like 'GEO-DCC%' or e.accession is not null excluded
      from (select * from r1 union all select * from r2_link union all select * from r2_epmc
            union all select * from r3 union all select * from r4) s
      left join excl e on e.program = s.program and e.accession = s.accession""")


def build_graph_inputs(con) -> None:
    """Temp tables datasets, part_of, links, papers for the repository-accession graph kinds."""
    con.sql(f"""create temp table seed_repo as
      select distinct accession, accession_type from seed
      where tier = 1 and not excluded and accession_type in {REPO_TYPES}""")
    # One hop of part_of: GSE -> its BioProjects and SuperSeries, SRA study -> its BioProject.
    con.sql("""create temp table part_of as
      select distinct * from (
        select g.accession child, unnest(g.bioprojects) parent, 'geo_series->bioproject' relation,
               'omicidx.geo_series.bioprojects' AS source
        from lake.omicidx.geo_series g join seed_repo s using (accession)
        union all
        select g.accession, regexp_extract(r, 'GSE\\d+'), 'subseries->superseries', 'omicidx.geo_series.relation'
        from (select accession, unnest(relation) r from lake.omicidx.geo_series
              where accession in (select accession from seed_repo)) g
        where r like 'SubSeries of:%'
        union all
        select s.accession, s.bioproject, 'sra_study->bioproject', 'omicidx.sra_study.bioproject'
        from lake.omicidx.sra_study s join seed_repo using (accession)
        where s.bioproject like 'PRJ%')
      where parent is not null and parent <> '' and parent <> child""")
    con.sql("""create temp table datasets as
      with a as (
        select accession, accession_type, true in_seed from seed_repo
        union all select parent, case when parent like 'GSE%' then 'geo_series' else 'bioproject' end, false
        from part_of),
      t as (select accession, title from lake.omicidx.geo_series where accession in (select accession from a)
            union all select accession, title from lake.omicidx.bioproject where accession in (select accession from a)
            union all select accession, title from lake.omicidx.sra_study where accession in (select accession from a)
            union all select phs, study_name from r4_names)
      select a.accession, a.accession_type,
             case a.accession_type when 'geo_series' then 'GEO' when 'bioproject' then 'BioProject'
                  when 'sra_study' then 'SRA' else 'dbGaP' end repository,
             (select any_value(title) from t where t.accession = a.accession) title,
             bool_or(in_seed) in_seed
      from a group by a.accession, a.accession_type""")
    # Europe PMC annotations, normalized to the seed's accession form.
    con.sql("""create temp table ann as
      select pmid, pmcid, database,
        case when database = 'dbgap' then lower(regexp_extract(accession, '(?i)phs\\d{6}'))
             else upper(accession) end acc
      from lake.europepmc.annotations
      where database in ('geo','bioproject','dbgap','gen','metagenomics')""")
    # MDC corpus: dbGaP phs without version, everything else upper case; publication DOI -> PMID (iCite).
    con.sql(f"""create temp table mdc as
      select distinct d.acc, lower(regexp_replace(trim(publication), '(?i)^https?://(dx\\.)?doi\\.org/', '')) pub_doi,
             source AS mdc_source
      from (select case when regexp_matches(x, '(?i)^phs\\d{{6}}') then lower(regexp_extract(x, '(?i)phs\\d{{6}}'))
                        else upper(x) end acc, publication, source
            from (select regexp_replace(trim(dataset), '(?i)^(https?://(dx\\.)?doi\\.org/|doi:)', '') x, publication, source
                  from '{MDC}')) d
      join datasets s on s.accession = d.acc""")
    con.sql("""create temp table doi2pmid as
      select lower(i.doi) pub_doi, min(i.pmid) pmid from lake.icite.metadata i
      where lower(i.doi) in (select pub_doi from mdc) group by 1""")
    con.sql("""create temp table links as
      select distinct * from (
        select a.pmid, a.pmcid, d.accession, 'epmc' route, a.database detail
        from ann a join datasets d on d.accession = a.acc
         and a.database = case d.accession_type when 'geo_series' then 'geo' when 'bioproject' then 'bioproject'
                                                when 'dbgap_study' then 'dbgap' else a.database end
         and (d.accession_type <> 'sra_study' or a.database in ('gen', 'metagenomics'))
        union all
        select l.pmid, null, l.accession, 'repo_link', l.source
        from lake.omicidx.publication_accession_linkage l join datasets d using (accession)
        union all
        select p.pmid, null, m.acc, 'mdc', m.mdc_source from mdc m join doi2pmid p using (pub_doi))
      where pmid is not null""")
    con.sql("""create temp table papers as
      select pmid, any_value(doi) doi, any_value(title) title, any_value(year) AS year
      from lake.icite.metadata where pmid in (select pmid from links) group by pmid""")


def snapshot_meta(con) -> dict:
    sid, stime = con.sql(
        "select snapshot_id, snapshot_time from lake.snapshots() order by snapshot_id desc limit 1"
    ).fetchone()
    versions = {
        t: [r[0] for r in con.sql(f"select distinct snapshot_version from lake.{t}").fetchall()]
        for t in ("europepmc.annotations", "icite.metadata")
    }
    return {
        "lake_snapshot_id": sid,
        "lake_snapshot_time": str(stime),
        "snapshot_versions": versions,
    }


def main() -> None:
    con = lake_connect(read_only=True)
    con.sql(f"SET temp_directory = '{os.environ.get('TMPDIR', '/data/davsean/tmp')}'")
    con.sql(f"ATTACH '{os.environ['DATABASE_URL']}' AS atlas (TYPE postgres, READ_ONLY)")
    con.sql(
        "create temp table r4_names as select phs, study_name from read_csv("
        f"'{Path(__file__).with_name('dbgap_flagship.tsv')}', delim='\t', header=true)"
    )
    con.sql(
        "create temp table programs as select * from "
        + values([(p, d or p.lower()) for p, (d, _) in PROGRAMS.items()], "program, slug")
    )
    build_seed(con)
    build_graph_inputs(con)
    meta = {
        **snapshot_meta(con),
        "mdc_corpus": MDC,
        "atlas_tables": ["c2m2.*", "analytics.core_projects"],
        "script": "scripts/stage_repo_datasets.py",
    }
    with stage("repo_datasets", meta=meta) as run:
        for t in (
            "programs",
            "program_grants",
            "program_pmids",
            "seed",
            "datasets",
            "part_of",
            "links",
            "papers",
        ):
            run.write_parquet(t, con, f"select * from {t}")
            print(t, run.files[f"{t}.parquet"], flush=True)
    print(run.path)


if __name__ == "__main__":
    main()
