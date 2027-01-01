"""Evaluate the reuse classifier (#136) against every ground truth we have; print markdown.

Inputs: the latest `reuse_classifier` staging run (predictions), the latest graph build
(GRAPH_OUT_DIR: deposit records, 4DN links, portal lists, heuristic-v1 labels), the hand labels
in experiments/reuse/classifier_sample_labels.tsv (217 stratified pairs) and
mention_sample_labels.tsv (the 45 of cfde-dataset-inventory.md).

    GRAPH_OUT_DIR=... uv run python experiments/reuse/classifier_eval.py > /tmp/eval.md
"""

from __future__ import annotations

import csv
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from cfde_atlas_etl import graph_build, staging

HERE = Path(__file__).parent
LABELS = [
    "deposit",
    "reuse_analysis",
    "reuse_methods",
    "reuse_background",
    "mention_only",
    "unclear",
]
REUSE = {"reuse_analysis", "reuse_methods", "reuse_background"}
# Thresholds the graph build applies (sql/graph_build/edges/mentions.sql): a coarse relation
# only when its summed probability clears COARSE_T; attribution "yes" at ATTR_T.
COARSE_T = 0.6
ATTR_T = 0.5


def coarse(label: str) -> str:
    return "reuse" if label in REUSE else "deposit" if label == "deposit" else "not_used"


def coarse_pred(p: dict) -> tuple[str, float]:
    probs = p["use_type_probabilities"]
    c = {
        "deposit": probs.get("deposit", 0.0),
        "reuse": sum(probs.get(k, 0.0) for k in REUSE),
        "not_used": probs.get("mention_only", 0.0) + probs.get("unclear", 0.0),
    }
    best = max(c, key=lambda k: c[k])
    return best, c[best]


def prf(pairs: list[tuple[str, str]], labels: list[str]) -> list[list]:
    rows = []
    for lab in labels:
        tp = sum(g == lab and p == lab for g, p in pairs)
        fp = sum(g != lab and p == lab for g, p in pairs)
        fn = sum(g == lab and p != lab for g, p in pairs)
        pr = tp / (tp + fp) if tp + fp else float("nan")
        rc = tp / (tp + fn) if tp + fn else float("nan")
        f1 = 2 * pr * rc / (pr + rc) if pr + rc else float("nan")
        rows.append([lab, tp + fn, tp + fp, f"{pr:.2f}", f"{rc:.2f}", f"{f1:.2f}"])
    return rows


def table(head: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(x) for x in r) + " |" for r in rows]
    return "\n".join(out)


