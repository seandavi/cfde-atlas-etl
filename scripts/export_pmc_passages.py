"""Export PMC BioC passages for a list of PMCIDs from cdsci-lake to JSONL.

Feeds `flows.program_users --passages`: the lake holds the PMC open-access corpus, so
full text can be read without fetching it from Europe PMC one document at a time.
Runs in the cdsci-lake environment (not this package's), on onclappc02:

    cd ~/Documents/git/cdsci-lake
    CU_OPENALEX_LAKE_BACKEND=postgres uv run python \\
        ~/Documents/git/cfde-atlas-etl-95/scripts/export_pmc_passages.py \\
        pmcids.txt passages.jsonl --like gtex --like genotype-tissue

`--like` keeps only passages whose text contains one of the strings (case-insensitive):
the labeler reads sentences naming the program, so the rest of the paper is not needed.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from cdsci.lake.connect import lake_connect


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("pmcids", type=Path, help="one PMCID per line")
    p.add_argument("out", type=Path, help="JSONL output")
    p.add_argument("--like", action="append", default=[], help="keep passages containing this")
    p.add_argument("--temp-directory", default="/data/davsean/tmp")
    a = p.parse_args()

    pmcids = sorted({line.strip() for line in a.pmcids.read_text().splitlines() if line.strip()})
    con = lake_connect(read_only=True)
    con.sql(f"SET temp_directory = '{a.temp_directory}'")
    con.execute("CREATE TEMP TABLE ids (pmcid VARCHAR)")
    con.executemany("INSERT INTO ids VALUES (?)", [[x] for x in pmcids])
    where = " OR ".join("p.text ILIKE ?" for _ in a.like) or "TRUE"
    t = time.time()
    rows = con.execute(
        f"""SELECT p.pmcid, p.passage_index, p.section_type, p.text
            FROM lake.pmc.passages p JOIN ids USING (pmcid)
            WHERE p.section_type IS DISTINCT FROM 'REF' AND ({where})""",
        [f"%{s}%" for s in a.like],
    ).fetchall()
    in_lake = [
        r[0]
        for r in con.execute(
            "SELECT d.pmcid FROM lake.pmc.documents d JOIN ids USING (pmcid)"
        ).fetchall()
    ]
    with a.out.open("w") as fh:
        # One marker row per article in the lake, so an article with no matching passage
        # still counts as read (and labels "no sentence names the program").
        for pmcid in in_lake:
            fh.write(
                json.dumps(
                    {"pmcid": pmcid, "passage_index": -1, "section_type": None, "text": None}
                )
                + "\n"
            )
        for pmcid, idx, section_type, text in rows:
            fh.write(
                json.dumps(
                    {
                        "pmcid": pmcid,
                        "passage_index": idx,
                        "section_type": section_type,
                        "text": text,
                    }
                )
                + "\n"
            )
    print(
        f"{len(pmcids)} PMCIDs asked, {len(in_lake)} in the lake, "
        f"{len(rows)} passages written in {time.time() - t:.0f}s"
    )


if __name__ == "__main__":
    main()
