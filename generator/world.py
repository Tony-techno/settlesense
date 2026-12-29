"""Clean synthetic world: orders and payment attempts. No flaws planted here.
Every number comes from generator/params.yaml (assumptions, synthetic data)."""
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_params(path=None):
    path = Path(path) if path else ROOT / "generator" / "params.yaml"
    return yaml.safe_load(path.read_text())


def content_hash(df):
    h = hashlib.sha256()
    h.update(",".join(df.columns).encode())
    h.update(pd.util.hash_pandas_object(df, index=False).to_numpy().tobytes())
    return h.hexdigest()


def build_world(p):
    rng = np.random.default_rng(p["seed"])
    n = int(p["orders_total"])
    start = np.datetime64(p["history"]["start"], "D")
    end = np.datetime64(p["history"]["end"], "D")
    n_days = int((end - start).astype("int64")) + 1
    days = start + np.arange(n_days)
    dow = (days.astype("int64") + 3) % 7  # epoch day 0 was a Thursday; Monday=0
    day_w = np.array(p["traffic"]["weekday_weights"], dtype=float)[dow]
    day_idx = rng.choice(n_days, size=n, p=day_w / day_w.sum())
    hw = np.array(p["traffic"]["hour_weights"], dtype=float)
    hour = rng.choice(24, size=n, p=hw / hw.sum())
    sec = rng.integers(0, 3600, size=n)
    created = (days[day_idx].astype("datetime64[s]")
               + hour.astype("timedelta64[h]") + sec.astype("timedelta64[s]"))
    created = np.sort(created)
    mids = list(p["merchants"])
    mw = np.array([p["merchants"][m]["weight"] for m in mids])
    merchant = np.array(mids)[rng.choice(len(mids), size=n, p=mw)]
    methods = list(p["method_mix"])
    mm = np.array([p["method_mix"][m] for m in methods])
    method = np.array(methods)[rng.choice(len(methods), size=n, p=mm)]
    raw = np.exp(rng.normal(p["amount_lognormal"]["mu"],
                            p["amount_lognormal"]["sigma"], size=n))
    amount = np.clip(np.rint(raw), p["min_amount_paise"],
                     p["max_amount_paise"]).astype(np.int64)
    orders = pd.DataFrame({
        "order_id": [f"O{i:07d}" for i in range(1, n + 1)],
        "merchant_id": merchant, "method": method,
        "amount_paise": amount, "created_at_ist": created})

    oc = p["order_outcomes"]
    u = np.random.default_rng([p["seed"], 2]).random(n)
    edges = np.cumsum([oc["cancelled_share"], oc["unpaid_share"], oc["phantom_share"]])
    outcome = np.array(["cancelled", "unpaid", "phantom", "paid"])[
        np.searchsorted(edges, u, side="right")]
    orders["true_outcome"] = outcome
    paid, unpaid = outcome == "paid", outcome == "unpaid"
    failed = (rng.random(n) < p["failed_first_attempt_share"]) & paid
    t0 = created + rng.integers(5, 121, size=n).astype("timedelta64[s]")
    t_retry = t0 + rng.integers(60, 901, size=n).astype("timedelta64[s]")
    idx = np.arange(n)
    base = orders[["order_id", "merchant_id", "method", "amount_paise"]]

    def take(i, k, status, t):
        return base.iloc[i].assign(attempt_no=k, status=status, attempted_at_ist=t)

    rows = pd.concat([
        take(idx[paid & ~failed], 1, "captured", t0[paid & ~failed]),
        take(idx[failed], 1, "failed", t0[failed]),
        take(idx[failed], 2, "captured", t_retry[failed]),
        take(idx[unpaid], 1, "failed", t0[unpaid])])
    payments = rows.sort_values(["order_id", "attempt_no"], kind="stable")
    payments = payments.reset_index(drop=True)
    payments.insert(0, "payment_id", [f"P{i:07d}" for i in range(1, len(payments) + 1)])
    return orders, payments


def write_world(p, out_dir):
    orders, payments = build_world(p)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    orders.to_parquet(out / "world_orders.parquet", index=False)
    payments.to_parquet(out / "world_payments.parquet", index=False)
    return orders, payments
