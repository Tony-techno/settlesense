from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from generator.ledger import COLS, build_ledger
from generator.world import build_world, content_hash, load_params

N = 20000


def in_range(k, n, prob, z=3.29):
    return abs(k - n * prob) <= z * (n * prob * (1 - prob)) ** 0.5


@pytest.fixture(scope="module")
def w():
    p = dict(load_params(), orders_total=N)
    o, pay = build_world(p)
    led, tf = build_ledger(p, o)
    return p, o, pay, led, tf


def test_columns_and_formats(w):
    p, o, pay, led, tf = w
    assert list(led.columns) == COLS and led["order_id"].is_unique
    assert led["amount"].str.fullmatch(r"\d+\.\d{2}").all()
    assert led["created_at"].str.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d").all()
    assert set(led["ledger_status"]) == {"paid", "unpaid", "cancelled"}
    assert (led["method_hint"] == led["method_hint"].str.upper()).all()


def test_values_match_world_independently(w):
    p, o, pay, led, tf = w
    m = led.merge(o, on="order_id")
    assert len(m) == len(led)
    for a, s in zip(m["amount_paise"].head(2000), m["amount"].head(2000)):
        assert s == f"{Decimal(int(a)) / 100:.2f}"
    parsed = pd.to_datetime(m["created_at"], format="%Y-%m-%d %H:%M:%S")
    assert (parsed == m["created_at_ist"]).all()
    assert (m["method_hint"] == m["method"].str.upper()).all()
    assert (m["merchant_code"] == m["merchant_id"]).all()


def test_status_follows_outcome(w):
    p, o, pay, led, tf = w
    m = led.merge(o[["order_id", "true_outcome"]], on="order_id")
    exp = m["true_outcome"].map({"paid": "paid", "phantom": "paid",
                                 "unpaid": "unpaid", "cancelled": "cancelled"})
    assert (m["ledger_status"] == exp).all()
    phantom = m[m["true_outcome"] == "phantom"]
    assert len(phantom) > 0 and (phantom["ledger_status"] == "paid").all()
    assert not set(phantom["order_id"]) & set(pay["order_id"])


def test_orphans_in_ledger_and_truth(w):
    p, o, pay, led, tf = w
    dropped = set(o["order_id"]) - set(led["order_id"])
    f = tf[(tf["flaw_id"] == "F15") & (tf["expected_outcome"] == "orphan_payment")]
    assert dropped == set(f["entity_id"]) and len(dropped) > 0
    assert (o.set_index("order_id").loc[sorted(dropped), "true_outcome"] == "paid").all()
    assert set(pay.loc[pay["status"] == "captured", "order_id"]) >= dropped
    n_paid = int((o["true_outcome"] == "paid").sum())
    assert in_range(len(dropped), n_paid, p["flaws"]["F15"]["orphan_payment_rate"])
    g = tf[(tf["flaw_id"] == "F15") & (tf["expected_outcome"] == "orphan_order")]
    assert set(g["entity_id"]) == set(o.loc[o["true_outcome"] == "phantom", "order_id"])


def test_renames_follow_the_lag(w):
    p, o, pay, led, tf = w
    start = np.datetime64(p["history"]["start"], "D")
    lag = np.timedelta64(int(p["rename"]["ledger_lag_days"]), "D")
    stale = 0
    for mid, spec in p["merchant_names"].items():
        sub = led[led["merchant_code"] == mid]
        names = sub["merchant_name"].to_numpy(dtype=object)
        d = pd.to_datetime(sub["created_at"]).dt.floor("D").to_numpy().astype("datetime64[D]")
        if "renamed" not in spec:
            assert (names == spec["name"]).all()
            continue
        eff = start + np.timedelta64(int(p["merchants"][mid]["rename_day"]), "D")
        new = d >= eff + lag
        assert (names[new] == spec["renamed"]).all() and (names[~new] == spec["name"]).all()
        stale += int(((d >= eff) & ~new).sum())
    assert stale > 0  # the lag really produces stale names
    f7 = tf[tf["flaw_id"] == "F07"]
    assert sorted(f7["entity_id"]) == sorted(m for m, s in p["merchant_names"].items() if "renamed" in s)


def test_invoice_sequence_matches_world_and_has_gaps(w):
    p, o, pay, led, tf = w
    seq = o.groupby("merchant_id").cumcount() + 1
    exp = pd.DataFrame({"order_id": o["order_id"],
                        "exp": "INV-" + o["merchant_id"] + "-" + seq.astype(str).str.zfill(6)})
    m = led.merge(exp, on="order_id")
    assert (m["invoice_no"] == m["exp"]).all() and led["invoice_no"].is_unique
    n_by_merchant = o.groupby("merchant_id").size()
    kept_by_merchant = led.groupby("merchant_code").size()
    assert (kept_by_merchant < n_by_merchant.reindex(kept_by_merchant.index)).any()


def test_ledger_deterministic(w):
    p, o, pay, led, tf = w
    led2, tf2 = build_ledger(p, o)
    assert content_hash(led) == content_hash(led2) and content_hash(tf) == content_hash(tf2)
