"""Draw the gold-v1 sample (#144): (paper, program) pairs to label blind.

Three frames, none overlapping classifier_sample_labels.tsv:

    general   100 pairs, by the classifier's relation (reuse 35, deposit 25, reference 20,
              unclear 20), spread evenly over programs: a stress test, not an estimate
    funded    up to 40 pairs of CFDE-funded papers (R03, other awardee) labeled reuse or deposit
    random    80 pairs drawn at random from the rest: the estimate for all program pairs

Writes two files to OUT: `key.tsv` (strata; don't open before labeling) and
`blind.jsonl` (idx and the model's own `state`, shuffled). The state has paper text, so neither
OUT file belongs in the public repo; the labels (gold_v1_labels.tsv) do.

    uv run python experiments/reuse/gold_sample.py OUT
"""

from __future__ import annotations

import csv
import gzip
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

import duckdb
from classifier_eval import COARSE_T, coarse_pred

from cfde_atlas_etl import graph_build, staging
from cfde_atlas_etl.cfde_programs import load_registry
from cfde_atlas_etl.config import get_settings
from cfde_atlas_etl.flows.reuse_classifier import input_sha, load_units, request

HERE = Path(__file__).parent
SEED = 144
QUOTA = {"reuse": 35, "deposit": 25, "not_used": 20, "unclear": 20}
FUNDED = 40
RANDOM = 80


def relation(p: dict) -> str:
    label, prob = coarse_pred(p)
    return label if prob >= COARSE_T else "unclear"


def spread(rows: list[dict], n: int, rng: random.Random) -> list[dict]:
    """n rows, round-robin over programs."""
    by = defaultdict(list)
    for r in rows:
        by[r["program"]].append(r)
    for v in by.values():
        rng.shuffle(v)
    out: list[dict] = []
    progs = sorted(by)
    rng.shuffle(progs)
    taken = defaultdict(int)
    while len(out) < n and any(taken[p] < len(by[p]) for p in progs):
        for p in progs:
            if taken[p] < len(by[p]) and len(out) < n:
                out.append(by[p][taken[p]])
                taken[p] += 1
    return out


def main(out: Path) -> None:
    rng = random.Random(SEED)
    g = graph_build.out_root() / "latest"
    with gzip.open(staging.latest("reuse_classifier") / "predictions.ndjson.gz", "rt") as f:
        preds = [r for r in map(json.loads, f) if r["kind"] == "program"]
    with open(HERE / "classifier_sample_labels.tsv") as f:
        old = {(r["src"], r["dst"]) for r in csv.DictReader(f, delimiter="\t")}
    group = dict(
        duckdb.sql(f"""
        SELECT p.node_id, CASE WHEN r.src IS NOT NULL THEN 'R03' ELSE 'awardee' END
        FROM '{g}/nodes/paper.parquet' p
        LEFT JOIN (SELECT DISTINCT f.src FROM '{g}/edges/funded_by.parquet' f
                   JOIN '{g}/nodes/grant.parquet' gr ON gr.node_id = f.dst
                   WHERE gr.cfde AND gr.activity_code = 'R03') r ON r.src = p.node_id
        WHERE p.cfde_awardee OR r.src IS NOT NULL""").fetchall()
    )
    rows = [
        {
            "src": p["src"],
            "dst": p["dst"],
            "program": p["dst"],
            "stratum": relation(p),
            "group": group.get(p["src"], "independent"),
            "input_sha": p["input_sha"],
        }
        for p in sorted(preds, key=lambda p: (p["src"], p["dst"]))
        if (p["src"], p["dst"]) not in old
    ]
    sample = []
    for rel, n in QUOTA.items():
        pool = [r for r in rows if r["stratum"] == rel]
        sample += [{**r, "frame": "general"} for r in spread(pool, n, rng)]
    have = {(r["src"], r["dst"]) for r in sample}
    pool = [
        r
        for r in rows
        if r["group"] != "independent"
        and r["stratum"] in ("reuse", "deposit")
        and (r["src"], r["dst"]) not in have
    ]
    funded = rng.sample(pool, min(FUNDED, len(pool)))
    sample += [{**r, "frame": "funded"} for r in funded]
    rng.shuffle(sample)
    have = {(r["src"], r["dst"]) for r in sample}
    rest = [r for r in rows if (r["src"], r["dst"]) not in have]
    sample += [{**r, "frame": "random"} for r in rng.sample(rest, RANDOM)]

    programs = {f"resource:{p.id}": f"{p.name} ({p.full_name})" for p in load_registry().programs}
    units = {(u["src"], u["dst"]): u for u in load_units(g, get_settings().database_url)}
    out.mkdir(parents=True, exist_ok=True)
    cols = ["i", "frame", "stratum", "group", "src", "dst", "input_sha"]
    with open(out / "key.tsv", "w") as k, open(out / "blind.jsonl", "w") as b:
        w = csv.DictWriter(k, cols, delimiter="\t", extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for i, r in enumerate(sample):
            req = request(units[(r["src"], r["dst"])], programs)
            assert input_sha(req) == r["input_sha"], "graph build and predictions out of step"
            w.writerow({**r, "i": i})
            b.write(json.dumps({"i": i, **req["state"]}, ensure_ascii=False) + "\n")
    print(f"{len(sample)} pairs; funded pool {len(pool)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
