from decimal import ROUND_HALF_UP, Decimal

import numpy as np

from generator.fees import fee_and_tax
from generator.world import build_world, load_params

P = load_params()
Q = Decimal(1)


def ref(p, method, amount, day):
    """Independent Decimal reference: plan in force on the IST date, half up."""
    pct, fx = p["fee_plans"]["A"][method]
    if method in p["fee_plans"]["B"] and day >= np.datetime64(p["card_plan_b_from"], "D"):
        pct, fx = p["fee_plans"]["B"][method]
    fee = (Decimal(int(amount)) * Decimal(str(pct)) / 100).quantize(Q, ROUND_HALF_UP) + fx
    tax = (fee * Decimal(str(p["tax_pct_on_fee"])) / 100).quantize(Q, ROUND_HALF_UP)
    return int(fee), int(tax)


def run(p, method, amount, day):
    f, t = fee_and_tax(p, np.array(method, dtype=object),
                       np.array(amount, dtype=np.int64),
                       np.array(day, dtype="datetime64[D]"))
    return f.tolist(), t.tolist()


def test_matches_decimal_reference_on_world():
    p = dict(P, orders_total=20000)
    _, pay = build_world(p)
    cap = pay[pay["status"] == "captured"]
    method = cap["method"].to_numpy(dtype=object)
    amount = cap["amount_paise"].to_numpy()
    day = cap["attempted_at_ist"].to_numpy().astype("datetime64[D]")
    fee, tax = fee_and_tax(p, method, amount, day)
    assert fee.dtype == np.int64 and tax.dtype == np.int64
    expected = [ref(p, m, a, d) for m, a, d in zip(method, amount, day)]
    assert list(zip(fee.tolist(), tax.tolist())) == expected
    after = day >= np.datetime64(p["card_plan_b_from"], "D")
    assert (method == "card")[after].any() and (method == "card")[~after].any()


def test_plan_b_boundary_changes_card_only():
    amt = [100000] * 4
    meth = ["card", "card", "upi", "upi"]
    day = ["2025-06-30", "2025-07-01", "2025-06-30", "2025-07-01"]
    f, t = run(P, meth, amt, day)
    assert f[1] > f[0] and f[2] == f[3]
    for i in range(4):
        assert (f[i], t[i]) == ref(P, meth[i], amt[i], np.datetime64(day[i], "D"))


def test_half_up_exact_half():
    pct, fx = P["fee_plans"]["A"]["upi"]
    assert fx == 0
    assert Decimal(250) * Decimal(str(pct)) / 100 == Decimal("0.5")  # true half case
    f, _ = run(P, ["upi"], [250], ["2025-03-01"])
    assert f == [1]  # half rounds up, not to even


def test_non_negative_and_monotone_in_amount():
    amts = np.arange(5000, 400000, 777)
    for m in P["method_mix"]:
        for d in ("2025-03-01", "2025-09-01"):
            f, t = fee_and_tax(P, np.array([m] * len(amts), dtype=object), amts,
                               np.array([d] * len(amts), dtype="datetime64[D]"))
            assert (f >= 0).all() and (t >= 0).all() and (np.diff(f) >= 0).all()
