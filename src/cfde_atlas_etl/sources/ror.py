"""ROR v2 affiliation matching client. Docs: https://ror.readme.io/docs/rest-api"""

from __future__ import annotations

import asyncio
import html
import re
import unicodedata
from typing import Any

import httpx

BASE_URL = "https://api.ror.org/v2/organizations"
MAX_QUERY = 500  # long affiliation blobs only add noise
RETRIES = 4

# NIH-style abbreviations in all-caps RePORTER / dbGaP strings ("UNIV OF ARKANSAS FOR MED
# SCIS"); ROR's matcher reads MED as an acronym (College Station Medical Center), so spell
# them out. Mixed-case author affiliations are left alone ("Lab", "Res" read fine there).
ABBREV = {
    "UNIV": "UNIVERSITY",
    "MED": "MEDICAL",
    "CTR": "CENTER",
    "CNTR": "CENTER",
    "HOSP": "HOSPITAL",
    "SCH": "SCHOOL",
    "SCI": "SCIENCE",
    "SCIS": "SCIENCES",
    "INST": "INSTITUTE",
    "RES": "RESEARCH",
    "FDN": "FOUNDATION",
    "HLTH": "HEALTH",
    "BR": "BRANCH",
    "COL": "COLLEGE",
    "LAB": "LABORATORY",
    "LABS": "LABORATORIES",
}
ABBREV_RE = re.compile(r"\b(" + "|".join(ABBREV) + r")\b")

# Guard words: an org name made only of these says nothing about which institution it is.
STOP = set(
    "a an and the of for at in on de del della des di du da do la le les el y und fur".split()  # noqa: SIM905
)
GENERIC = set(
    """university universities universitat universite universidad universidade universita
    college school institute institut instituto istituto institution center centre centro
    medical medicine hospital hospitals clinic clinical health healthcare sciences science
    research laboratory laboratories national state department dept faculty foundation
    inc llc ltd corp corporation company co gmbh ag sa plc system systems group association
    society network program division branch unit technology technologies academy general
    city county therapeutics pharmaceutical pharmaceuticals pharma biosciences biotechnology
    biotech diagnostics international""".split()  # noqa: SIM905
) | {k.lower() for k in ABBREV}
GENERIC = {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in GENERIC}  # as _words
FOLD = str.maketrans("łŁıøØđĐß", "lLioOdDs")  # letters NFKD does not decompose


def ror_query(affiliation: str) -> str:
    """The string sent to ROR: HTML entities decoded and, in all-caps strings, NIH
    abbreviations spelled out."""
    s = html.unescape(affiliation)
    return s if re.search("[a-z]", s) else ABBREV_RE.sub(lambda m: ABBREV[m[1]], s)


def _words(s: str) -> list[str]:
    """Lower-cased ASCII words, stop words dropped, a plural "s" stripped."""
    s = "".join(c if c.isalnum() else " " for c in s.translate(FOLD))
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return [
        w[:-1] if len(w) > 3 and w.endswith("s") else w
        for w in s.split()
        if len(w) > 1 and w not in STOP
    ]


def shares_name(query: str, names: list[str]) -> bool:
    """Guard against ROR's confident mismatches: some name of the org (display, label,
    alias or acronym) shares a specific word with the query ("HudsonAlpha" also matches
    "HUDSON-ALPHA"), or, for a name made only of generic words ("University Health
    Network"), appears whole. One-word generic aliases ("The Med") do not count."""
    words = _words(query)
    q, joined = set(words), "".join(words)
    for n in names:
        w = set(_words(n))
        specific = w - GENERIC
        if specific:
            if any(t in q or (len(t) >= 5 and t in joined) for t in specific):
                return True
        elif len(w) > 1 and w <= q:
            return True
    return False


def _display_name(org: dict[str, Any]) -> str | None:
    names = org.get("names") or []
    for n in names:
        if "ror_display" in (n.get("types") or []):
            return n.get("value")
    return names[0].get("value") if names else None


def _country(org: dict[str, Any]) -> str | None:
    for loc in org.get("locations") or []:
        name = (loc.get("geonames_details") or {}).get("country_name")
        if name:
            return name
    return None


def summarize(
    affiliation: str, payload: dict[str, Any], query: str | None = None
) -> dict[str, Any]:
    """One raw.ror_affiliation_match row from a ROR affiliation response for `query`
    (default: the affiliation itself). A chosen match that fails `shares_name` is dropped:
    chosen is false and `rejected` names the guard."""
    query = affiliation if query is None else query
    items = payload.get("items") or []
    chosen = next((i for i in items if i.get("chosen")), None)
    rejected = None
    if chosen and not shares_name(
        query, [n.get("value") or "" for n in (chosen.get("organization") or {}).get("names") or []]
    ):
        chosen, rejected = None, "no_shared_name"
    top = items[0] if items else None
    org = (chosen or {}).get("organization") or {}
    return {
        "affiliation": affiliation,
        "query": query,
        "rejected": rejected,
        "chosen": chosen is not None,
        "ror_id": org.get("id"),
        "ror_name": _display_name(org) if chosen else None,
        "country": _country(org) if chosen else None,
        "score": chosen.get("score") if chosen else None,
        "top_ror_id": ((top or {}).get("organization") or {}).get("id"),
        "top_score": (top or {}).get("score"),
        "response": {"items": items[:3]},
    }


async def match(client: httpx.AsyncClient, affiliation: str) -> dict[str, Any]:
    """Match ror_query(affiliation) and summarize the answer."""
    query = ror_query(affiliation)
    for attempt in range(RETRIES):
        try:
            r = await client.get(BASE_URL, params={"affiliation": query[:MAX_QUERY]})
            if r.status_code == 429 or r.status_code >= 500:
                raise httpx.HTTPStatusError("retryable", request=r.request, response=r)
            r.raise_for_status()
            return summarize(affiliation, r.json(), query)
        except (httpx.TransportError, httpx.HTTPStatusError):
            if attempt == RETRIES - 1:
                raise
            await asyncio.sleep(5 * 2**attempt)
    raise AssertionError("unreachable")
