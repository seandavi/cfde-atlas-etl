"""DataCite DOIs naming a program in metadata (title/description/subjects), excluding the DCC's own clients."""
import json, time, urllib.parse, urllib.request, collections
names={"HuBMAP":'"HuBMAP" OR "Human BioMolecular Atlas Program"',"SenNet":'"SenNet" OR "Cellular Senescence Network"',"4DN":'"4D Nucleome" OR "4DN"',
"SPARC":'"Stimulating Peripheral Activity to Relieve Conditions" OR "SPARC portal" OR "sparc.science"',"Kids First":'"Kids First" OR "Gabriella Miller"',"GTEx":'"GTEx" OR "Genotype-Tissue Expression"',
"LINCS":'"LINCS" OR "Library of Integrated Network-based Cellular Signatures"',"MoTrPAC":'"MoTrPAC"',"Bridge2AI":'"Bridge2AI"',"Metabolomics Workbench":'"Metabolomics Workbench"',
"HMP":'"Human Microbiome Project"',"exRNA":'"exRNA" OR "Extracellular RNA Communication"',"SCGE":'"Somatic Cell Genome Editing"',"GlyGen":'"GlyGen"',"IDG":'"Illuminating the Druggable Genome"',"KOMP2":'"KOMP2" OR "Knockout Mouse Phenotyping"'}
own={"psc.hubmap","psc.hubmap-ref","psc.sennet","bf.discover","cdl.ucsd"}
res={}
for p,q in names.items():
    url="https://api.datacite.org/dois?"+urllib.parse.urlencode({"query":q,"page[size]":1000})
    d=json.load(urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"cfde-atlas-etl research probe"}),timeout=180)); time.sleep(1)
    xs=[(x["id"],x["relationships"]["client"]["data"]["id"],x["attributes"]["types"].get("resourceTypeGeneral")) for x in d["data"]]
    ext=[x for x in xs if x[1] not in own]
    c=collections.Counter(x[1] for x in ext); t=collections.Counter(x[2] for x in ext)
    print(f"| {p} | {d['meta']['total']} | {len(ext)} of first {len(xs)} | {', '.join(f'{k} {v}' for k,v in c.most_common(5))} | {t.get('Dataset',0)} |",flush=True)
    res[p]=xs
json.dump(res,open("dc_names.json","w"))
