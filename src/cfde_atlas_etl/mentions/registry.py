"""Identifier registry: which CFDE dataset identifiers we look for, and how.

Each pattern pairs Europe PMC queries (to find candidate papers) with a regex
(to find the identifier in JATS full text) and a normalizer that renders the
match in the same canonical form `analytics.c2m2_dataset_ids` uses, so mentions
join to C2M2 collections.

Canonical forms:
- DOIs: ``doi:<lower-cased doi>``. HuBMAP ``HBM…`` and SenNet ``SNT…`` ids are
  rendered as their DOIs (the resources mint ``10.35079/<id>`` and
  ``10.60586/<id>``), so a paper citing the bare id and one citing the DOI meet.
- Resource-local ids: ``<scheme>:<id>`` (``mw:ST000123``, ``lincs:LDG-1202``).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class IdPattern:
    pattern_id: str
    resource: str
    queries: tuple[str, ...]
    regex: re.Pattern[str]
    normalize: Callable[[str], str]


def _doi(m: str) -> str:
    return f"doi:{m.lower()}"


def _prefixed(prefix: str) -> Callable[[str], str]:
    def norm(m: str) -> str:
        return f"{prefix}{m.lower()}"

    return norm


def _scheme(scheme: str, upper: bool = True) -> Callable[[str], str]:
    def norm(m: str) -> str:
        return f"{scheme}:{m.upper() if upper else m}"

    return norm


PATTERNS: tuple[IdPattern, ...] = (
    IdPattern(
        "mw_doi",
        "metabolomics",
        ('"10.21228"',),
        re.compile(r"10\.21228/M8[A-Z0-9]{4}", re.I),
        _doi,
    ),
    IdPattern(
        "mw_study",
        "metabolomics",
        ('"Metabolomics Workbench"',),
        re.compile(r"\b(?:ST|PR)\d{6}\b"),
        _scheme("mw"),
    ),
    IdPattern(
        # 10.26275 is Pennsieve's prefix; SPARC is its main but not only user.
        # analytics.dataset_mentions.in_c2m2 says whether the DOI is a SPARC dataset.
        "sparc_doi",
        "sparc",
        ('"10.26275"',),
        re.compile(r"10\.26275/[a-z0-9]{4}-[a-z0-9]{4}", re.I),
        _doi,
    ),
    IdPattern(
        "hubmap_id",
        "hubmap",
        ('"10.35079"', '"HuBMAP"'),
        re.compile(r"\bHBM\d{3}\.[A-Z]{4}\.\d{3}\b", re.I),
        _prefixed("doi:10.35079/"),
    ),
    IdPattern(
        "sennet_id",
        "sennet",
        ('"10.60586"', '"SenNet"'),
        re.compile(r"\bSNT\d{3}\.[A-Z]{4}\.\d{3}\b", re.I),
        _prefixed("doi:10.60586/"),
    ),
    IdPattern(
        "lincs_dataset",
        "lincs",
        ('"LINCS Data Portal" OR "lincsportal"', '"LINCS" AND "LDG"'),
        re.compile(r"\bLDG-\d{3,6}\b"),
        _scheme("lincs"),
    ),
    IdPattern(
        "exrna_id",
        "exrna",
        ('"exRNA Atlas" OR "exrna-atlas.org"',),
        re.compile(r"\bEXR-[A-Za-z0-9]+-(?:ST|AN|BS)\b"),
        _scheme("exrna", upper=False),
    ),
    IdPattern(
        "4dn_accession",
        "4dn",
        ('"4DN Data Portal" OR "data.4dnucleome.org"',),
        re.compile(r"\b4DN(?:ES|EX|FI|BS|SR)[A-Z0-9]{7}\b"),
        _scheme("4dn"),
    ),
)

BY_ID: dict[str, IdPattern] = {p.pattern_id: p for p in PATTERNS}
