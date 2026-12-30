"""Landing writer: turns deliveries into the files the pipeline ingests.
Only contract fields are written. Truth goes elsewhere (generator.run)."""
import hashlib
import json
from pathlib import Path

TS = "%Y-%m-%dT%H:%M:%SZ"
STATUS = {"payment.authorized": "authorized", "payment.captured": "captured",
          "payment.failed": "failed"}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _line(r):
    pay = {"id": r.payment_id, "order_id": r.order_id, "merchant_id": r.merchant_id,
           "method": r.method, "amount": int(r.amount_paise), "currency": "INR",
           "status": STATUS[r.event_type]}
    if r.event_type == "payment.captured":
        pay["fee"], pay["tax"] = int(r.fee_paise), int(r.tax_paise)
    rec = {"event_id": r.event_id, "delivery_id": r.delivery_id,
           "delivery_attempt": int(r.delivery_attempt), "event_type": r.event_type,
           "created_at": r.created_ts, "received_at": r.received_ts,
           "payload": {"payment": pay}}
    return json.dumps(rec, separators=(",", ":"))


def write_gateway(deliveries, out_dir):
    """One JSONL file per UTC received date. Returns [{name, rows, sha256}]."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    d = deliveries.assign(created_ts=deliveries["created_at_utc"].dt.strftime(TS),
                          received_ts=deliveries["received_at_utc"].dt.strftime(TS))
    day = deliveries["received_at_utc"].dt.strftime("%Y%m%d")
    files = []
    for name, g in d.groupby(day, sort=True):
        path = out / f"gateway_events_{name}.jsonl"
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            for r in g.itertuples(index=False):
                f.write(_line(r) + "\n")
        files.append({"name": path.name, "rows": len(g), "sha256": sha256_file(path)})
    return files


def write_ledger(ledger, out_dir):
    """One CSV per IST order date. Returns [{name, rows, sha256}]."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files = []
    for day, g in ledger.groupby(ledger["created_at"].str[:10], sort=True):
        path = out / f"ledger_orders_{day.replace('-', '')}.csv"
        g.to_csv(path, index=False, lineterminator="\n", encoding="utf-8")
        files.append({"name": path.name, "rows": len(g), "sha256": sha256_file(path)})
    return files


def write_manifest(out_dir, p, params_path, **sources):
    """Seed, size, params hash, per-file rows and checksums. No truth here."""
    m = {"synthetic": True, "seed": p["seed"], "orders_total": p["orders_total"],
         "params_sha256": sha256_file(params_path),
         "sources": {name: {"files": files, "rows": sum(f["rows"] for f in files)}
                     for name, files in sorted(sources.items())}}
    path = Path(out_dir) / "manifest.json"
    path.write_text(json.dumps(m, indent=2, sort_keys=True) + "\n")
    return m
