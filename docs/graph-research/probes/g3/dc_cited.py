import json, time, urllib.parse, urllib.request
D="https://api.datacite.org/dois"
out=[]
for label,base in {"SPARC":{"client-id":"bf.discover"},"HuBMAP":{"client-id":"psc.hubmap"},"HuBMAP-ref":{"client-id":"psc.hubmap-ref"},"SenNet":{"client-id":"psc.sennet"},"MW":{"prefix":"10.21228"},"MassIVE":{"prefix":"10.25345"}}.items():
    q=dict(base,**{"has-citations":"1","page[size]":"500"})
    req=urllib.request.Request(D+"?"+urllib.parse.urlencode(q),headers={"User-Agent":"cfde-atlas-etl research probe"})
    d=json.load(urllib.request.urlopen(req,timeout=120)); time.sleep(1)
    for x in d["data"]:
        a=x["attributes"]; rel=x.get("relationships",{})
        out.append(dict(src=label,doi=x["id"],cit=a.get("citationCount"),citing=[c["id"] for c in rel.get("citations",{}).get("data",[])],
            refs=[c["id"] for c in rel.get("references",{}).get("data",[])], parts=len(rel.get("parts",{}).get("data",[])),
            related=[(r.get("relationType"),r.get("relatedIdentifier")) for r in a.get("relatedIdentifiers") or []]))
    print(label,len(d["data"]))
json.dump(out,open("dc_cited.json","w"))
