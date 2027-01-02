"""The cdsci-lake stage (#106 lake boundary): read the lake, write the CFDE slice as staged files.

Two staged sources, run in this order (the second reads the first's datasets):

  repo_datasets          repository datasets (dbGaP, GEO, BioProject, SRA) of CFDE programs (#114)
  pmc_fulltext_mentions  PMC open-access full-text mentions of those datasets, of DCC portal ids
                         and of program names (#135), from lake.pmc.accession_mention and
                         lake.pmc.name_mention (cdsci-lake transform/models/pmc/)

The graph build reads only the files (sql/graph_build, `{{staged:<source>}}`). Runs weekly
before load_all (systemd/cfde-atlas-etl-lake.{service,timer}), in the cdsci-lake environment
(DuckDB >= 1.5 with ducklake, lake credentials from Secret Manager), not this package's:

    cd ~/Documents/git/cdsci-lake
    set -a; . ~/Documents/git/cfde-atlas-etl/.env; set +a      # DATABASE_URL (atlas, read-only)
    CU_OPENALEX_LAKE_BACKEND=postgres uv run python \\
        <cfde-atlas-etl>/scripts/stage_lake.py [repo_datasets] [pmc_fulltext_mentions]

PMC_MENTIONS_DB=<file.duckdb> reads the two mention tables from main.accession_mention /
main.name_mention of a local DuckDB file instead of the lake (development: the models run
against a local copy of lake.pmc.passages).

## repo_datasets

Ported from experiments/reuse (build_seed.py, mdc_route.py, mentions.py;
docs/reuse/cfde-dataset-inventory.md).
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

## pmc_fulltext_mentions

Writes <DATA_DIR>/raw/pmc_fulltext_mentions/<date>/ (one row per occurrence, with the W3C
anchors and text of the lake models; the text is internal, the graph build gates it by license):

  dataset_mentions  accession mentions whose identifier is a repo_datasets dataset, or a DCC
                    portal id / DOI (MW ST/PR, 4DN, LINCS LDG, exRNA EXR, HuBMAP HBM, SenNet SNT,
                    10.35079 / 10.60586 / 10.26275 / 10.21228); `identifier` in dataset node form
                    (`alt_identifier`: HuBMAP / SenNet portal-id form)
  program_mentions  names of CFDE programs (PMC_PROGRAMS) and DCC portal ids
                    (ACCESSION_PROGRAMS) with `judgment`: unambiguous | context |
                    full_name_in_paper (kept) or other_meaning | no_context (rejected, kept on file),
                    and `kind`: name | url | umbrella_alias | accession (#152)
  papers            pmcid, pmid, doi, title, year, license of every paper with a row above

The manifest records the lake snapshot, the pmc release and the mention tables' last builds.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
from cfde_atlas_etl.cfde_programs import load_registry  # noqa: E402
from cfde_atlas_etl.staging import latest, stage  # noqa: E402

MDC = os.environ.get(
    "MDC_CORPUS",
    "/data/davsean/data/data-citation-corpus/v4.1/data_citation_corpus_v4.1.parquet",
)
REPO_TYPES = ("geo_series", "bioproject", "sra_study", "dbgap_study")

# program: (C2M2 dcc_id suffix or None, RePORTER title regex), from the registry (#130)
PROGRAMS = load_registry().reuse_programs()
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


# --- pmc_fulltext_mentions (#135) ------------------------------------------------------------

# Accession families of lake.pmc.accession_mention -> dataset node identifier (sql/graph_build
# nodes/dataset.sql forms). Repository families are kept only for repo_datasets datasets; DCC
# portal families are kept whole (the build keeps the ones that are dataset nodes).
REPO_FAMILIES = {
    "geo_series": "geo",
    "dbgap_study": "dbgap",
    "bioproject": "bioproject",
    "sra_study": "sra",
}
PORTAL_IDENTIFIER = """case accession_type
    when 'mw_study' then 'mw:' || accession when 'mw_project' then 'mw:' || accession
    when '4dn_accession' then '4dn:' || accession when 'lincs_dataset' then 'lincs:' || accession
    when 'exrna_accession' then 'exrna:' || accession
    when 'hubmap_dataset' then 'doi:10.35079/' || lower(accession)
    when 'sennet_dataset' then 'doi:10.60586/' || lower(accession)
    when 'doi_prefix_hubmap' then 'doi:' || lower(accession)
    when 'doi_prefix_sennet' then 'doi:' || lower(accession)
    when 'doi_prefix_pennsieve' then 'doi:' || lower(accession)
    when 'doi_prefix_mw' then 'doi:' || lower(accession) end"""

# CFDE program names in lake.pmc.name_mention -> resource:<id> of the program registry (#130,
# src/cfde_atlas_etl/cfde_programs.yaml). Per program: names that identify it; the subset
# that is ambiguous (another meaning is common); a context regex that, in the sentence, makes an
# ambiguous name the program (the name itself excluded); and a regex for the other meaning
# (program_users/programs.yaml text_not where it has one). An ambiguous mention is kept when its sentence has context or the
# paper also has one of the program's unambiguous names, and never when the sentence has the
# other meaning. Patterns are RE2, case-insensitive unless they start with (?-i).
# `umbrella`: names of a broader resource the program is part of (IMPC for KOMP2, the Connectivity
# Map for LINCS); kind umbrella_alias, never a "full name" for full_name_in_paper, and with
# `umbrella_context` they are judged like ambiguous names against that pattern (#152).
PMC_PROGRAMS: dict[str, dict] = {
    "gtex": {
        "names": [
            "GTEx",
            "GTEx Portal",
            "Genotype-Tissue Expression",
            "Genotype Tissue Expression",
            "gtexportal.org",
        ]
    },
    "hubmap": {
        "names": [
            "HuBMAP",
            "Human BioMolecular Atlas Program",
            "Human BioMolecular Atlas",
            "HuBMAP Data Portal",
            "HuBMAP ASCT+B",
            "hubmapconsortium.org",
        ]
    },
    "kidsfirst": {
        "names": [
            "Kids First",
            "Gabriella Miller Kids First",
            "Kids First Data Resource Center",
            "KidsFirst",
            "kidsfirstdrc.org",
            "Gabriella Miller",
        ],
        "ambiguous": ["Kids First"],
        "context": r"Gabriella|Data Resource|\bDRC\b|pediatric|paediatric|childhood|birth defect"
        r"|cancer|tumou?r|cohort|dbGaP|portal|Common Fund|X01|whole[- ]genome",
        "not": r"Putting \w+ Kids First",
    },
    "lincs": {
        "names": [
            "LINCS",
            "Library of Integrated Network-Based Cellular Signatures",
            "LINCS L1000",
            "L1000",
            "iLINCS",
            "SigCom LINCS",
            "LINCS Data Portal",
            "lincsproject.org",
            "Connectivity Map",
            "CMap",
            "CLUE",
        ],
        "ambiguous": ["LINCS"],
        # The 2006 Connectivity Map (Affymetrix) predates LINCS; only the L1000 / clue.io era is.
        "umbrella": ["Connectivity Map", "CMap", "CLUE"],
        "umbrella_context": r"L1000|clue\.io|LINCS|Library of Integrated|iLINCS|SigCom|Touchstone",
        "context": r"L1000|Library of Integrated|iLINCS|SigCom|clue\.io|connectivity map|CMap"
        r"|perturb|signature|knockdown|compound|drug|transcriptom|gene expression"
        r"|cell line|Common Fund|consortium|program|database|portal|dataset",
        "not": r"constrain|GROMACS|bond length|molecular dynamics|LINear Constraint|peer"
        r"|recovery coach|microsimulation|SHAKE|time ?step|thermostat|barostat",
    },
    "metabolomics": {
        "names": [
            "Metabolomics Workbench",
            "National Metabolomics Data Repository",
            "NMDR",
            "Common Fund Metabolomics",
            "Metabolomics Data Repository",
            "metabolomicsworkbench.org",
        ],
        "ambiguous": ["NMDR"],
        "context": r"metabolom",
    },
    "4dn": {"names": ["4D Nucleome", "4D-Nucleome", "4DN", "4DN Data Portal", "4dnucleome.org"]},
    "sparc": {
        "names": [
            "SPARC",
            "Stimulating Peripheral Activity to Relieve Conditions",
            "SPARC Portal",
            "o2S2PARC",
            "oSPARC",
            "sparc.science",
        ],
        "ambiguous": ["SPARC"],
        "context": r"Common Fund|Pennsieve|o2S2PARC|oSPARC|sparc\.science|Stimulating Peripheral"
        r"|SPARC (?:program|portal|consortium|initiative|project|data|dataset|award)"
        r"|NIH SPARC|peripheral nerv|vagus|vagal|neuromodulat|autonomic|neural control"
        r"|OT2OD|OT3OD|U18EB",
        "not": r"osteonectin|secreted protein acidic|SPARC[ -](?:gene|protein|expression|knock"
        r"|null|mRNA|level|antibod|promoter|deficien|silenc|overexpress|-?/-)|SPARCL"
        r"|matricellular|collagen|BM-40|extracellular matrix|ON/SPARC|osteogen|chondro|integrin"
        r"|\bECM\b|RUNX|SPP1|BGLAP|COL[0-9]+A[0-9]|\bfold\b|marker|PCR|binds",
    },
    "sennet": {"names": ["SenNet", "Cellular Senescence Network", "sennetconsortium.org"]},
    "motrpac": {
        "names": [
            "MoTrPAC",
            "Molecular Transducers of Physical Activity",
            "Molecular Transducers of Physical Activity Consortium",
        ]
    },
    "exrna": {
        "names": [
            "Extracellular RNA Communication Consortium",
            "Extracellular RNA Communication",
            "exRNA Atlas",
            "exRNA portal",
            "exrna-atlas.org",
            "ERCC",
        ],
        "ambiguous": ["ERCC"],
        "context": r"exRNA|extracellular RNA|Communication Consortium|extracellular vesicle",
        # ERCC is also the External RNA Controls Consortium spike-ins and the ERCC repair genes
        "not": r"spike|External RNA Control|ERCC ?(?:mix|RNA|control|standard|[0-9])|normali[sz]",
    },
    "idg": {
        "names": [
            "Illuminating the Druggable Genome",
            "IDG",
            "Pharos",
            "TCRD",
            "Target Central Resource Database",
            "pharos.nih.gov",
        ],
        "ambiguous": ["IDG", "Pharos", "TCRD"],
        "context": r"druggable|Pharos|TCRD|Tdark|Tbio|Tchem|Tclin|target development level"
        r"|understudied|dark (?:kinase|gene|protein|target|GPCR|ion channel)"
        r"|Common Fund",
        "not": r"T[- ]cell receptor|island|Greek|lighthouse|TCRD ?[\x{2212}-]/[\x{2212}-]|\x{03B3}\x{03B4}",
    },
    "glygen": {
        "names": ["GlyGen"],
        "ambiguous": ["GlyGen"],
        "context": r"glycan|glyco|GlyTouCan|GlyCosmos|glygen\.org|portal|database|knowledgebase",
        "not": r"Glygen Corp|Top.?Tip|cartridge|catalog no|Columbia, M(?:D|aryland)|\bC18\b|\btips?\b|desalt",
    },
    "hmp": {
        "names": [
            "Human Microbiome Project",
            "iHMP",
            "Integrative Human Microbiome Project",
            "HMP2",
            "HMP DACC",
            "HMP",
        ],
        "ambiguous": ["HMP"],
        "context": r"microbio|metagenom|16S|DACC|stool|gut|faecal|fecal|body site|vaginal|oral"
        r"|skin|IBDMDB|iHMP|HMP[12]|Common Fund|healthy (?:human|subject|adult)",
        "not": r"hexose monophosphate|hydroxymethyl|heat[- ]moist|HMP[- ]?(?:pathway|shunt)",
    },
    "scge": {
        "names": ["Somatic Cell Genome Editing", "SCGE Toolkit", "SCGE"],
        "ambiguous": ["SCGE"],
        "context": r"genome edit|gene edit|CRISPR|base edit|prime edit|Common Fund|toolkit"
        r"|delivery|consortium",
        "not": r"comet|electrophoresis|single[- ]cell gel",
    },
    "komp2": {
        "names": [
            "KOMP",
            "KOMP2",
            "Knockout Mouse Project",
            "Knockout Mouse Phenotyping",
            "KOMP Repository",
            "IMPC",
            "International Mouse Phenotyping Consortium",
            "mousephenotype.org",
        ],
        # Bare IMPC is also invasive micropapillary carcinoma and assorted variables (6 of 20
        # sampled umbrella hits, #152); the full name and mousephenotype.org are not.
        "ambiguous": ["KOMP", "IMPC"],
        "not": r"micropapillary|carcinoma|invasive|qubit|quantum",
        # KOMP2 is the Common Fund's part of the IMPC; the classifier's attribution question and
        # kind = umbrella_alias let figures be reported with and without it.
        "umbrella": ["IMPC", "International Mouse Phenotyping Consortium", "mousephenotype.org"],
        "context": r"knock-?out|mouse|mice|murine|allele|phenotyp|IMPC|JAX|Jackson|MMRRC"
        r"|\btm1|embryonic stem|ES cell|repository|UC Davis",
    },
    "bridge2ai": {
        "names": ["Bridge2AI", "Bridge to Artificial Intelligence", "AI-READI", "CHoRUS"],
        "ambiguous": ["CHoRUS"],
        "context": r"Bridge2AI|critical care|intensive care|\bICU\b|AI-ready|Common Fund",
    },
    "cm4ai": {"names": ["CM4AI"]},
    "b2ai_voice": {"names": ["Bridge2AI-Voice"]},
    "smaht": {"names": ["SMaHT", "Somatic Mosaicism across Human Tissues"]},
    "a2cps": {"names": ["A2CPS", "Acute to Chronic Pain Signatures"]},
}
# CFDE tools (#153): dictionary name -> regex for its other meaning in the sentence, if any. Left out:
# Reveal and CFDE Cloud Workspace (ordinary words), and CFDE Knowledge Center, PerturbSeqr and
# bio.autorxiv (at most one paper in a full-text scan, 2027-01-01).
CFDE_TOOLS: dict[str, str] = {
    "Enrichr": r"normR",  # the peak caller's enrichR() function
    "Harmonizome": "",
    "SigCom LINCS": "",
    "DrugCentral": "",
    "GlyGen": PMC_PROGRAMS["glygen"]["not"],
    "Playbook Workflow Builder": "",
    "CFDE Workbench": "",
    "Data Distillery": "",
}
# ponytail: NPH (#130) has no entry: "NPH" is mostly normal pressure hydrocephalus / NPH insulin and
# "Nutrition for Precision Health" isn't in the lake dictionary yet. UDN is not a CFDE partner.
assert set(PMC_PROGRAMS) <= load_registry().resource_ids(), "PMC_PROGRAMS ids must be registry ids"
# DCC portal id families of lake.pmc.accession_mention that identify exactly one program: each
# occurrence is also a program anchor (kind accession, judgment unambiguous), so a paper that
# cites a portal id without naming the program still reaches program-level use (#152).
# Pennsieve DOIs (10.26275) are left out: Pennsieve hosts more than SPARC. Metabolomics Workbench
# ST/PR ids also match DoD grant numbers, catalog numbers and sequence types (14 of 20 sampled
# accession anchors, #152), so they count only when the id is a real MW study or project
# (the metabolomics_workbench staged record); the other families' patterns are distinctive.
ACCESSION_PROGRAMS = {
    "mw_study": "metabolomics",
    "mw_project": "metabolomics",
    "doi_prefix_mw": "metabolomics",
    "4dn_accession": "4dn",
    "lincs_dataset": "lincs",
    "exrna_accession": "exrna",
    "hubmap_dataset": "hubmap",
    "doi_prefix_hubmap": "hubmap",
    "sennet_dataset": "sennet",
    "doi_prefix_sennet": "sennet",
}
assert set(ACCESSION_PROGRAMS.values()) <= set(PMC_PROGRAMS)
# A dictionary name that is a web address (kind url, not name).
URL_RE = r"^[a-z0-9-]+(\.[a-z0-9-]+)+$"
DATASET_COLUMNS = """pmcid, passage_sha, passage_index, section_type, start_offset, end_offset,
    exact, prefix, suffix, sentence, quote_sha"""


def mention_tables(con) -> tuple[str, str, dict]:
    """The two mention tables (lake, or PMC_MENTIONS_DB for development) and their provenance."""
    local = os.environ.get("PMC_MENTIONS_DB")
    if local:
        con.sql(f"ATTACH '{local}' AS pmcdev (READ_ONLY)")
        return "pmcdev.main.accession_mention", "pmcdev.main.name_mention", {"mentions_db": local}
    from cdsci.lake import ops

    builds = {
        t: ops.last_run(con, t, status="success")
        for t in ("pmc.accession_mention", "pmc.name_mention")
    }
    return "lake.pmc.accession_mention", "lake.pmc.name_mention", {"mention_builds": builds}


def build_pmc_mentions(
    con, accession_table: str, name_table: str, repo_run: Path, mw_run: Path | None = None
) -> None:
    """Temp tables dataset_mentions, program_mentions, tool_mentions, papers (pmc_fulltext_mentions).

    `mw_run`: a metabolomics_workbench staging run; without it, MW ST/PR ids give no program
    anchor (they can't be told from look-alike ids)."""
    repo_case = " ".join(f"when '{t}' then '{ns}:' || accession" for t, ns in REPO_FAMILIES.items())
    con.sql(f"""create temp table dataset_mentions as
      with a as (
        select *, case when accession_type in {tuple(REPO_FAMILIES)} then case accession_type {repo_case} end
                       else {PORTAL_IDENTIFIER} end identifier
        from {accession_table})
      select a.accession_type, a.accession, a.identifier,
             case a.accession_type when 'hubmap_dataset' then 'hubmap:' || a.accession
                                   when 'sennet_dataset' then 'sennet:' || a.accession end alt_identifier,
             {DATASET_COLUMNS}
      from a
      where a.identifier is not null
        and (a.accession_type not in {tuple(REPO_FAMILIES)}
             or a.accession in (select accession from '{repo_run}/datasets.parquet'))""")
    rows = []
    for slug, p in PMC_PROGRAMS.items():
        for name in p["names"]:
            umbrella = name in p.get("umbrella", [])
            strict = umbrella and bool(p.get("umbrella_context"))
            rows.append(
                (
                    slug,
                    name,
                    str(name in p.get("ambiguous", []) or strict).lower(),
                    str(umbrella).lower(),
                    (p["umbrella_context"] if strict else p.get("context")) or "",
                    p.get("not") or "",
                )
            )
    con.sql(
        "create temp table pmc_names as select program, name, ambiguous::boolean ambiguous, "
        "umbrella::boolean umbrella, nullif(context, '') context, nullif(not_re, '') not_re, "
        f"case when umbrella::boolean then 'umbrella_alias' when regexp_matches(name, '{URL_RE}') "
        "then 'url' else 'name' end kind from "
        + values(rows, "program, name, ambiguous, umbrella, context, not_re")
    )
    acc_programs = values(list(ACCESSION_PROGRAMS.items()), "accession_type, program")
    mw_ids = (
        f"select study_id id from read_json('{mw_run}/studies.ndjson.gz') "
        f"union select project_id from read_json('{mw_run}/studies.ndjson.gz')"
        if mw_run
        else "select null::varchar id where false"
    )
    # Context and other-meaning patterns are per program: a handful of distinct regexes, so the
    # per-row compile of a column pattern is cheap here (a few thousand candidate rows).
    con.sql(f"""create temp table program_mentions as
      with m as (
        select n.program, n.ambiguous, n.umbrella, n.context, n.not_re, n.kind, m.name,
               {DATASET_COLUMNS}
        from {name_table} m join pmc_names n using (name)),
      full_name as (select distinct program, pmcid from m where not ambiguous and not umbrella)
      select program, name, ambiguous, kind,
             case when not ambiguous then 'unambiguous'
                  when not_re is not null and regexp_matches(sentence, '(?i)' || not_re) then 'other_meaning'
                  -- the name itself is not context (Pharos and TCRD are IDG context words)
                  when regexp_matches(replace(sentence, exact, ' '), '(?i)' || context)
                       then 'context'
                  when f.pmcid is not null then 'full_name_in_paper'
                  else 'no_context' end judgment,
             {DATASET_COLUMNS}
      from m left join full_name f using (program, pmcid)
      union all by name
      select p.program, a.accession AS name, false AS ambiguous, 'accession' AS kind,
             'unambiguous' AS judgment, {DATASET_COLUMNS}
      from {accession_table} a join (select * from {acc_programs}) p using (accession_type)
      where a.accession_type not in ('mw_study', 'mw_project')
         or a.accession in ({mw_ids})""")
    con.sql(f"""create temp table tool_mentions as
      select name AS tool, pmcid, bool_or(section_type = 'METHODS') AS in_methods,
             count(*) AS n_mentions
      from {name_table} join {values(list(CFDE_TOOLS.items()), "name, not_re")} using (name)
      where not_re = '' or not regexp_matches(sentence, '(?i)' || not_re)
      group by all""")
    con.sql("""create temp table papers as
      with p as (select distinct pmcid from dataset_mentions
                 union select distinct pmcid from program_mentions
                 union select pmcid from tool_mentions),
      d as (select pmcid, any_value(pmid) pmid, any_value(doi) doi, any_value(title) title,
                   any_value(license) license, any_value(snapshot_version) pmc_release
            from lake.pmc.documents where pmcid in (select pmcid from p) group by pmcid),
      -- PMC lacks the PMID of about a fifth of the papers; iCite has most of them by DOI (#162)
      by_doi as (select lower(doi) doi, any_value(pmid) pmid from lake.icite.metadata
                 where lower(doi) in (select lower(doi) from d where pmid is null)
                 group by 1 having count(distinct pmid) = 1),
      d2 as (select d.* replace (coalesce(d.pmid, b.pmid) as pmid)
             from d left join by_doi b on b.doi = lower(d.doi))
      select p.pmcid, d.pmid, d.doi, d.title, i.year, d.license, d.pmc_release
      from p left join d2 d using (pmcid)
      left join (select pmid, any_value(year) AS year from lake.icite.metadata
                 where pmid in (select pmid from d2) group by pmid) i using (pmid)""")


def stage_repo_datasets() -> Path:
    from cdsci.lake import lake_connect  # the cdsci-lake environment; tests import this file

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
        "script": "scripts/stage_lake.py",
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
    return run.path


def stage_pmc_mentions() -> Path:
    from cdsci.lake import lake_connect

    # with_ops: mention_tables reads the build ledger (ops.last_run); a read-only connection
    # attaches it only on request (cdsci-lake ADR-0006).
    con = lake_connect(read_only=True, with_ops=True)
    con.sql(f"SET temp_directory = '{os.environ.get('TMPDIR', '/data/davsean/tmp')}'")
    accession_table, name_table, provenance = mention_tables(con)
    repo_run = latest("repo_datasets")
    mw_run = latest("metabolomics_workbench")
    build_pmc_mentions(con, accession_table, name_table, repo_run, mw_run)
    meta = {
        **snapshot_meta(con),
        "pmc_release": [
            r[0]
            for r in con.sql("select distinct snapshot_version from lake.pmc.documents").fetchall()
        ],
        "tables": [accession_table, name_table, "lake.pmc.documents", "lake.icite.metadata"],
        **provenance,
        "repo_datasets_run": str(repo_run),
        "metabolomics_workbench_run": str(mw_run),
        "programs": PMC_PROGRAMS,
        "tools": CFDE_TOOLS,
        "script": "scripts/stage_lake.py",
    }
    with stage("pmc_fulltext_mentions", meta=meta) as run:
        for t in ("dataset_mentions", "program_mentions", "tool_mentions", "papers"):
            run.write_parquet(t, con, f"select * from {t}")
            print(t, run.files[f"{t}.parquet"], flush=True)
    print(run.path)
    return run.path


STAGES = {"repo_datasets": stage_repo_datasets, "pmc_fulltext_mentions": stage_pmc_mentions}


def main() -> None:
    for name in sys.argv[1:] or list(STAGES):
        if name not in STAGES:
            raise SystemExit(f"unknown stage {name!r}; known: {', '.join(STAGES)}")
        STAGES[name]()


if __name__ == "__main__":
    main()
