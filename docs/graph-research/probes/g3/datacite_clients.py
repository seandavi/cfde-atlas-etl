"""Per-DCC DataCite inventory: totals, related identifiers, Make Data Count signals."""
import json, time, urllib.parse, urllib.request

D = "https://api.datacite.org/dois"
targets = {  # label: filter params
    "HuBMAP datasets (psc.hubmap)": {"client-id": "psc.hubmap"},
    "HuBMAP ref atlas (psc.hubmap-ref)": {"client-id": "psc.hubmap-ref"},
    "SenNet (psc.sennet)": {"client-id": "psc.sennet"},
    "Pennsieve/SPARC (bf.discover)": {"client-id": "bf.discover"},
    "Metabolomics WB (prefix 10.21228)": {"prefix": "10.21228"},
    "MassIVE (prefix 10.25345)": {"prefix": "10.25345"},
}
filters = {
    "total": {},
    "has_citations": {"has-citations": "1"},
    "has_views": {"has-views": "1"},
    "has_downloads": {"has-downloads": "1"},
    "fundingRef": {"query": "_exists_:fundingReferences.awardNumber"},
    "IsDescribedBy": {"query": "relatedIdentifiers.relationType:IsDescribedBy"},
    "IsSupplementTo": {"query": "relatedIdentifiers.relationType:IsSupplementTo"},
    "IsCitedBy|IsReferencedBy": {"query": "relatedIdentifiers.relationType:(IsCitedBy OR IsReferencedBy)"},
    "IsDerivedFrom": {"query": "relatedIdentifiers.relationType:IsDerivedFrom"},
    "creator_ORCID": {"query": "creators.nameIdentifiers.nameIdentifierScheme:ORCID"},
}


def total(params):
    q = dict(params, **{"page[size]": 0})
    req = urllib.request.Request(D + "?" + urllib.parse.urlencode(q), headers={"User-Agent": "cfde-atlas-etl research probe"})
    for _ in range(3):
        try:
            d = json.load(urllib.request.urlopen(req, timeout=60))
            time.sleep(0.4)
            return d["meta"]["total"]
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(3)
    return f"ERR {err}"


print("| target | " + " | ".join(filters) + " |")
print("|---" * (len(filters) + 1) + "|")
for label, base in targets.items():
    print(f"| {label} | " + " | ".join(str(total(dict(base, **f))) for f in filters.values()) + " |", flush=True)
