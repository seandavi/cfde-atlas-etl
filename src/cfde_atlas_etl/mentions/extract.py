"""JATS full text -> dataset identifier mentions with context and a relation label.

Pure functions, no network or DB.

The relation label is a keyword heuristic (``method = heuristic-v1``) over the
sentence holding the identifier and the one before it:

- ``deposit``: the paper's own data ("deposited", "data availability", "uploaded").
- ``reuse``: someone else's data ("downloaded", "obtained from", "publicly available").
- ``mixed``: both kinds of cue.
- ``reference``: the identifier appears only in the reference list (a data citation).
- ``unclear``: neither.

It is a triage signal, not a verdict; a classifier can overwrite it later with a
different ``method``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from cfde_atlas_etl.mentions.registry import IdPattern
from cfde_atlas_etl.pubsearch.evidence import MAX_SENTENCE, sections

METHOD = "heuristic-v1"

# Sections in preference order for the representative sentence.
_SECTION_ORDER = (
    "Methods",
    "Results",
    "Other",
    "Discussion",
    "Introduction",
    "Conclusion",
    "Abstract",
    "Title",
    "Acknowledgement & Funding",
    "Supplemental",
    "References",
)
# Text outside the sections above (e.g. <notes> data-availability statements in <back>).
_BACK_MATTER = "Back matter"
_SENTENCE_SPLIT = re.compile(r"\n+|(?<=[.?!])\s+(?=[A-Z0-9])")

DEPOSIT = re.compile(
    r"deposit|have been (?:made )?(?:publicly )?available|(?:are|is) (?:publicly |openly |freely )?"
    r"available|been submitted|uploaded|data availability|can be (?:accessed|found)|"
    r"accessible (?:at|via|through)|assigned|under (?:the )?(?:project|study|accession)",
    re.I,
)
REUSE = re.compile(
    r"download|obtained from|retrieved|acquired from|we used|were used|was used|"
    r"re-?analy|publicly available (?:data|dataset)|public(?:ly available)? datasets?|"
    r"previously published|collected from|accessed from|extracted from|"
    r"from the .{0,40}(?:portal|workbench|database|repository)",
    re.I,
)


@dataclass
class Mention:
    identifier: str
    pattern_id: str
    resource: str
    raw_match: str
    sections: list[str] = field(default_factory=list)
    n_occurrences: int = 0
    sentence: str | None = None
    context: str | None = None
    relation: str = "unclear"


def _sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE_SPLIT.split(text) if s.strip()]


def label(context: str, only_references: bool) -> str:
    if only_references:
        return "reference"
    dep, use = bool(DEPOSIT.search(context)), bool(REUSE.search(context))
    if dep and use:
        return "mixed"
    return "deposit" if dep else "reuse" if use else "unclear"


def extract(xml: str, patterns: list[IdPattern]) -> list[Mention]:
    """All identifier mentions for `patterns` in one paper, one per identifier."""
    secs = sections(xml)
    found: dict[str, Mention] = {}
    contexts: dict[str, list[tuple[int, str, str]]] = {}
    for rank, name in enumerate(_SECTION_ORDER):
        sents = _sentences(secs.get(name, ""))
        for i, sent in enumerate(sents):
            for p in patterns:
                for m in p.regex.finditer(sent):
                    ident = p.normalize(m.group(0))
                    men = found.setdefault(
                        ident, Mention(ident, p.pattern_id, p.resource, m.group(0))
                    )
                    men.n_occurrences += 1
                    if name not in men.sections:
                        men.sections.append(name)
                    prev = sents[i - 1] if i else ""
                    contexts.setdefault(ident, []).append((rank, sent, f"{prev} {sent}".strip()))
    # Whole-document pass for identifiers the section split missed (JATS <notes>, <fn-group>, ...).
    rank = len(_SECTION_ORDER)
    sents = _sentences(secs.get("", ""))
    for i, sent in enumerate(sents):
        for p in patterns:
            for m in p.regex.finditer(sent):
                ident = p.normalize(m.group(0))
                if ident in found and _BACK_MATTER not in found[ident].sections:
                    continue
                men = found.setdefault(ident, Mention(ident, p.pattern_id, p.resource, m.group(0)))
                men.n_occurrences += 1
                if _BACK_MATTER not in men.sections:
                    men.sections.append(_BACK_MATTER)
                prev = sents[i - 1] if i else ""
                contexts.setdefault(ident, []).append((rank, sent, f"{prev} {sent}".strip()))
    for ident, men in found.items():
        _, sent, _ = min(contexts[ident], key=lambda c: c[0])
        men.sentence = sent[:MAX_SENTENCE]
        # Label from every non-reference context, so "deposited … and downloaded …" reads as mixed.
        body = [
            c
            for r, _, c in contexts[ident]
            if r >= len(_SECTION_ORDER) or _SECTION_ORDER[r] != "References"
        ]
        men.context = " || ".join(body)[: 3 * MAX_SENTENCE] or None
        men.relation = label(" ".join(body), only_references=not body)
    return list(found.values())
