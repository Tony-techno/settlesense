"""Gateway events from the clean world, with F01 (duplicate deliveries) and
F02 (late and out-of-order). Timestamps are UTC (F06). No refund or settlement
events yet. Truth is returned separately and never put in the deliveries."""
import numpy as np
import pandas as pd

from generator.fees import fee_and_tax

IST = np.timedelta64(330, "m")  # UTC+05:30
ID_COLS = ["payment_id", "order_id", "merchant_id", "method", "amount_paise"]


def _events(p, pay):
    """One row per event, ids in created order. Fee and tax only on captured."""
    rng = np.random.default_rng([p["seed"], 1])
    day = pay["attempted_at_ist"].to_numpy().astype("datetime64[D]")
    fee, tax = fee_and_tax(p, pay["method"].to_numpy(dtype=object),
                           pay["amount_paise"].to_numpy(), day)
    cap = (pay["status"] == "captured").to_numpy()
    t_utc = pay["attempted_at_ist"].to_numpy() - IST
    t_cap = t_utc + rng.integers(1, 6, size=len(pay)).astype("timedelta64[s]")

    def frame(mask, typ, created, with_fee):
        d = pay.loc[mask, ID_COLS].reset_index(drop=True)
        d["event_type"] = typ
        d["created_at_utc"] = created[mask]
        d["fee_paise"] = fee[mask] if with_fee else 0
        d["tax_paise"] = tax[mask] if with_fee else 0
        return d

    ev = pd.concat([frame(cap, "payment.authorized", t_utc, False),
                    frame(cap, "payment.captured", t_cap, True),
                    frame(~cap, "payment.failed", t_utc, False)], ignore_index=True)
    ev = ev.sort_values(["created_at_utc", "payment_id", "event_type"], kind="stable")
    ev = ev.reset_index(drop=True)
    ev.insert(0, "event_id", [f"E{i:08d}" for i in range(1, len(ev) + 1)])
    return ev, rng


def build_events(p, pay):
    """Returns (deliveries, truth_events, truth_flaws)."""
    ev, rng = _events(p, pay)
    n = len(ev)
    f1, f2 = p["flaws"]["F01"], p["flaws"]["F02"]
    created = ev["created_at_utc"].to_numpy()
    typ = ev["event_type"].to_numpy(dtype=object)
    pid = ev["payment_id"].to_numpy(dtype=object)
    is_cap, is_auth = typ == "payment.captured", typ == "payment.authorized"

    # F02: normal delay 1-10 s; late events 60 s up to max_delay_days
    late = rng.random(n) < f2["late_rate"]
    delay = np.where(late, rng.integers(60, f2["max_delay_days"] * 86400 + 1, size=n),
                     rng.integers(1, 11, size=n))
    recv = created + delay.astype("timedelta64[s]")
    auth_pos = pd.Series(np.flatnonzero(is_auth), index=pid[is_auth])
    # On-time deliveries stay in order: a capture arrives after its authorization
    # unless one of them is late; F02 alone owns all reordering.
    cp = np.flatnonzero(is_cap)
    ap = auth_pos.loc[pid[cp]].to_numpy()
    ok = ~late[cp] & ~late[ap]
    recv[cp[ok]] = np.maximum(recv[cp[ok]], recv[ap[ok]] + np.timedelta64(1, "s"))
    # F02: some authorizations arrive just after their capture
    pick = is_cap & (rng.random(n) < f2["out_of_order_rate"])
    gap = rng.integers(1, 121, size=n)
    tgt = auth_pos.loc[pid[pick]].to_numpy()
    recv[tgt] = recv[pick] + gap[pick].astype("timedelta64[s]")
    ooo = np.zeros(n, dtype=bool)
    ooo[tgt] = True

    # F01: same event_id delivered 2 to 4 times in total
    kmin, kmax = f1["deliveries"]
    dup = rng.random(n) < f1["rate"]
    k = np.where(dup, rng.integers(kmin, kmax + 1, size=n), 1)
    retry = rng.integers(30, 3601, size=(n, kmax - 1))
    t, parts = recv.copy(), []
    for j in range(1, kmax + 1):
        if j > 1:
            t = t + retry[:, j - 2].astype("timedelta64[s]")
        m = k >= j
        parts.append(pd.DataFrame({"event_id": ev["event_id"].to_numpy()[m],
                                   "delivery_attempt": j, "received_at_utc": t[m]}))
    dl = pd.concat(parts, ignore_index=True)
    dl = dl.sort_values(["received_at_utc", "event_id", "delivery_attempt"], kind="stable")
    dl = dl.reset_index(drop=True)
    dl.insert(0, "delivery_id", [f"D{i:09d}" for i in range(1, len(dl) + 1)])
    keep = ["event_id", "event_type", "created_at_utc"] + ID_COLS + ["fee_paise", "tax_paise"]
    deliveries = dl.merge(ev[keep], on="event_id", how="left")

    # Truth: realized order comes from received times, not from the planted flags
    cap_first = pd.Series(recv[is_cap], index=pid[is_cap])
    auth_first = pd.Series(recv[is_auth], index=pid[is_auth])
    flipped = auth_first.loc[cap_first.index] > cap_first
    bad = list(flipped.index[flipped.to_numpy()])
    arrives_ooo = np.zeros(n, dtype=bool)
    arrives_ooo[auth_pos.loc[bad].to_numpy()] = True
    truth_events = pd.DataFrame({
        "event_id": ev["event_id"], "payment_id": ev["payment_id"],
        "event_type": ev["event_type"], "n_deliveries": k,
        "first_received_at_utc": recv, "planted_late": late,
        "planted_duplicate": dup, "planted_out_of_order": ooo,
        "arrives_out_of_order": arrives_ooo})
    bdate = (created + IST).astype("datetime64[D]")

    def flaw(fid, mask, outcome):
        return pd.DataFrame({"flaw_id": fid, "entity_type": "event",
                             "entity_id": ev["event_id"].to_numpy()[mask],
                             "business_date": bdate[mask], "effect_paise": 0,
                             "expected_outcome": outcome, "held_back": False})

    truth_flaws = pd.concat([flaw("F01", dup, "counted_once"),
                             flaw("F02", late | ooo, "state_by_created_at")],
                            ignore_index=True)
    return deliveries, truth_events, truth_flaws
