"""Flow: DCC deposit records -> staged files (#118).

    <DATA_DIR>/raw/hubmap_entities/<date>/entities.ndjson.gz   HuBMAP datasets + collections
    <DATA_DIR>/raw/sennet_entities/<date>/entities.ndjson.gz   SenNet datasets + collections
    <DATA_DIR>/raw/datacite_dcc/<date>/dois.ndjson.gz          DataCite DOIs of DCC clients
    <DATA_DIR>/raw/exrna/<date>/studies.ndjson.gz              exRNA Atlas analyses (studiesGrData.json)

HuBMAP and SenNet are Elasticsearch search APIs, paged with search_after; only the fields
the graph needs are kept (records also carry user emails and file lists). DataCite clients
are cursor-paged at 1,000 DOIs per call. exRNA is one public JSON file, kept whole (one
record per analysis, keyed by its EXR-...-AN id). Requests are sequential.

    uv run python -m cfde_atlas_etl.flows.dcc_deposits [hubmap sennet datacite exrna]
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import sys
from typing import Any

import httpx

from cfde_atlas_etl.runlog import flow, retry
from cfde_atlas_etl.staging import stage

logger = logging.getLogger(__name__)

PORTALS = {
    "hubmap": ("https://search.api.hubmapconsortium.org/v3/search", "hubmap_id"),
    "sennet": ("https://search.api.sennetconsortium.org/search", "sennet_id"),
}
# contributors are listed field by field so their emails stay out
ES_FIELDS = [
    "uuid", "entity_type", "registered_doi", "title", "dataset_type", "status",
    "creation_action", "group_name", "data_access_level", "immediate_ancestor_ids",
    "dbgap_study_url", "dbgap_sra_experiment_url", "published_timestamp",
    "created_timestamp", "last_modified_timestamp", "next_revision_uuid",
    "previous_revision_uuid", "datasets.uuid",
    *(f"contributors.{f}" for f in ("name", "first_name", "last_name", "middle_name_or_initial",
                                    "orcid_id", "orcid", "affiliation", "is_contact")),
]  # fmt: skip
DATACITE = "https://api.datacite.org/dois"
DATACITE_CLIENTS = ["psc.hubmap", "psc.sennet", "datacite.gtex"]
DATACITE_FIELDS = (
    "doi,state,url,titles,creators,publicationYear,types,created,registered,"
    "relatedIdentifiers,fundingReferences"
)
EXRNA = (
    "https://exrna-atlas.org/genboreeKB/projects/extracellular-rna-atlas-v2/exat/prjdata/"
    "studiesGrData.json"
)
PAGE = 1000


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


@retry(3, 10)
async def _post(client: httpx.AsyncClient, url: str, body: dict[str, Any]) -> dict[str, Any]:
    r = await client.post(url, json=body)
    r.raise_for_status()
    return r.json()


@retry(3, 10)
async def _get(client: httpx.AsyncClient, url: str, params: Any = None) -> Any:
    r = await client.get(url, params=params)
    r.raise_for_status()
    return r.json()


async def portal_entities(client: httpx.AsyncClient, portal: str) -> list[dict[str, Any]]:
    url, id_field = PORTALS[portal]
    body: dict[str, Any] = {
        "size": PAGE,
        "track_total_hits": True,
        "query": {"terms": {"entity_type.keyword": ["Dataset", "Collection"]}},
        "_source": [*ES_FIELDS, id_field],
        "sort": [{"uuid.keyword": "asc"}],
    }
    out: list[dict[str, Any]] = []
    while True:
        hits = (await _post(client, url, body))["hits"]
        out += [h["_source"] for h in hits["hits"]]
        if len(hits["hits"]) < PAGE:
            break
        body["search_after"] = hits["hits"][-1]["sort"]
    if len(out) != hits["total"]["value"]:
        raise RuntimeError(f"{portal}: got {len(out)} of {hits['total']['value']} entities")
    return out


async def datacite_dois(client: httpx.AsyncClient, client_id: str) -> list[dict[str, Any]]:
    params: dict[str, str] | None = {
        "client-id": client_id,
        "page[size]": str(PAGE),
        "page[cursor]": "1",
        "affiliation": "true",
        "fields[dois]": DATACITE_FIELDS,
    }
    url, out = DATACITE, []
    while url:
        body = await _get(client, url, params)
        out += [{"client_id": client_id, **d["attributes"]} for d in body["data"]]
        url, params = body.get("links", {}).get("next"), None  # next carries the cursor
        if not body["data"]:
            break
    total = body["meta"]["total"]
    if len(out) != total:
        raise RuntimeError(f"datacite {client_id}: got {len(out)} of {total} DOIs")
    return out


@flow("dcc_deposits")
async def dcc_deposits(sources: list[str] | None = None) -> dict[str, int]:
    sources = sources or ["hubmap", "sennet", "datacite", "exrna"]
    counts: dict[str, int] = {}
    async with httpx.AsyncClient(
        timeout=300, headers={"User-Agent": "cfde-atlas-etl"}, follow_redirects=True
    ) as client:
        for portal in [p for p in PORTALS if p in sources]:
            rows = await portal_entities(client, portal)
            at = _now()
            meta = {"endpoint": PORTALS[portal][0], "entity_types": ["Dataset", "Collection"]}
            with stage(f"{portal}_entities", meta=meta) as run:
                run.write_ndjson("entities", ({**r, "fetched_at": at} for r in rows))
            counts[f"{portal}_entities"] = len(rows)
        if "datacite" in sources:
            rows = []
            for c in DATACITE_CLIENTS:
                rows += await datacite_dois(client, c)
            at = _now()
            meta = {"endpoint": DATACITE, "clients": DATACITE_CLIENTS, "fields": DATACITE_FIELDS}
            with stage("datacite_dcc", meta=meta) as run:
                run.write_ndjson("dois", ({**r, "fetched_at": at} for r in rows))
            counts["datacite_dois"] = len(rows)
        if "exrna" in sources:
            studies = await _get(client, EXRNA)
            at = _now()
            with stage("exrna", meta={"endpoint": EXRNA}) as run:
                run.write_ndjson(
                    "studies",
                    ({"AnalysisID": k, **v, "fetched_at": at} for k, v in studies.items()),
                )
            counts["exrna_studies"] = len(studies)
    logger.info("dcc deposits staged: %s", counts)
    return counts


if __name__ == "__main__":
    asyncio.run(dcc_deposits(sys.argv[1:] or None))
