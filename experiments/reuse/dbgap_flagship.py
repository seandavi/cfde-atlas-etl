"""Route r4: program dbGaP studies, found by dbGaP study *name* via NCBI E-utilities.

  python3 dbgap_flagship.py > dbgap_flagship.tsv

Searches db=gap for each program's name terms, keeps object_type=study whose
d_study_name matches the program regex, and prints program, phs, version, name.
Top-level studies only (sub-studies keep their own phs and are listed too).
"""

import json
import re
import sys
import time
import urllib.parse
import urllib.request

E = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
QUERIES = {
    # program: (esearch term, name regex)
    "GTEx": ('"Genotype-Tissue Expression" OR GTEx', r"GTEx|Genotype-Tissue Expression"),
    "HMP": ('"Human Microbiome Project" OR HMP OR iHMP', r"\bHMP\b|Human Microbiome Project|\biHMP\b|Integrative Human Microbiome"),
    "Kids First": ('"Kids First" OR GMKF', r"Kids First|GMKF"),
    "MoTrPAC": ('MoTrPAC OR "Molecular Transducers of Physical Activity"', r"MoTrPAC|Molecular Transducers"),
    "HuBMAP": ('HuBMAP OR "Human BioMolecular Atlas"', r"HuBMAP|BioMolecular Atlas"),
    "SenNet": ('SenNet OR "Cellular Senescence Network"', r"SenNet|Senescence Network"),
    "exRNA": ('"Extracellular RNA" OR exRNA OR ERCC', r"exRNA|Extracellular RNA|\bERCC\b"),
    "4DN": ('"4D Nucleome" OR 4DN', r"4D Nucleome|\b4DN\b"),
    "SCGE": ('"Somatic Cell Genome Editing"', r"Somatic Cell Genome Editing|SCGE"),
    "Bridge2AI": ('Bridge2AI', r"Bridge2AI"),
}


def get(path: str, **params) -> dict:
    url = E + path + "?" + urllib.parse.urlencode({**params, "retmode": "json"})
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)


print("program\tphs\tversion\tstudy_name")
for prog, (term, rx) in QUERIES.items():
    ids = get("esearch.fcgi", db="gap", term=term, retmax=500)["esearchresult"]["idlist"]
    time.sleep(0.4)
    seen = set()
    for i in range(0, len(ids), 100):
        res = get("esummary.fcgi", db="gap", id=",".join(ids[i:i + 100]))["result"]
        time.sleep(0.4)
        for uid in res.get("uids", []):
            d = res[uid]
            if d.get("d_object_type") != "study":
                continue
            s = d["d_study_results"]
            phs, name = s["d_study_id"], s["d_study_name"]
            base = phs.split(".")[0]
            if re.search(rx, name) and base not in seen:
                seen.add(base)
                print(f"{prog}\t{base}\t{phs}\t{name}")
    print(f"# {prog}: {len(ids)} hits, {len(seen)} name-matched studies", file=sys.stderr)
