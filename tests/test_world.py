import hashlib
from pathlib import Path

import numpy as np

from generator.world import build_world, content_hash, load_params, write_world

N = 20000


def params(**kw):
    p = load_params()
    p["orders_total"] = N
    p.update(kw)
    return p


def in_range(k, n, prob, z=3.29):
    return abs(k - n * prob) <= z * (n * prob * (1 - prob)) ** 0.5


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def test_same_seed_same_content():
    a, b = build_world(params()), build_world(params())
    assert content_hash(a[0]) == content_hash(b[0])
    assert content_hash(a[1]) == content_hash(b[1])


def test_other_seed_differs():
    a = build_world(params())
    b = build_world(params(seed=params()["seed"] + 1))
    assert content_hash(a[0]) != content_hash(b[0])


def test_same_seed_same_file_checksums(tmp_path):
    write_world(params(), tmp_path / "a")
    write_world(params(), tmp_path / "b")
    for name in ("world_orders.parquet", "world_payments.parquet"):
        assert sha(tmp_path / "a" / name) == sha(tmp_path / "b" / name)


def test_structure():
    p = params()
    o, pay = build_world(p)
    assert len(o) == N and o["order_id"].is_unique and pay["payment_id"].is_unique
    assert o["created_at_ist"].is_monotonic_increasing
    assert o["amount_paise"].dtype == np.int64
    assert o["amount_paise"].between(p["min_amount_paise"], p["max_amount_paise"]).all()
    day0 = np.datetime64(p["history"]["start"])
    day1 = np.datetime64(p["history"]["end"], "D") + np.timedelta64(1, "D")
    assert (o["created_at_ist"].to_numpy() >= day0).all()
    assert (o["created_at_ist"].to_numpy() < day1).all()


def test_attempts():
    o, pay = build_world(params())
    out = o.set_index("order_id")["true_outcome"]
    att = pay.groupby("order_id").size().reindex(o["order_id"], fill_value=0).to_numpy()
    cap = ((pay["status"] == "captured").groupby(pay["order_id"]).sum()
           .reindex(o["order_id"], fill_value=0).to_numpy())
    oc = out.loc[o["order_id"]].to_numpy()
    assert (att[(oc == "cancelled") | (oc == "phantom")] == 0).all()
    assert (cap[oc == "paid"] == 1).all() and (att[oc == "paid"] <= 2).all()
    assert (att[oc == "unpaid"] == 1).all() and (cap[oc == "unpaid"] == 0).all()
    m = pay.merge(o[["order_id", "created_at_ist"]], on="order_id")
    assert (m["attempted_at_ist"] > m["created_at_ist"]).all()
    pp = pay[pay["order_id"].map(out).eq("paid")]
    f = pp[pp["status"] == "failed"]
    c2 = pp[(pp["status"] == "captured") & (pp["attempt_no"] == 2)]
    assert set(f["order_id"]) == set(c2["order_id"])
    mm = f.merge(c2, on="order_id", suffixes=("_f", "_c"))
    assert (mm["attempted_at_ist_c"] > mm["attempted_at_ist_f"]).all()


def test_mix_inside_binomial_range():
    p = params()
    o, pay = build_world(p)
    for m, prob in p["method_mix"].items():
        assert in_range((o["method"] == m).sum(), N, prob), m
    for m, d in p["merchants"].items():
        assert in_range((o["merchant_id"] == m).sum(), N, d["weight"]), m
    oc = p["order_outcomes"]
    shares = {"cancelled": oc["cancelled_share"], "unpaid": oc["unpaid_share"],
              "phantom": oc["phantom_share"]}
    shares["paid"] = 1 - sum(shares.values())
    for k, prob in shares.items():
        assert in_range((o["true_outcome"] == k).sum(), N, prob), k
    paid_ids = set(o.loc[o["true_outcome"] == "paid", "order_id"])
    first_failed = pay[(pay["attempt_no"] == 1) & (pay["status"] == "failed")
                       & pay["order_id"].isin(paid_ids)]
    assert in_range(len(first_failed), len(paid_ids), p["failed_first_attempt_share"])
    hw = np.array(p["traffic"]["hour_weights"], dtype=float)
    night = (o["created_at_ist"].dt.hour < 5).sum()
    assert in_range(night, N, hw[:5].sum() / hw.sum())
