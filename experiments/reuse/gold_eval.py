"""Score the reuse classifier on gold-v1 (#144) and report labeler agreement; print markdown.

gold_v1_labels.tsv (gold_sample.py) has two blind AI labels per pair from different vendors and
the settled `use_type`. The random frame estimates precision and recall for all program pairs; the
general frame is spread evenly over programs and labels, so it over-represents rare, hard cases;
the funded frame (CFDE-funded papers labeled reuse or deposit) gives precision only.

    uv run python experiments/reuse/gold_eval.py
"""

from __future__ import annotations

import csv
import gzip
import json
from collections import Counter
from pathlib import Path

from classifier_eval import COARSE_T, coarse, coarse_pred, table

from cfde_atlas_etl import staging

HERE = Path(__file__).parent
CLASSES = ["reuse", "deposit", "not_used"]


def kappa(pairs: list[tuple[str, str]]) -> tuple[float, float]:
    n = len(pairs)
    agree = sum(a == b for a, b in pairs) / n
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    chance = sum(left[k] * right[k] for k in left) / n**2
    return agree, (agree - chance) / (1 - chance) if chance < 1 else 1.0


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p, d = k / n, 1 + z * z / n
    mid, half = p + z * z / (2 * n), z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5
    return (mid - half) / d, (mid + half) / d


def share(hits: list[bool]) -> str:
    """k/n = share (Wilson 95% interval)."""
    if not hits:
        return "—"
    lo, hi = wilson(sum(hits), len(hits))
    return f"{sum(hits)}/{len(hits)} = {sum(hits) / len(hits):.2f} ({lo:.2f}–{hi:.2f})"


def read(name: str) -> list[dict]:
    with open(HERE / name) as f:
        return list(csv.DictReader(f, delimiter="\t"))


def main() -> None:
    run = staging.latest("reuse_classifier")
    with gzip.open(run / "predictions.ndjson.gz", "rt") as f:
        preds = {(r["src"], r["dst"]): r for r in map(json.loads, f)}
    gold = read("gold_v1_labels.tsv")
    stale = 0
    for r in gold:
        p = preds.get((r["src"], r["dst"]))
        stale += p is None or p["input_sha"] != r["input_sha"]
        label, prob = coarse_pred(p) if p else ("unclear", 0.0)
        r["pred"] = label if prob >= COARSE_T else "unclear"
        r["gold"] = coarse(r["use_type"])
    print(f"Predictions {run.name}; {stale} of {len(gold)} pairs changed since labeling.\n")

    print("### Agreement between the two blind labelers\n")
    old = {r["i"]: r for r in read("classifier_sample_labels.tsv")}
    second = read("classifier_sample_labels_gpt.tsv")
    sets = [
        ("gold-v1", [(r["label_opus"], r["label_gpt"]) for r in gold]),
        ("classifier sample", [(old[r["i"]]["use_type"], r["use_type"]) for r in second]),
    ]
    rows = []
    for name, pairs in sets:
        for level, ps in [
            ("six labels", pairs),
            ("coarse", [(coarse(a), coarse(b)) for a, b in pairs]),
        ]:
            a, k = kappa(ps)
            rows.append([name, level, len(ps), f"{a:.2f}", f"{k:.2f}"])
    att = [
        (old[r["i"]]["attribution"], r["attribution"])
        for r in second
        if r["attribution"] and old[r["i"]]["attribution"]
    ]
    a, k = kappa(att)
    rows.append(
        ["classifier sample", "attribution (yes/no/unsure)", len(att), f"{a:.2f}", f"{k:.2f}"]
    )
    print(table(["set", "level", "n", "agreement", "kappa"], rows))

    print("\n### Random frame: all program pairs\n")
    rnd = [r for r in gold if r["frame"] == "random"]
    out = []
    for c in CLASSES:
        said = [r["gold"] == c for r in rnd if r["pred"] == c]
        true = [r["pred"] == c for r in rnd if r["gold"] == c]
        out.append([c, share(said), share(true)])
    print(table(["class", "precision", "recall"], out))
    for frame in ("random", "general"):
        print(f"\nClassifier relation (rows) by gold class, {frame} frame:\n")
        cm = Counter((r["pred"], r["gold"]) for r in gold if r["frame"] == frame)
        print(
            table(
                ["classifier", *CLASSES],
                [[p, *[cm[(p, g)] for g in CLASSES]] for p in [*CLASSES, "unclear"]],
            )
        )
    print("\n### CFDE-funded papers, both frames: precision\n")
    out = []
    for grp in ("R03", "awardee"):
        for c in ("reuse", "deposit"):
            hits = [r["gold"] == c for r in gold if r["group"] == grp and r["pred"] == c]
            if hits:
                out.append([grp, c, share(hits)])
    print(table(["group", "classifier says", "precision"], out))
    print("\n### Classifier errors at the threshold\n")
    for r in gold:
        if r["pred"] not in ("unclear", r["gold"]):
            print(
                f"- {r['src']} → {r['dst']}: said {r['pred']}, gold {r['use_type']} ({r['reason']})"
            )


if __name__ == "__main__":
    main()
