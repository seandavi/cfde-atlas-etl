"""Harvest creators (ORCID, affiliation) for DCC DataCite clients."""
import json, time, urllib.parse, urllib.request, collections
res={}
for c in ["psc.hubmap","psc.sennet","bf.discover"]:
    url="https://api.datacite.org/dois?"+urllib.parse.urlencode({"client-id":c,"page[size]":1000,"page[cursor]":1,"affiliation":"true"})
    rows=[]
    while url:
        d=json.load(urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"cfde-atlas-etl research probe"}),timeout=300)); time.sleep(1)
        for x in d["data"]:
            a=x["attributes"]
            rows.append(dict(doi=x["id"],year=a.get("publicationYear"),creators=[dict(name=cr.get("name"),orcid=[(n.get("nameIdentifier") or "").rsplit("/",1)[-1] for n in cr.get("nameIdentifiers",[]) if n.get("nameIdentifierScheme")=="ORCID"],aff=[(af.get("name"),af.get("affiliationIdentifier")) for af in cr.get("affiliation",[]) if isinstance(af,dict)]) for cr in a.get("creators",[])],
                publisher=a.get("publisher"), rel=[(r.get("relationType"),r.get("relatedIdentifier")) for r in a.get("relatedIdentifiers") or []]))
        url=d.get("links",{}).get("next") if d["data"] else None
    res[c]=rows
    orc=collections.Counter(o for r in rows for cr in r["creators"] for o in cr["orcid"])
    aff=collections.Counter(af[1] or af[0] for r in rows for cr in r["creators"] for af in cr["aff"])
    names=collections.Counter(cr["name"] for r in rows for cr in r["creators"])
    print(c,len(rows),"dois;",len(names),"creator names;",len(orc),"distinct ORCIDs;",len(aff),"affiliations; ror ids:",sum(1 for k in aff if k and 'ror.org' in str(k)), flush=True)
json.dump(res,open("dc_creators.json","w"))
