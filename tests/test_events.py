import numpy as np
import pandas as pd
import pytest

from generator.events import build_events
from generator.fees import fee_and_tax
from generator.world import build_world, content_hash, load_params

N = 20000


def in_range(k, n, prob, z=3.29):
    return abs(k - n * prob) <= z * (n * prob * (1 - prob)) ** 0.5


@pytest.fixture(scope="module")
def w():
    p = dict(load_params(), orders_total=N)
    _, pay = build_world(p)
    d, te, tf = build_events(p, pay)
    return p, pay, d, te, tf


def test_deterministic(w):
    p, pay, d, te, tf = w
    d2, te2, tf2 = build_events(p, pay)
    for a, b in ((d, d2), (te, te2), (tf, tf2)):
        assert content_hash(a) == content_hash(b)


def test_event_counts_by_type(w):
    p, pay, d, te, tf = w
    vc = te["event_type"].value_counts()
    n_cap = int((pay["status"] == "captured").sum())
    n_failed = int((pay["status"] == "failed").sum())
    assert vc["payment.authorized"] == n_cap and vc["payment.captured"] == n_cap
    assert vc["payment.failed"] == n_failed and len(te) == 2 * n_cap + n_failed


def test_deliveries_match_truth(w):
    p, pay, d, te, tf = w
    assert d["delivery_id"].is_unique and te["event_id"].is_unique
    per = d.groupby("event_id").size()
    assert (per.loc[te["event_id"]].to_numpy() == te["n_deliveries"].to_numpy()).all()
    assert te["n_deliveries"].between(1, 4).all()
    assert (te.loc[te["planted_duplicate"], "n_deliveries"] >= 2).all()
    assert (te.loc[~te["planted_duplicate"], "n_deliveries"] == 1).all()
    assert len(d) == te["n_deliveries"].sum()


def test_duplicates_carry_identical_payload(w):
    d = w[2]
    cols = ["event_type", "created_at_utc", "payment_id", "order_id", "merchant_id",
            "method", "amount_paise", "fee_paise", "tax_paise"]
    assert (d.groupby("event_id")[cols].nunique() == 1).all().all()


def test_captured_money_counted_once(w):
    p, pay, d, te, tf = w
    cap = d[d["event_type"] == "payment.captured"]
    once = cap.drop_duplicates("event_id")["amount_paise"].sum()
    truth = pay.loc[pay["status"] == "captured", "amount_paise"].sum()
    assert once == truth and cap["amount_paise"].sum() > truth


def test_planted_rates_inside_binomial_range(w):
    p, pay, d, te, tf = w
    n = len(te)
    f1, f2 = p["flaws"]["F01"], p["flaws"]["F02"]
    assert in_range(te["planted_duplicate"].sum(), n, f1["rate"])
    assert in_range(te["planted_late"].sum(), n, f2["late_rate"])
    n_cap = int((pay["status"] == "captured").sum())
    assert in_range(te["planted_out_of_order"].sum(), n_cap, f2["out_of_order_rate"])
    assert set(te.loc[te["planted_duplicate"], "n_deliveries"].unique()) == {2, 3, 4}
    assert (tf["flaw_id"] == "F01").sum() == te["planted_duplicate"].sum()
    assert (tf["flaw_id"] == "F02").sum() == (
        te["planted_late"] | te["planted_out_of_order"]).sum()


def test_receive_delays(w):
    p, pay, d, te, tf = w
    d1 = d[d["delivery_attempt"] == 1]
    m = d1.merge(te[["event_id", "planted_late", "planted_out_of_order"]], on="event_id")
    sec = (m["received_at_utc"] - m["created_at_utc"]).dt.total_seconds().to_numpy()
    late, ooo = m["planted_late"].to_numpy(), m["planted_out_of_order"].to_numpy()
    assert sec.min() >= 1
    assert (sec[~late & ~ooo] <= 10).all()
    assert (sec[late & ~ooo] >= 60).all()
    # 3 days late, plus up to 5 s capture offset and up to 120 s reordering gap
    assert sec.max() <= p["flaws"]["F02"]["max_delay_days"] * 86400 + 5 + 120


def test_realized_reordering_includes_planted(w):
    te = w[3]
    assert te["arrives_out_of_order"].sum() >= te["planted_out_of_order"].sum()
    assert te.loc[te["planted_out_of_order"], "arrives_out_of_order"].all()
    assert not te.loc[te["event_type"] != "payment.authorized", "arrives_out_of_order"].any()


def test_event_fees_match_fee_function(w):
    p, pay, d, te, tf = w
    cap = pay[pay["status"] == "captured"]
    f, t = fee_and_tax(p, cap["method"].to_numpy(dtype=object),
                       cap["amount_paise"].to_numpy(),
                       cap["attempted_at_ist"].to_numpy().astype("datetime64[D]"))
    exp = pd.DataFrame({"payment_id": cap["payment_id"].to_numpy(), "fee": f, "tax": t})
    ev = d[d["event_type"] == "payment.captured"].drop_duplicates("event_id")
    ev = ev.merge(exp, on="payment_id")
    assert len(ev) == len(cap)
    assert (ev["fee_paise"] == ev["fee"]).all() and (ev["tax_paise"] == ev["tax"]).all()
    other = d[d["event_type"] != "payment.captured"]
    assert (other["fee_paise"] == 0).all() and (other["tax_paise"] == 0).all()


def test_utc_dates_differ_from_ist_exactly_before_0530(w):
    d = w[2].drop_duplicates("event_id")
    utc = d["created_at_utc"]
    ist = utc + pd.Timedelta(minutes=330)
    mismatch = ist.dt.normalize() != utc.dt.normalize()
    early = (ist - ist.dt.normalize()) < pd.Timedelta(minutes=330)
    assert mismatch.any() and mismatch.equals(early)


def test_reordering_only_from_planted_causes(w):
    te = w[3]
    a = te[te["event_type"] == "payment.authorized"]
    unexplained = a["arrives_out_of_order"] & ~a["planted_out_of_order"] & ~a["planted_late"]
    assert not unexplained.any()
