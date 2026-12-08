"""Build the CFDE dataset seed table (Worker B, Q1).

Run from ~/Documents/git/cdsci-lake (needs cdsci.lake) with:
  ATLAS_URL=<cfde_atlas_dev DATABASE_URL> CU_OPENALEX_LAKE_BACKEND=postgres \
    uv run --with pyyaml python <worktree>/experiments/reuse/build_seed.py <outdir>

Writes to <outdir> (default /data/davsean/tmp/reuse):
  program_grants.parquet   program, core_project_num, how
  program_pmids.parquet    program, pmid  (RePORTER publink of program grants)
  cfde_pmids.parquet       pmid, core_project_number (analytics.publications)
  cfde_dataset_seed.parquet program, repository, accession, accession_type, route, evidence

Read-only against the lake and Postgres.
"""

import os
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from programs import EXCLUDE_GRANTS, EXCLUDE_SEEDS, PROGRAMS  # noqa: E402

from cdsci.lake import lake_connect  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else "/data/davsean/tmp/reuse"
HERE = os.path.dirname(os.path.abspath(__file__))
con = lake_connect(read_only=True)
con.sql(f"ATTACH '{os.environ['ATLAS_URL']}' AS atlas (TYPE postgres, READ_ONLY)")


def pg(sql: str) -> str:
    """Wrap SQL to run inside Postgres (regex filters don't push down)."""
    return "postgres_query('atlas', $q$" + sql + "$q$)"


def save(name: str) -> None:
    con.sql(f"COPY {name} TO '{OUT}/{name}.parquet' (FORMAT parquet)")
    print(name, con.sql(f"select count(*) from {name}").fetchone()[0], flush=True)


con.sql("create temp table prog as select * from (values " + ",".join(
    f"('{p}', '{d or ''}', '{rx}')" for p, (d, rx) in PROGRAMS.items()) + ") t(program, dcc, title_re)")

# ---------------------------------------------------------------- grants
# Program grant set = Common Fund (OD-funded) RePORTER projects whose title
# matches the program regex, expanded to every OD-funded project under the
# same program-specific FOAs (RFA-*/OTA-*, excluding the CFDE ecosystem FOAs in
# config.yaml so the R03 reuse awards don't leak into a program).
cfg = yaml.safe_load(open(os.path.join(HERE, "../../config.yaml")))
cfde_foas = [o["id"] for o in cfg["opportunities"]]
con.sql("""create temp table rp as
  select core_project_num, string_agg(distinct project_title, ' | ') title, list(distinct foa_number) foas,
         bool_or(funding_ics like '%OD:%') od
  from lake.reporter.projects group by 1""")
con.execute("""create temp table program_grants as
with t as (select program, core_project_num from prog join rp on regexp_matches(rp.title, prog.title_re) where od),
f as (select distinct t.program, foa from t join (select core_project_num, unnest(foas) foa from rp) u using (core_project_num)
      where regexp_matches(foa, '^(RFA|OTA)-') and foa not in (select unnest(?::varchar[]))),
-- DP1/DP2/DP5 (Common Fund High-Risk High-Reward) share RFA-RM FOAs with exRNA etc.
e as (select distinct f.program, u.core_project_num from f join (select core_project_num, unnest(foas) foa, od from rp) u using (foa)
      where od and not regexp_matches(u.core_project_num, '^DP[125]')),
c as (select prog.program, c.core_project_number core_project_num from atlas.analytics.core_projects c
      join prog on regexp_matches(c.core_project_title, prog.title_re))
select program, core_project_num, string_agg(distinct how, '+' order by how) how from (
  select *, 'title' how from t union all select *, 'foa' from e union all select *, 'cfde_core' from c)
-- CFDE R03/R25 awards fund *reuse* of program data; their papers are classed
-- separately (cfde_funded), never as the program's own.
where core_project_num not in (select core_project_number from atlas.analytics.core_projects where activity_code in ('R03', 'R25'))
  and core_project_num not in (select unnest(?::varchar[]))
group by all""", [cfde_foas, sorted(EXCLUDE_GRANTS)])
save("program_grants")