def main() -> None:
    run = staging.latest("reuse_classifier")
    with gzip.open(run / "predictions.ndjson.gz", "rt") as f:
        preds = {(r["src"], r["dst"]): r for r in map(json.loads, f)}
    meta = json.loads((run / "manifest.json").read_text())["meta"]
    g = graph_build.out_root() / "latest"
    con = duckdb.connect()
    print(
        f"Run {run.name}: {meta['pairs']:,} pairs, {meta['total_input_tokens']:,} input tokens, "
        f"${meta.get('total_cost_usd')} at list price; model {meta['model']} ({meta['method']}).\n"
    )

    # --- predicted label distribution
    dist = Counter((r["kind"], r["use_type"]) for r in preds.values())
    print("## Predictions\n")
    print(
        table(
            ["label", "dataset pairs", "program pairs"],
            [[lab, f"{dist[('dataset', lab)]:,}", f"{dist[('program', lab)]:,}"] for lab in LABELS],
        )
    )

    # --- hand-labeled sample
    lab = list(csv.DictReader(open(HERE / "classifier_sample_labels.tsv"), delimiter="\t"))
    n_lab = len(lab)
    lab = [r for r in lab if (r["src"], r["dst"]) in preds]  # pairs the graph no longer has
    if len(lab) < n_lab:
        print(f"{n_lab - len(lab)} of {n_lab} hand-labeled pairs are no longer classified.\n")
    pairs = [(r["use_type"], preds[(r["src"], r["dst"])]["use_type"]) for r in lab]
    acc = sum(a == b for a, b in pairs) / len(pairs)
    print(
        f"\n## Hand-labeled sample (n = {len(lab)}): use type\n\nExact-label accuracy {acc:.2f}.\n"
    )
    print(table(["label", "gold", "predicted", "precision", "recall", "F1"], prf(pairs, LABELS)))
    cm = Counter(pairs)
    print("\nConfusion (rows gold, columns predicted):\n")
    print(
        table(
            ["gold \\ predicted", *LABELS], [[g_, *[cm[(g_, p)] for p in LABELS]] for g_ in LABELS]
        )
    )
    cpairs = [(coarse(r["use_type"]), coarse_pred(preds[(r["src"], r["dst"])])[0]) for r in lab]
    print(
        f"\nCoarse classes (deposit / reuse = any reuse_* / not_used = mention_only + unclear), "
        f"accuracy {sum(a == b for a, b in cpairs) / len(cpairs):.2f}:\n"
    )
    print(
        table(
            ["class", "gold", "predicted", "precision", "recall", "F1"],
            prf(cpairs, ["deposit", "reuse", "not_used"]),
        )
    )
    # thresholded: below COARSE_T the relation is 'unclear' (abstain)
    kept = [(coarse(r["use_type"]), *coarse_pred(preds[(r["src"], r["dst"])])) for r in lab]
    above = [(gl, p) for gl, p, pr in kept if pr >= COARSE_T]
    print(
        f"\nAt the threshold (summed probability >= {COARSE_T}): {len(above)} of {len(kept)} "
        f"pairs get a relation, accuracy {sum(a == b for a, b in above) / len(above):.2f}:\n"
    )
    print(
        table(
            ["class", "gold", "predicted", "precision", "recall", "F1"],
            prf(above, ["deposit", "reuse", "not_used"]),
        )
    )

    # per program (coarse)
    by = defaultdict(list)
    for r in lab:
        kind, prog, _ = r["stratum"].split("/")
        by[(kind, prog)].append(
            (coarse(r["use_type"]), coarse_pred(preds[(r["src"], r["dst"])])[0])
        )
    print("\nPer stratum (coarse-class accuracy; kind/program):\n")
    print(
        table(
            ["kind", "program", "n", "correct", "accuracy"],
            [
                [
                    k,
                    p,
                    len(v),
                    sum(a == b for a, b in v),
                    f"{sum(a == b for a, b in v) / len(v):.2f}",
                ]
                for (k, p), v in sorted(by.items())
            ],
        )
    )

    # calibration: top-label probability vs correctness, and coarse
    def calib(items: list[tuple[float, bool]]) -> list[list]:
        bins = [(0, 0.5), (0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.01)]
        out = []
        for lo, hi in bins:
            b = [ok for p, ok in items if lo <= p < hi]
            mean = sum(p for p, _ in items if lo <= p < hi) / len(b) if b else float("nan")
            out.append(
                [
                    f"{lo:.1f}–{min(hi, 1):.1f}",
                    len(b),
                    f"{mean:.2f}",
                    f"{sum(b) / len(b):.2f}" if b else "—",
                ]
            )
        return out

    top = [
        (
            preds[(r["src"], r["dst"])]["use_type_probability"],
            preds[(r["src"], r["dst"])]["use_type"] == r["use_type"],
        )
        for r in lab
    ]
    co = [
        (
            coarse_pred(preds[(r["src"], r["dst"])])[1],
            coarse_pred(preds[(r["src"], r["dst"])])[0] == coarse(r["use_type"]),
        )
        for r in lab
    ]
    print("\nCalibration, exact label (probability of the chosen label):\n")
    print(table(["probability", "n", "mean p", "accuracy"], calib(top)))
    print("\nCalibration, coarse class (summed probability):\n")
    print(table(["probability", "n", "mean p", "accuracy"], calib(co)))

    # attribution
    att = [
        (r["attribution"], preds[(r["src"], r["dst"])]["attribution_probability"])
        for r in lab
        if r["attribution"]
    ]
    print(f"\n## Attribution (hand-labeled, n = {len(att)} repository-route dataset pairs)\n")
    rows = []
    for gold in ("yes", "unsure", "no"):
        ps = sorted(p for g_, p in att if g_ == gold)
        rows.append(
            [
                gold,
                len(ps),
                f"{min(ps):.2f}",
                f"{ps[len(ps) // 2]:.2f}",
                f"{max(ps):.2f}",
                sum(p >= ATTR_T for p in ps),
            ]
        )
    print(table(["gold", "n", "min p", "median p", "max p", f"p >= {ATTR_T}"], rows))
    sure = [(g_ == "yes", p >= ATTR_T) for g_, p in att if g_ != "unsure"]
    tp = sum(a and b for a, b in sure)
    fp = sum(b and not a for a, b in sure)
    fn = sum(a and not b for a, b in sure)
    print(
        f"\nyes vs no at p >= {ATTR_T}: precision {tp / (tp + fp):.2f}, recall {tp / (tp + fn):.2f} "
        f"(unsure excluded)."
    )

    # --- the 45-sample (cfde-dataset-inventory.md)
    old = list(csv.DictReader(open(HERE / "mention_sample_labels.tsv"), delimiter="\t"))
    m45 = {
        "secondary_analysis": "reuse",
        "methods_benchmark": "reuse",
        "background_mention": "reuse",
        "deposit_statement": "deposit",
    }
    pmid = dict(
        con.sql(
            f"SELECT pmcid, pmid::VARCHAR FROM "
            f"'{staging.latest('pmc_fulltext_mentions')}/papers.parquet'"
        ).fetchall()
    )
    by_acc = defaultdict(list)
    for (src, dst), p in preds.items():
        by_acc[dst.split(":")[-1]].append(p)
    hit = []
    for r in old:
        if r["label"] not in m45:
            continue
        ids = {
            f"epmc:PMC:{r['pmcid']}",
            f"epmc:PMC:{r['pmcid'].removeprefix('PMC')}",
            f"pmid:{pmid.get(r['pmcid'])}",
        }
        cands = [p for p in by_acc.get(r["accession"], []) if p["src"] in ids]
        if cands:
            hit.append((r, cands[0]))
    if hit:
        ok = sum(m45[r["label"]] == coarse_pred(p)[0] for r, p in hit)
        ao = [
            (r["seed_is_program_data"], p["attribution_probability"])
            for r, p in hit
            if p["attribution_probability"] is not None
        ]
        print(
            f"\n## The 45-sample\n\n{len(hit)} of the 32 labeled pairs with text are among the "
            f"classified pairs; coarse class agrees on "
            f"{ok}. Attribution where asked: " + ", ".join(f"{g_} {p:.2f}" for g_, p in ao) + "."
        )

    # --- deposit records and curated lists
    con.execute(f"CREATE VIEW m AS SELECT * FROM '{g}/edges/mentions.parquet'")
    con.execute(f"CREATE VIEW u AS SELECT * FROM '{g}/edges/uses.parquet'")
    gold = con.sql("""
        SELECT src, dst, primary_knowledge_source AS pks, relation FROM m
        WHERE knowledge_level = 'knowledge_assertion' AND relation IN ('deposit', 'reuse')
    """).fetchall()
    rows = []
    by_src = defaultdict(list)
    for src, dst, pks, rel in gold:
        p = preds.get((src, dst))
        if p:
            by_src[(pks, rel)].append(coarse_pred(p)[0])
    for (pks, rel), v in sorted(by_src.items()):
        c = Counter(v)
        rows.append(
            [pks, rel, len(v), c["deposit"], c["reuse"], c["not_used"], f"{c[rel] / len(v):.2f}"]
        )
    print("\n## Deposit records and DCC reuse links (pairs that also have mention text)\n")
    print(
        table(
            [
                "source",
                "gold relation",
                "pairs",
                "predicted deposit",
                "predicted reuse",
                "predicted not_used",
                "recall",
            ],
            rows,
        )
    )

    lists = con.sql("""
        SELECT src, dst, primary_knowledge_source AS pks, coalesce(consortium, false) AS consortium FROM u
    """).fetchall()
    rows = []
    agg = defaultdict(list)
    for src, dst, pks, cons in lists:
        p = preds.get((src, dst))
        if p:
            agg[(pks, cons)].append(coarse_pred(p)[0])
    for (pks, cons), v in sorted(agg.items()):
        c = Counter(v)
        rows.append(
            [
                pks,
                cons,
                len(v),
                c["reuse"],
                c["deposit"],
                c["not_used"],
                f"{c['reuse'] / len(v):.2f}",
                f"{(c['reuse'] + c['deposit']) / len(v):.2f}",
            ]
        )
    print(
        "\n## Portal-curated lists (paper → program pairs that also have full-text program names)\n"
    )
    print(
        table(
            [
                "list",
                "consortium",
                "pairs",
                "predicted reuse",
                "predicted deposit",
                "predicted not_used",
                "reuse recall",
                "reuse or deposit",
            ],
            rows,
        )
    )

    # --- heuristic-v1 comparison
    h = con.sql("""SELECT src, dst, relation FROM m WHERE method = 'heuristic-v1'""").fetchall()
    hmap = {
        "deposit": "deposit",
        "reuse": "reuse",
        "mixed": "reuse",
        "reference": "not_used",
        "unclear": "not_used",
    }
    heur = {(s, d): hmap[r] for s, d, r in h}
    both = [r for r in lab if (r["src"], r["dst"]) in heur]
    hv = [(coarse(r["use_type"]), heur[(r["src"], r["dst"])]) for r in both]
    cv = [(coarse(r["use_type"]), coarse_pred(preds[(r["src"], r["dst"])])[0]) for r in both]
    print(
        f"\n## Against heuristic-v1\n\nHand-labeled pairs that also have a heuristic label: "
        f"{len(both)}. Coarse accuracy: heuristic-v1 {sum(a == b for a, b in hv) / len(hv):.2f}, "
        f"{meta['method']} {sum(a == b for a, b in cv) / len(cv):.2f}.\n"
    )
    print(
        table(
            ["class", "gold", "heuristic predicted", "heuristic P", "heuristic R", "heuristic F1"],
            prf(hv, ["deposit", "reuse", "not_used"]),
        )
    )
    print()
    print(
        table(
            ["class", "gold", "classifier predicted", "P", "R", "F1"],
            prf(cv, ["deposit", "reuse", "not_used"]),
        )
    )
    rows = []
    for (pks, rel), _ in sorted(by_src.items()):
        ps = [(s, d) for s, d, p_, r_ in gold if p_ == pks and r_ == rel and (s, d) in heur]
        if ps:
            rows.append(
                [
                    pks,
                    rel,
                    len(ps),
                    sum(heur[x] == rel for x in ps),
                    sum(coarse_pred(preds[x])[0] == rel for x in ps if x in preds),
                ]
            )
    print("\nDeposit records and DCC links with a heuristic-v1 label too:\n")
    print(
        table(
            [
                "source",
                "gold relation",
                "pairs",
                "heuristic-v1 correct",
                f"{meta['method']} correct",
            ],
            rows,
        )
    )


if __name__ == "__main__":
    main()
