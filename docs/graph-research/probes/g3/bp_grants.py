"""Count BioProjects whose <Grant> matches a program's core project numbers (E-utilities GRNT field).
GRNT is tokenized as 'U54 DK107977' (activity code, space, IC+serial)."""
import json, re, sys, time, urllib.parse, urllib.request
import duckdb

E = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
rows = duckdb.sql("select program, core_project_num from '/data/davsean/tmp/reuse/program_grants.parquet'").fetchall()
progs = {}
for p, g in rows:
    m = re.fullmatch(r"([A-Z0-9]{3})([A-Z]{2}\d{6})", g)
    if m:
        progs.setdefault(p, []).append(f'"{m[1]} {m[2]}"[GRNT]')


def esearch(db, term, retmax=10000):
    data = urllib.parse.urlencode({"db": db, "term": term, "retmode": "json", "retmax": retmax}).encode()
    d = json.load(urllib.request.urlopen(E + "/esearch.fcgi", data))["esearchresult"]
    time.sleep(0.4)
    return int(d["count"]), d["idlist"]


out = {}
for p, terms in sorted(progs.items()):
    n, ids = esearch("bioproject", " OR ".join(terms))
    out[p] = ids
    print(p, len(terms), "grants ->", n, "bioprojects", file=sys.stderr)
json.dump(out, open("bp_grant_hits.json", "w"))
