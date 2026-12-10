"""Download dbGaP 'approved requesters' lists for every CFDE program dbGaP study in the seed.
Output: dl/dar_<phs>.tsv per study, and dar_summary.tsv (program, phs, version, requesters, approved, closed, ...)."""
import csv, io, sys, time, urllib.request
import duckdb

UA = {"User-Agent": "cfde-atlas-etl research probe"}
G = "https://www.ncbi.nlm.nih.gov/projects/gap/cgi-bin/"
seed = "/data/davsean/tmp/reuse/cfde_dataset_seed.parquet"
rows = duckdb.sql(f"""select distinct program, regexp_extract(accession, 'phs\\d{{6}}') phs from '{seed}'
                      where accession_type='dbgap_study' and tier=1 and not coalesce(excluded,false) order by 1,2""").fetchall()


def get(url):
    for _ in range(3):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300)
            time.sleep(0.5)
            return r
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(5)
    raise err


out = csv.writer(open("dar_summary.tsv", "w"), delimiter="\t")
out.writerow(["program", "phs", "version", "requesters", "approved", "closed", "other", "first_year", "last_year", "orgs"])
for prog, phs in rows:
    ver = get(G + "study.cgi?study_id=" + phs).geturl().split("study_id=")[-1]
    txt = get(G + "GetAuthorizedRequestDownload.cgi?study_id=" + ver).read().decode("utf-8", "replace").replace("Cloud Service AdministratorData steward", "", 1)
    open(f"dl/dar_{phs}.tsv", "w").write(txt)
    recs = list(csv.DictReader(io.StringIO(txt), delimiter="\t")) if txt.startswith("Requestor") or "Requestor\t" in txt.split("\n",1)[0] else []
    st = [r.get("Request status", "") for r in recs]
    yrs = sorted(r["Date of approval"][-4:] for r in recs if r.get("Date of approval"))
    out.writerow([prog, phs, ver, len(recs), st.count("approved"), st.count("closed"), len(st) - st.count("approved") - st.count("closed"),
                  yrs[0] if yrs else "", yrs[-1] if yrs else "", len({r["Affiliation"] for r in recs})])
    print(prog, ver, len(recs), file=sys.stderr, flush=True)
