"""Generate all sources. Usage: python -m generator.run [--out data/landing]
[--truth DIR] [--params FILE] [--orders-total N]"""
import argparse
import json
import os
import time
from pathlib import Path

import pandas as pd

from generator.events import build_events
from generator.landing import write_gateway, write_ledger, write_manifest
from generator.ledger import build_ledger
from generator.world import ROOT, build_world, load_params


def run(out, truth, params_path=None, orders_total=None):
    params_path = Path(params_path) if params_path else ROOT / "generator" / "params.yaml"
    p = load_params(params_path)
    if orders_total:
        p["orders_total"] = int(orders_total)
    out, truth = Path(out).resolve(), Path(truth).expanduser().resolve()
    if truth == ROOT or ROOT in truth.parents:
        raise SystemExit(f"TRUTH_DIR must be outside the repo: {truth}")
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"output directory is not empty: {out}")
    orders, pay = build_world(p)
    deliveries, te, tf_events = build_events(p, pay)
    ledger, tf_ledger = build_ledger(p, orders)
    tf = pd.concat([tf_events, tf_ledger], ignore_index=True)
    write_manifest(out, p, params_path, gateway=write_gateway(deliveries, out),
                   ledger=write_ledger(ledger, out))
    truth.mkdir(parents=True, exist_ok=True)
    for name, df in (("world_orders", orders), ("world_payments", pay),
                     ("truth_events", te), ("truth_flaws", tf)):
        df.to_parquet(truth / f"{name}.parquet", index=False)
    counts = {"order_outcomes": {k: int(v) for k, v in
                                 orders["true_outcome"].value_counts().items()},
              "events": len(te), "deliveries": len(deliveries), "ledger_rows": len(ledger),
              "planted_duplicate_events": int(te["planted_duplicate"].sum()),
              "planted_late_events": int(te["planted_late"].sum()),
              "planted_out_of_order": int(te["planted_out_of_order"].sum()),
              "realized_out_of_order": int(te["arrives_out_of_order"].sum()),
              "truth_flaw_rows": {k: int(v) for k, v in tf["flaw_id"].value_counts().items()}}
    (truth / "realized_counts.json").write_text(json.dumps(counts, indent=2, sort_keys=True) + "\n")
    return counts


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(ROOT / "data" / "landing"))
    ap.add_argument("--truth", default=os.environ.get("TRUTH_DIR", "~/settlesense_truth"))
    ap.add_argument("--params")
    ap.add_argument("--orders-total", type=int)
    a = ap.parse_args()
    t = time.time()
    counts = run(a.out, a.truth, a.params, a.orders_total)
    print(json.dumps(counts, indent=2, sort_keys=True))
    print("seconds", round(time.time() - t, 1))


if __name__ == "__main__":
    main()
