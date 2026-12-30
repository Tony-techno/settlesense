"""Ledger extract (source 3): orders as the merchant's system recorded them.
Quirks: rupee decimals, IST text timestamps, upper-case method hint, merchant
name that follows a rename a week late (F07), about 0.3% of paid orders missing
(F15 orphan payment) and phantom orders marked paid (F15 orphan order)."""
import numpy as np
import pandas as pd

IST_FMT = "%Y-%m-%d %H:%M:%S"
COLS = ["order_id", "merchant_code", "merchant_name", "created_at", "amount",
        "method_hint", "ledger_status", "invoice_no"]
STATUS = {"paid": "paid", "phantom": "paid", "unpaid": "unpaid", "cancelled": "cancelled"}


def rupees(paise):
    s = pd.Series(paise)
    return (s // 100).astype(str) + "." + (s % 100).astype(str).str.zfill(2)


def build_ledger(p, orders):
    """Returns (ledger rows, truth_flaws rows for F07 and F15)."""
    rng = np.random.default_rng([p["seed"], 3])
    n = len(orders)
    mid = orders["merchant_id"].to_numpy(dtype=object)
    day = orders["created_at_ist"].to_numpy().astype("datetime64[D]")
    amt = orders["amount_paise"].to_numpy()
    start = np.datetime64(p["history"]["start"], "D")
    lag = np.timedelta64(int(p["rename"]["ledger_lag_days"]), "D")
    name = np.empty(n, dtype=object)
    renames = []
    for m, spec in p["merchant_names"].items():
        k = mid == m
        name[k] = spec["name"]
        if "renamed" in spec:
            eff = start + np.timedelta64(int(p["merchants"][m]["rename_day"]), "D")
            name[k & (day >= eff + lag)] = spec["renamed"]
            renames.append((m, eff))
    seq = orders.groupby("merchant_id").cumcount() + 1
    invoice = "INV-" + orders["merchant_id"] + "-" + seq.astype(str).str.zfill(6)
    outcome = orders["true_outcome"].to_numpy(dtype=object)
    drop = (outcome == "paid") & (rng.random(n) < p["flaws"]["F15"]["orphan_payment_rate"])
    phantom = outcome == "phantom"
    led = pd.DataFrame({
        "order_id": orders["order_id"], "merchant_code": orders["merchant_id"],
        "merchant_name": name,
        "created_at": orders["created_at_ist"].dt.strftime(IST_FMT),
        "amount": rupees(amt), "method_hint": orders["method"].str.upper(),
        "ledger_status": orders["true_outcome"].map(STATUS), "invoice_no": invoice})
    led = led[~drop].reset_index(drop=True)

    ids = orders["order_id"].to_numpy(dtype=object)

    def rows(entity, dates, effect, outcome_, fid, etype):
        return pd.DataFrame({"flaw_id": fid, "entity_type": etype, "entity_id": entity,
                             "business_date": dates, "effect_paise": effect,
                             "expected_outcome": outcome_, "held_back": False})

    tf = pd.concat([
        rows(ids[drop], day[drop], amt[drop], "orphan_payment", "F15", "order"),
        rows(ids[phantom], day[phantom], amt[phantom], "orphan_order", "F15", "order"),
        rows([m for m, _ in renames], np.array([e for _, e in renames], dtype="datetime64[D]"),
             0, "single_merchant_id", "F07", "merchant")], ignore_index=True)
    return led, tf
