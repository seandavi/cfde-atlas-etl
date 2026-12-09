"""PMC BioC passages (cdsci-lake `lake.pmc.passages`) -> per-section plain text. Pure functions.

The lake holds the PMC open-access corpus as BioC passages tagged with a ``section_type``
(METHODS, RESULTS, ...). `sections_from_passages` renders them into the same
section -> text mapping `pubsearch.evidence.sections` builds from JATS, so
`label.mentions_in_sections` labels both the same way. `scripts/export_pmc_passages.py`
writes the JSONL this module reads.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

# BioC section_type -> Field_Search section name. Figure and table captions read as "Other"
# (a use section); everything unlisted (competing interests, author contributions, ...) is
# left to the whole-document "" key, which label.py reads as back matter.
BIOC_SECTIONS: dict[str, str] = {
    "TITLE": "Title",
    "ABSTRACT": "Abstract",
    "INTRO": "Introduction",
    "METHODS": "Methods",
    "RESULTS": "Results",
    "DISCUSS": "Discussion",
    "CONCL": "Conclusion",
    "ACK_FUND": "Acknowledgement & Funding",
    "REF": "References",
    "SUPPL": "Supplemental",
    "FIG": "Other",
    "TABLE": "Other",
}


def sections_from_passages(passages: Iterable[tuple[str | None, str | None]]) -> dict[str, str]:
    """(section_type, text) passages, in document order -> plain text per section.

    One line per passage, so a passage never runs into the next sentence.
    """
    out: dict[str, list[str]] = {}
    everything: list[str] = []
    for section_type, text in passages:
        if not text:
            continue
        everything.append(text)
        name = BIOC_SECTIONS.get((section_type or "").upper())
        if name:
            out.setdefault(name, []).append(text)
    secs = {name: "\n".join(texts) for name, texts in out.items()}
    secs[""] = "\n".join(everything)
    return secs


def load_passages(path: Path) -> dict[str, dict[str, str]]:
    """JSONL rows {pmcid, passage_index, section_type, text} -> pmcid -> sections."""
    rows: dict[str, list[tuple[int, str | None, str | None]]] = {}
    with path.open() as fh:
        for line in fh:
            r = json.loads(line)
            rows.setdefault(r["pmcid"], []).append(
                (int(r["passage_index"]), r.get("section_type"), r.get("text"))
            )
    return {
        pmcid: sections_from_passages((st, text) for _, st, text in sorted(ps))
        for pmcid, ps in rows.items()
    }
