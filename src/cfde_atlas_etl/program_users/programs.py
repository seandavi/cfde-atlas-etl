"""Load program_users/programs.yaml: Europe PMC queries, text patterns and team-grant lookups."""

from __future__ import annotations

import re
from functools import cached_property
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from cfde_atlas_etl.cfde_programs import load_registry
from cfde_atlas_etl.sources.epmc import build_query

PROGRAMS_YAML = Path(__file__).with_name("programs.yaml")
DATE_WINDOW = (2023, 2026)


class ProgramQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    terms: list[str]
    and_terms: list[str] = []
    not_terms: list[str] = []

    def render(self, date_window: tuple[int, int] = DATE_WINDOW) -> str:
        """Methods-section Europe PMC query, preprints excluded."""
        q = build_query(
            ",".join(self.terms),
            "Methods",
            and_terms=",".join(self.and_terms),
            and_section="Methods" if self.and_terms else "",
            not_terms=",".join(self.not_terms),
            not_section="Methods" if self.not_terms else "",
            date_window=date_window,
        )
        return f"{q} NOT SRC:PPR"


class TeamLookup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reporter_text: str | None = None
    fields: str = "projecttitle"
    activity_codes: list[str] = []
    core_projects: list[str] = []


def term_pattern(term: str) -> str:
    """Regex for a query term: acronyms (no space, an upper-case letter) match case-sensitively."""
    body = re.escape(term)
    # \b only next to word characters, so "sparc.science" and "4DN" still anchor.
    left = r"\b" if term[0].isalnum() else ""
    right = r"\b" if term[-1].isalnum() else ""
    sensitive = " " not in term and any(c.isupper() for c in term)
    return f"{'' if sensitive else '(?i)'}{left}{body}{right}"


class Program(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    queries: list[ProgramQuery]
    text: list[str] = []
    text_not: str | None = None
    resource: str | None = None
    fulltext: Literal["all", "nih_funded"] = "all"
    fulltext_sample: int | None = None
    team: TeamLookup = TeamLookup()

    def rendered_queries(self) -> list[str]:
        return [q.render() for q in self.queries]

    @cached_property
    def name_patterns(self) -> list[re.Pattern[str]]:
        terms = [t for q in self.queries for t in q.terms]
        return [re.compile(p) for p in [*(term_pattern(t) for t in terms), *self.text]]

    @cached_property
    def other_meaning(self) -> re.Pattern[str] | None:
        return re.compile(self.text_not) if self.text_not else None

    def names_program(self, sentence: str) -> bool:
        """True when `sentence` names the program (and not in another meaning)."""
        if not any(p.search(sentence) for p in self.name_patterns):
            return False
        return not (self.other_meaning and self.other_meaning.search(sentence))


def load_programs(path: Path = PROGRAMS_YAML) -> list[Program]:
    raw = yaml.safe_load(path.read_text()) or {}
    programs = [Program.model_validate(p) for p in raw.get("programs", [])]
    ids = [p.id for p in programs]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate program ids in {path}")
    # ids and resource slugs are the CFDE program registry's (#130)
    known = load_registry().resource_ids()
    if unknown := sorted({*ids, *(p.resource for p in programs if p.resource)} - known):
        raise ValueError(f"{path}: not in cfde_programs.yaml: {unknown}")
    return programs
