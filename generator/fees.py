"""Gateway fee and tax per payment, in integer paise (F05: half up per payment).
The plan in force on the payment's IST business date applies (F08).
The F14 overcharge is added in a later step. All rates are assumptions."""
import numpy as np


def _bp(pct):
    """Percent to basis points, as an int."""
    return int(round(pct * 100))


def fee_and_tax(p, method, amount_paise, day):
    """method: object array of str; amount_paise: int64 array; day: datetime64[D] array."""
    n = len(amount_paise)
    bp = np.zeros(n, dtype=np.int64)
    fixed = np.zeros(n, dtype=np.int64)
    for m, (pct, fx) in p["fee_plans"]["A"].items():
        k = method == m
        bp[k], fixed[k] = _bp(pct), fx
    b_from = np.datetime64(p["card_plan_b_from"], "D")
    for m, (pct, fx) in p["fee_plans"]["B"].items():
        k = (method == m) & (day >= b_from)
        bp[k], fixed[k] = _bp(pct), fx
    fee = (amount_paise * bp + 5000) // 10000 + fixed
    tax = (fee * _bp(p["tax_pct_on_fee"]) + 5000) // 10000
    return fee, tax
