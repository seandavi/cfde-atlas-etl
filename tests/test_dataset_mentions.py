"""Tests for dataset identifier extraction (#86)."""

from __future__ import annotations

from cfde_atlas_etl.mentions.extract import extract, label
from cfde_atlas_etl.mentions.registry import BY_ID, PATTERNS

JATS = """<?xml version="1.0"?>
<article>
  <front><article-meta><title-group><article-title>Kidney atlas</article-title></title-group>
  </article-meta></front>
  <body>
    <sec sec-type="methods"><title>Methods</title>
      <p>CODEX spleen samples were downloaded from the HuBMAP portal (HBM389.PKHL.936).
      Metabolite tables were obtained from the Metabolomics Workbench study ST000046.</p>
    </sec>
    <sec><title>Data availability</title>
      <p>Our new data have been deposited at HuBMAP under doi:10.35079/HBM733.RLXG.597.</p>
    </sec>
  </body>
  <back><ref-list><ref id="r1"><mixed-citation>SPARC dataset. 10.26275/MAQ2-EII4</mixed-citation>
  </ref></ref-list></back>
</article>
"""


def test_registry_ids_unique() -> None:
    assert len(BY_ID) == len(PATTERNS)


def test_normalizers() -> None:
    assert BY_ID["hubmap_id"].normalize("HBM733.RLXG.597") == "doi:10.35079/hbm733.rlxg.597"
    assert BY_ID["mw_doi"].normalize("10.21228/M8VD96") == "doi:10.21228/m8vd96"
    assert BY_ID["mw_study"].normalize("ST000046") == "mw:ST000046"


def test_extract_labels_and_sections() -> None:
    pats = [BY_ID[p] for p in ("hubmap_id", "mw_study", "sparc_doi")]
    got = {m.identifier: m for m in extract(JATS, pats)}
    assert set(got) == {
        "doi:10.35079/hbm389.pkhl.936",
        "doi:10.35079/hbm733.rlxg.597",
        "mw:ST000046",
        "doi:10.26275/maq2-eii4",
    }
    assert got["doi:10.35079/hbm389.pkhl.936"].relation == "reuse"
    assert got["doi:10.35079/hbm733.rlxg.597"].relation == "deposit"
    assert got["doi:10.26275/maq2-eii4"].relation == "reference"
    assert got["doi:10.26275/maq2-eii4"].sections == ["References"]
    assert "Methods" in got["mw:ST000046"].sections


def test_label() -> None:
    assert label("Data were deposited and downloaded", only_references=False) == "mixed"
    assert label("We thank them", only_references=False) == "unclear"


BACK_NOTES = """<?xml version="1.0"?>
<article><front><article-meta><title-group><article-title>T</article-title></title-group>
</article-meta></front><body><sec><title>Methods</title><p>We did things.</p></sec></body>
<back><notes><title>Data availability</title><p>Data are deposited at the Metabolomics
Workbench (doi:10.21228/M8VD96).</p></notes></back></article>"""


def test_back_matter_notes_are_scanned() -> None:
    got = extract(BACK_NOTES, [BY_ID["mw_doi"]])
    assert [m.identifier for m in got] == ["doi:10.21228/m8vd96"]
    assert got[0].sections == ["Back matter"]
    assert got[0].relation == "deposit"
