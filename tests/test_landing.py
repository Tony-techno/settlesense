import json
from pathlib import Path

import pandas as pd
import pytest

from generator.landing import sha256_file
from generator.ledger import COLS
from generator.run import run
from generator.world import ROOT

N = 3000
REQ = {"event_id", "delivery_id", "delivery_attempt", "event_type",
       "created_at", "received_at", "payload"}


@pytest.fixture(scope="module")
def r(tmp_path_factory):
    base = tmp_path_factory.mktemp("gen")
    counts = run(base / "land", base / "truth", orders_total=N)
    return base, counts


def records(base):
    for f in sorted((base / "land").glob("gateway_events_*.jsonl")):
        for ln in f.read_text().splitlines():
            yield f.name, json.loads(ln)


def test_manifest_matches_files(r):
    base, counts = r
    m = json.loads((base / "land" / "manifest.json").read_text())
    assert m["synthetic"] is True and m["orders_total"] == N
    total = 0
    for f in m["sources"]["gateway"]["files"]:
        path = base / "land" / f["name"]
        assert sha256_file(path) == f["sha256"]
        assert len(path.read_text().splitlines()) == f["rows"]
        total += f["rows"]
    assert total == m["sources"]["gateway"]["rows"] == counts["deliveries"]
    assert m["params_sha256"] == sha256_file(ROOT / "generator" / "params.yaml")


def test_records_follow_the_contract(r):
    base, _ = r
    seen = 0
    for name, rec in records(base):
        seen += 1
        assert set(rec) == REQ
        assert rec["created_at"].endswith("Z") and rec["received_at"].endswith("Z")
        assert rec["received_at"] >= rec["created_at"]  # ISO strings sort by time
        assert name == "gateway_events_" + rec["received_at"][:10].replace("-", "") + ".jsonl"
        pay = rec["payload"]["payment"]
        assert isinstance(pay["amount"], int) and pay["currency"] == "INR"
        assert ("fee" in pay) == (rec["event_type"] == "payment.captured")
        assert ("tax" in pay) == ("fee" in pay)
        assert pay["status"] == rec["event_type"].split(".")[1]
    assert seen > 0


def test_no_truth_in_landing(r):
    base, _ = r
    files = list((base / "land").iterdir())
    assert all(f.name.startswith(("gateway_events_", "ledger_orders_")) or f.name == "manifest.json"
               for f in files)
    blob = b"".join(f.read_bytes() for f in files)
    for word in (b"planted", b"truth", b"arrives_out_of_order", b"label_problem"):
        assert word not in blob


def test_same_run_same_bytes(r, tmp_path):
    base, _ = r
    run(tmp_path / "land", tmp_path / "truth", orders_total=N)
    a = sorted((base / "land").iterdir())
    b = sorted((tmp_path / "land").iterdir())
    assert [x.name for x in a] == [x.name for x in b]
    assert all(x.read_bytes() == y.read_bytes() for x, y in zip(a, b))


def test_truth_written_outside_and_complete(r):
    base, counts = r
    t = base / "truth"
    for name in ("world_orders", "world_payments", "truth_events", "truth_flaws"):
        assert len(pd.read_parquet(t / f"{name}.parquet")) > 0
    assert len(pd.read_parquet(t / "world_orders.parquet")) == N
    assert json.loads((t / "realized_counts.json").read_text()) == counts


def test_run_refuses_unsafe_paths(tmp_path):
    with pytest.raises(SystemExit):
        run(tmp_path / "land", ROOT / "truth_inside", orders_total=100)
    assert not (ROOT / "truth_inside").exists()
    (tmp_path / "full").mkdir()
    (tmp_path / "full" / "x").write_text("x")
    with pytest.raises(SystemExit):
        run(tmp_path / "full", tmp_path / "t", orders_total=100)


def test_ledger_files(r):
    base, counts = r
    m = json.loads((base / "land" / "manifest.json").read_text())
    total = 0
    for f in m["sources"]["ledger"]["files"]:
        path = base / "land" / f["name"]
        assert sha256_file(path) == f["sha256"]
        df = pd.read_csv(path, dtype=str)
        assert list(df.columns) == COLS and len(df) == f["rows"]
        assert (df["created_at"].str[:10].str.replace("-", "") == f["name"][14:22]).all()
        total += f["rows"]
    assert total == m["sources"]["ledger"]["rows"] == counts["ledger_rows"]
