import gzip
import json

import duckdb
import pytest

from cfde_atlas_etl.staging import latest, stage


def test_stage_writes_manifest_and_moves_latest(tmp_path):
    with stage("demo", meta={"endpoint": "x"}, root=tmp_path) as run:
        run.write_ndjson("recs", [{"a": 1}, {"a": 2}])
        run.write_parquet("tab", duckdb.connect(), "SELECT 1 AS x UNION ALL SELECT 2")
    d = latest("demo", root=tmp_path)
    assert d == run.path
    m = json.loads((d / "manifest.json").read_text())
    assert m["files"]["recs.ndjson.gz"]["rows"] == 2
    assert m["files"]["tab.parquet"]["rows"] == 2
    assert m["meta"] == {"endpoint": "x"}
    with gzip.open(d / "recs.ndjson.gz", "rt") as f:
        assert [json.loads(line) for line in f] == [{"a": 1}, {"a": 2}]


def test_failed_run_does_not_move_latest(tmp_path):
    with pytest.raises(RuntimeError), stage("demo", root=tmp_path) as run:
        run.write_ndjson("recs", [{"a": 1}])
        raise RuntimeError("boom")
    with pytest.raises(FileNotFoundError):
        latest("demo", root=tmp_path)