con.sql("""create temp table program_pmids as
  select distinct g.program, l.pmid from program_grants g join lake.reporter.publink l on l.project_number = g.core_project_num""")
save("program_pmids")
con.sql("create temp table cfde_pmids as select distinct pmid::bigint pmid, core_project_number from atlas.analytics.publications")
save("cfde_pmids")

# ---------------------------------------------------------------- r1 C2M2
seed_parts = []
con.sql("create temp table r1 as select * from " + pg(r"""
select p.program, p.repository, p.accession, p.accession_type, 'r1_c2m2' route, p.evidence from (
  -- A: dataset DOIs
  select case when dcc_id like '%hubmap' then 'HuBMAP' when dcc_id like '%sennet' then 'SenNet'
              when dcc_id like '%sparc' then 'SPARC' else 'Bridge2AI-CM4AI' end program,
         'DataCite' repository, lower(substring(persistent_id from '10\.\d{4,}/\S+')) accession, 'doi' accession_type,
         'c2m2.collection.persistent_id' evidence
  from c2m2.collection where persistent_id ~* '10\.\d{4,}/' and dcc_id ~ '(hubmap|sennet|sparc|cm4ai)'
  union select 'Bridge2AI-CM4AI', 'DataCite', lower(substring(persistent_id from '10\.\d{4,}/\S+')), 'doi', 'c2m2.file.persistent_id'
  from c2m2.file where dcc_id like '%cm4ai' and persistent_id ~* '10\.\d{4,}/'
  -- B: dbGaP study ids on files (Kids First, HuBMAP, HMP)
  union select case when dcc_id like '%kidsfirst' then 'Kids First' when dcc_id like '%hubmap' then 'HuBMAP' else 'HMP' end,
         'dbGaP', substring(dbgap_study_id from 'phs\d{6}'), 'dbgap_study', 'c2m2.file.dbgap_study_id'
  from (select distinct dcc_id, dbgap_study_id from c2m2.file where dbgap_study_id ~ 'phs\d{6}') f
  -- B: exRNA collection xrefs geo:GSE / dbgap:phs
  union select 'exRNA', case when x like 'geo:%' then 'GEO' else 'dbGaP' end,
         substring(x from '(GSE\d+|phs\d{6})'), case when x like 'geo:%' then 'geo_series' else 'dbgap_study' end,
         'c2m2.collection.persistent_id xref'
  from (select unnest(string_to_array(persistent_id, ',')) x from c2m2.collection where dcc_id like '%exrna') e
  where x ~ '(GSE\d+|phs\d{6})'
  -- B: HMP SRA samples (collections) and runs (file names)
  union select 'HMP', 'SRA', substring(local_id from 'SRS\d+'), 'sra_sample', 'c2m2.collection.local_id'
  from c2m2.collection where dcc_id like '%hmp' and local_id ~ 'SRS\d+'
  union select 'HMP', 'SRA', substring(local_id from 'SRR\d+'), 'sra_run', 'c2m2.file.local_id'
  from c2m2.file where dcc_id like '%hmp' and local_id ~ 'SRR\d+'
  -- GEO DCC: a GEO slice submitted as its own DCC, not Common Fund program data (kept for transparency)
  union select 'GEO-DCC (not a program)', 'GEO', substring(project_local_id from 'GSE\d+'), 'geo_series', 'c2m2.biosample.project_local_id'
  from c2m2.biosample where dcc_id like '%ncbigeo' and project_local_id ~ 'GSE\d+'
  union select 'GEO-DCC (not a program)', 'GEO', substring(local_id||' '||coalesce(filename,'') from 'GSE\d+'), 'geo_series', 'c2m2.file.local_id'
  from c2m2.file where dcc_id like '%ncbigeo' and local_id||' '||coalesce(filename,'') ~ 'GSE\d+'
  -- C: resource-specific ids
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
"""))

