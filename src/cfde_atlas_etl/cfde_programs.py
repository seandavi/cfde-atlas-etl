"""The CFDE program and center registry, cfde_programs.yaml (#130).

from cfde_atlas_etl.cfde_programs import load_registry
reg = load_registry()
[p.id for p in reg.programs]       # resource:<id> graph nodes
reg.reuse_programs()                # {name: (C2M2 slug or None, RePORTER title regex)}
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

REGISTRY_YAML = Path(__file__).with_name("cfde_programs.yaml")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Grant(_Model):
    core: str
    role: Literal["dcc", "cfde_engagement"]


class Component(_Model):
    id: str
    name: str
    reporter_title_re: str


class Program(_Model):
    id: str
    name: str
    full_name: str
    archived: bool
    last_cf_support_fy: int | None
    cf_support_source: str
    data_type: Literal["sequencing", "non_sequencing", "multimodal_atlas"]
    data_type_note: str | None = None
    drc: str
    c2m2: list[str]
    components: list[Component] = []
    portals: list[str]
    grants: list[Grant]
    names: list[str]
    reporter_title_re: str | None


class Center(_Model):
    id: str
    name: str
    drc: str
    grant: str
    homepage: str
    names: list[str]


class Registry(_Model):
    source: str
    centers_source: str
    checked: dt.date
    archived_source: str
    metadata_checked: dt.date
    programs: list[Program]
    centers: list[Center]

    def resource_ids(self) -> set[str]:
        """Every resource:<id> the registry defines (programs, components, centers)."""
        return {
            *(p.id for p in self.programs),
            *(c.id for p in self.programs for c in p.components),
            *(c.id for c in self.centers),
        }

    def reuse_programs(self) -> dict[str, tuple[str | None, str]]:
        """{name: (C2M2 DCC slug or None, RePORTER title regex)}: the program grant sets of
        experiments/reuse and scripts/stage_lake.py (Bridge2AI as its components)."""
        out: dict[str, tuple[str | None, str]] = {}
        for p in self.programs:
            for c in p.components:
                out[c.name] = (c.id, c.reporter_title_re)
            if p.reporter_title_re:
                out[p.name] = (p.c2m2[0] if p.c2m2 else None, p.reporter_title_re)
        return out


def load_registry(path: Path = REGISTRY_YAML) -> Registry:
    reg = Registry.model_validate(yaml.safe_load(path.read_text()))
    ids = [p.id for p in reg.programs] + [c.id for p in reg.programs for c in p.components]
    ids += [c.id for c in reg.centers]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate resource ids in {path}")
    return reg
