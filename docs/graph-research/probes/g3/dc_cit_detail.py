import json, time, urllib.parse, urllib.request
rows=json.load(open("dc_cited.json"))
for r in rows:
    for _ in range(3):
        try:
            req=urllib.request.Request("https://api.datacite.org/dois/"+urllib.parse.quote(r["doi"]),headers={"User-Agent":"cfde-atlas-etl research probe"})
            d=json.load(urllib.request.urlopen(req,timeout=60))["data"]; break
        except Exception: time.sleep(3)
    r["citing"]=[c["id"] for c in d["relationships"]["citations"]["data"]]
    r["year_cit"]=d["attributes"].get("citationsOverTime")
    time.sleep(0.35)
json.dump(rows,open("dc_cited.json","w"))
