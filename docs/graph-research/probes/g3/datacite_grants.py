"""DataCite DOIs whose fundingReferences.awardNumber contains a program grant serial (IC+6 digits).
Saves every hit (doi, client, type, year, award numbers, relatedIdentifiers) to datacite_grant_hits.parquet."""
import json, re, sys, time, urllib.parse, urllib.request
import duckdb

D = "https://api.datacite.org/dois"
rows = duckdb.sql("select program, core_project_num from '/data/davsean/tmp/reuse/program_grants.parquet'").fetchall()
progs = {}
for p, g in rows:
    m = re.fullmatch(r"[A-Z0-9]{3}([A-Z]{2}\d{6})", g)
    if m:
        progs.setdefault(p, set()).add(m[1])


def get(params):
    url = D + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "cfde-atlas-etl research probe"})
    d = json.load(urllib.request.urlopen(req, timeout=60))
    time.sleep(0.5)
    return d


out = []
for p, serials in sorted(progs.items()):
    serials = sorted(serials)
    seen = set()
    for i in range(0, len(serials), 12):
        q = " OR ".join(f"fundingReferences.awardNumber:*{s}*" for s in serials[i : i + 12])
        page = 1
        while True:
            d = get({"query": q, "page[size]": 1000, "page[number]": page})
            for x in d["data"]:
                if x["id"] in seen:
                    continue
                seen.add(x["id"])
                a = x["attributes"]
                out.append(dict(
                    program=p, doi=x["id"],
                    client=x["relationships"]["client"]["data"]["id"],
                    rtype=a["types"].get("resourceTypeGeneral"),
                    year=a.get("publicationYear"),
                    awards=[f.get("awardNumber") for f in a.get("fundingReferences") or []],
                    related=[(r.get("relationType"), r.get("relatedIdentifierType"), r.get("relatedIdentifier")) for r in a.get("relatedIdentifiers") or []],
                    citations=a.get("citationCount"), views=a.get("viewCount"), downloads=a.get("downloadCount"),
                ))
            if page >= d["meta"].get("totalPages", 1):
                break
            page += 1
    print(p, len(serials), "serials ->", len(seen), "DOIs", file=sys.stderr)
json.dump(out, open("datacite_grant_hits.json", "w"))
