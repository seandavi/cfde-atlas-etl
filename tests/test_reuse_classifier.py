"""Reuse classifier (#136): the model request, the answer parsing and the build's thresholds."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import duckdb
import httpx
from pytest_httpx import HTTPXMock

from cfde_atlas_etl import graph_build as gb
from cfde_atlas_etl.flows import reuse_classifier as rc

UNIT = {
    "kind": "dataset",
    "src": "pmid:1",
    "dst": "dataset:geo:GSE1",
    "paper_title": "A paper",
    "dataset_title": "A series",
    "program": "resource:gtex",
    "attribution_route": "r2_link",
    "mentions": [
        {
            "section": "METHODS",
            "sentence": "x " * 400 + "GSE1 was downloaded." + " y" * 400,
            "exact": "GSE1",
        },
        {
            "section": "METHODS",
            "sentence": "x " * 400 + "GSE1 was downloaded." + " y" * 400,
            "exact": "GSE1",
        },
    ],
    "context": None,
}


def test_request_windows_dedupes_and_asks_attribution_only_for_repository_routes() -> None:
    req = rc.request(UNIT, {"resource:gtex": "GTEx (Genotype-Tissue Expression)"})
    (m,) = req["state"]["mentions"]  # the duplicate sentence is dropped
    assert "GSE1 was downloaded" in m and len(m) <= rc.WINDOW + 15
    assert "GTEx (Genotype-Tissue Expression)" in req["state"]["target"]
    assert set(req["questions"]) == {"use_type", "attribution"}
    asserted = rc.request({**UNIT, "attribution_route": "hosted_by"}, {})
    assert set(asserted["questions"]) == {"use_type"}
    assert rc.input_sha(req) != rc.input_sha(asserted)


async def test_classify_parses_choice_and_noul(httpx_mock: HTTPXMock) -> None:
    probs = {
        "deposit": 0.1,
        "reuse_analysis": 0.7,
        "reuse_methods": 0.1,
        "reuse_background": 0.05,
        "mention_only": 0.03,
        "unclear": 0.02,
    }
    httpx_mock.add_response(
        json={
            "success": True,
            "result": {
                "answers": {
                    "use_type": {
                        "type": "choice",
                        "choice": "reuse_analysis",
                        "probabilities": probs,
                        "confidence": 0.6,
                    },
                    "attribution": {"type": "noul", "noul": 0.8},
                },
                "usage": {"input_tokens": 321},
            },
        }
    )
    async with httpx.AsyncClient(base_url="https://example.test/ai/") as client:
        out = await rc.classify(client, rc.request(UNIT, {}))
    assert out["use_type"] == "reuse_analysis" and out["use_type_probability"] == 0.7
    assert out["attribution_probability"] == 0.8 and out["input_tokens"] == 321


def test_build_thresholds_relation(tmp_path: Path) -> None:
    def row(src: str, **p: float) -> dict:
        probs = {k: 0.0 for k in rc.USE_TYPES} | p
        return {
            "kind": "dataset",
            "src": src,
            "dst": "dataset:x",
            "method": rc.METHOD,
            "use_type": max(probs, key=lambda k: probs[k]),
            "use_type_probabilities": probs,
            "use_type_probability": max(probs.values()),
            "classified_at": "2026-12-10T00:00:00+00:00",
        }

    rows = [
        row("a", deposit=0.9, mention_only=0.1),  # deposit
        row(
            "b", reuse_analysis=0.3, reuse_methods=0.2, reuse_background=0.15, deposit=0.35
        ),  # reuse 0.65
        row("c", mention_only=0.4, unclear=0.25, deposit=0.35),  # reference 0.65
        row("d", deposit=0.5, reuse_analysis=0.45, unclear=0.05),  # below 0.6: unclear
    ]
    run = tmp_path / "run"
    run.mkdir()
    with gzip.open(run / "predictions.ndjson.gz", "wt") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)
    sql = (gb.SQL_DIR / "shared" / "55_reuse_classifier.sql").read_text()
    con = duckdb.connect()
    con.execute(sql.replace("{{staged?:reuse_classifier}}", str(run)))
    got = dict(con.sql("SELECT src, relation FROM reuse_pred_edges('dataset')").fetchall())
    assert got == {"a": "deposit", "b": "reuse", "c": "reference", "d": "unclear"}


def test_labeled_mentions_picks_one_method() -> None:
    from cfde_atlas_etl.scripts import graph_pgq

    sql = (gb.SQL_DIR / "shared" / "55_reuse_classifier.sql").read_text()
    assert f"'{rc.METHOD}'" in sql and graph_pgq.LABEL_METHOD == rc.METHOD
    con = duckdb.connect()
    macros = sql[sql.index("CREATE OR REPLACE MACRO label_method") :]  # no staged run needed
    con.execute(macros)
    con.execute("""CREATE TABLE e_mentions AS SELECT * FROM (VALUES
        ('p1', 'd1', 'deposit', 'heuristic-v1', 'prediction'),
        ('p1', 'd1', 'reuse', 'clef-flash-v1', 'prediction'),
        ('p2', 'd1', 'deposit', 'heuristic-v1', 'prediction'),
        ('p3', 'd1', 'deposit', NULL, 'knowledge_assertion'),
        ('p4', 'd1', NULL, 'regex-v1', 'prediction')
    ) t(src, dst, relation, method, knowledge_level)""")
    got = sorted(con.sql("SELECT src, relation FROM labeled_mentions()").fetchall())
    assert got == [("p1", "reuse"), ("p2", "deposit"), ("p3", "deposit")]