# ---------------------------------------------------------------- r2 deposit
# r2_link: repository-side paper<->deposit links for program-funded papers.
con.sql("""create temp table r2_link as
select pp.program, case l.accession_type when 'geo_series' then 'GEO' when 'sra_study' then 'SRA' else 'BioProject' end repository,
       l.accession, l.accession_type, 'r2_link' route, 'omicidx.publication_accession_linkage pmid ' || min(l.pmid) evidence
from lake.omicidx.publication_accession_linkage l join program_pmids pp using (pmid)
-- accessions linked to >10 papers are umbrella/RefSeq projects (e.g. PRJNA33175
-- 16S RefSeq, 13k papers), not deposits; 2,203 of 613k linked accessions
where l.accession not in (select accession from lake.omicidx.publication_accession_linkage group by 1 having count(distinct pmid) > 10)
group by all""")
# r2_epmc: accessions Europe PMC text-mined from the program-funded papers themselves
# (includes data the paper reused, so lower precision; see doc).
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

# ---------------------------------------------------------------- r3 repository text
# omicidx has no structured grant field (BioProject <Grant> is not loaded), so
# r3 = program grant numbers or strict program names in repository free text.
NAME_RE = {
    "4DN": r"4D Nucleome|\b4DN\b", "HuBMAP": r"HuBMAP|Human BioMolecular Atlas",
    "SenNet": r"SenNet|Cellular Senescence Network", "GTEx": r"\bGTEx\b|Genotype-Tissue Expression",
    "HMP": r"Human Microbiome Project|\biHMP\b", "Kids First": r"Kids First|Gabriella Miller",
    "LINCS": r"\bLINCS\b", "MoTrPAC": r"MoTrPAC|Molecular Transducers of Physical Activity",
    "exRNA": r"Extracellular RNA Communication|\bERCC2?\b Consortium|exRNA Atlas",
    "SCGE": r"Somatic Cell Genome Editing", "KOMP2": r"\bKOMP2?\b|Knockout Mouse Phenotyping",
    "Bridge2AI-CM4AI": r"CM4AI|Bridge2AI", "SPARC": r"\bSPARC (program|consortium|portal)|Stimulating Peripheral Activity",
    "IDG": r"Illuminating the Druggable Genome", "Metabolomics": r"Metabolomics Workbench",
}
con.sql("create temp table namere as select * from (values " + ",".join(
    f"('{p}', '{rx}')" for p, rx in NAME_RE.items()) + ") t(program, re)")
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

# ---------------------------------------------------------------- r4 flagship dbGaP
# dbgap_flagship.tsv comes from dbgap_flagship.py (dbGaP study-name search).
con.sql(f"""create temp table r4 as select program, 'dbGaP' repository, phs accession, 'dbgap_study' accession_type,
  'r4_dbgap_name' route, 'dbGaP study name: ' || study_name evidence
  from read_csv('{OUT}/dbgap_flagship.tsv', delim='\t', header=true, comment='#')""")

# tier1 = deposit-grade routes used for the reuse analysis; tier2 = candidates.
con.sql("create temp table excl as select * from (values " + ",".join(
    f"('{p}', '{a}')" for p, a in EXCLUDE_SEEDS) + ") t(program, accession)")
con.sql("""create temp table cfde_dataset_seed as
  select s.*, case when route in ('r2_epmc', 'r3_name') then 2 else 1 end tier,
         s.program like 'GEO-DCC%' or e.accession is not null excluded
  from (select * from r1 union all select * from r2_link union all select * from r2_epmc
        union all select * from r3 union all select * from r4) s
  left join excl e on e.program = s.program and e.accession = s.accession""")
save("cfde_dataset_seed")

