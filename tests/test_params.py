import datetime as dt
import os
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PARAMS = Path(os.environ.get("PARAMS_PATH", ROOT / "generator" / "params.yaml"))
P = yaml.safe_load(PARAMS.read_text())
SPEC = (ROOT / "docs" / "generator_spec.md").read_text()
D = dt.date.fromisoformat
START, END = D(P["history"]["start"]), D(P["history"]["end"])


def test_weights_and_mix():
    assert len(P["merchants"]) == 8
    assert abs(sum(m["weight"] for m in P["merchants"].values()) - 1) < 1e-9
    assert set(P["method_mix"]) == {"upi", "card", "netbanking", "wallet"}
    assert abs(sum(P["method_mix"].values()) - 1) < 1e-9


def test_holidays():
    hol = [D(d) for d in P["settlement"]["bank_holidays"]]
    assert len(hol) == 12 and len(set(hol)) == 12
    assert all(START <= d <= END for d in hol)
    assert all(d.weekday() != 6 for d in hol), "holiday on a Sunday"


def test_dates_in_range():
    s1 = P["s1"]
    for d in (P["card_plan_b_from"], P["settlement"]["wallet_lag_1_from"],
              P["flaws"]["F14"]["from"]):
        assert START <= D(d) <= END
    assert D(s1["start"]) <= D(s1["change_date"]) <= D(s1["end"])
    assert D(s1["start"]) > END


def test_spec_ids_match_params():
    spec_f = sorted(set(re.findall(r"^(F\d\d) ", SPEC, re.M)))
    assert spec_f == [f"F{i:02d}" for i in range(1, 17)]
    with_rate = {"F01", "F02", "F04", "F09", "F10", "F11", "F12", "F13",
                 "F14", "F15", "F16"}
    assert set(P["flaws"]) - {"min_effect_paise"} == with_rate
    assert with_rate | {"F03", "F05", "F06", "F07", "F08"} == set(spec_f)
    spec_h = sorted(set(re.findall(r"^(H\d)\. ", SPEC, re.M)))
    assert spec_h == sorted(P["heldback"])


def test_elsewhere_flaws_have_params():
    assert "rounding" in P and "card_plan_b_from" in P
    renames = [m["rename_day"] for m in P["merchants"].values() if "rename_day" in m]
    assert len(renames) == 2 and all(1 <= r <= 365 for r in renames)


def test_rates_are_probabilities():
    keys = {"rate", "late_rate", "out_of_order_rate", "partial_rate", "full_rate",
            "p_late", "p_reversed_next_batch", "share", "orphan_payment_rate",
            "orphan_order_rate"}
    vals = [x for f in P["flaws"].values() if isinstance(f, dict)
            for k, x in f.items() if k in keys]
    vals += [h["rate"] for h in P["heldback"].values()]
    assert vals
    assert all(0 < x < 1 for x in vals)


def test_references_and_minimum_effect():
    f14 = P["flaws"]["F14"]
    assert set(f14["merchants"]) <= set(P["merchants"])
    assert f14["method"] in P["method_mix"]
    assert set(P["fee_plans"]["B"]) <= set(P["fee_plans"]["A"])
    assert set(P["fee_plans"]["A"]) == set(P["method_mix"])
    assert P["flaws"]["min_effect_paise"] == 1000 and "1000 paise" in SPEC


def test_traffic_and_amount_cap():
    t = P["traffic"]
    assert len(t["weekday_weights"]) == 7 and len(t["hour_weights"]) == 24
    assert all(w > 0 for w in t["weekday_weights"] + t["hour_weights"])
    assert P["max_amount_paise"] > P["min_amount_paise"]


def test_order_outcomes():
    o = P["order_outcomes"]
    assert set(o) == {"cancelled_share", "unpaid_share", "phantom_share"}
    assert all(0 < v < 1 for v in o.values()) and sum(o.values()) < 1


def test_merchant_names_and_phantom_rate():
    assert set(P["merchant_names"]) == set(P["merchants"])
    for m, spec in P["merchant_names"].items():
        assert ("renamed" in spec) == ("rename_day" in P["merchants"][m]), m
    assert P["order_outcomes"]["phantom_share"] == P["flaws"]["F15"]["orphan_order_rate"]
