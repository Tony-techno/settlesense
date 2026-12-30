# SettleSense design decisions

Numbered and append-only. Each entry: decision, reason, date. Mistakes are logged here too, not hidden.

## D-01 Scope and template (2026-12-25)
Second portfolio project. Reuses the Mandi Pulse skeleton (ingestion, dbt, analysis, ml, serving, pipeline). Each of the five roles gets a tested deliverable.

## D-02 Synthetic data, labelled everywhere (2026-12-25)
No free real dataset exists, so all data is generated. README, dashboard and memo say so. Fees and settlement rules are parameters, never stated as real-world rates.

## D-03 Free, open source, 8 GB laptop (2026-12-25)
No paid APIs or cloud. Services start only when needed. WSL2 is capped at 5 GB.

## D-04 No Airflow, no Kafka (2026-12-25)
Same reason as Mandi Pulse: too heavy for this machine. Revisit only if a source is truly a stream.

## D-05 Timeouts from day one (2026-12-25)
The pipeline role gets lock_timeout and statement_timeout in the setup script, and every pipeline step gets a time limit. Reason: runaway statements in Mandi Pulse.

## D-06 Ground truth kept apart (2026-12-25)
True outcomes of planted flaws live where ingestion, dbt and the model cannot read them, and are used only to score. Layout decided in Step 2.

## D-07 Defaults confirmed (2026-12-28)
Indian setting, four methods (upi, card, netbanking, wallet), 8 merchants, 12 months, about 200k orders. Values live in generator/params.yaml.

## D-08 Data-science target is F11 only (2026-12-28)
The model predicts settlement problems (payments left out of a batch). F10 and F12 to F14 are left to the rule-based layers, so the model does not just relearn rules.

## D-09 Held-back flaws are in the public spec from the start (2026-12-28)
H1 to H3 are committed now. The rules-and-model freeze commit must come before any held-back scoring, so git history shows the order.

## D-10 Ground truth lives outside the repo (2026-12-28)
TRUTH_DIR (default ~/settlesense_truth), read only by code under scoring/.

## D-11 Large amount definition (2026-12-28)
amount_above_p90 is the global 90th percentile of order amount over the full history, not per merchant.

## D-12 Gateway events keep planted flags and realized order (2026-12-28)
The first version let ordinary 1-10 s delivery jitter reorder 3,944 of 18,064 unflagged payments (21.8%, 20k orders), so the planted 2% meant nothing. On-time deliveries now stay in order; reordering comes only from planted out-of-order events and late authorizations, so realized reordering exceeds the planted 2% only by the late ones. truth_events keeps planted_late, planted_duplicate, planted_out_of_order and arrives_out_of_order (computed from received times). Event fees come from generator/fees.py. Refund and settlement events come in later steps.

## D-13 Replace np.isin on object arrays (2026-12-28)
cProfile at 60k orders: np.isin on an object array took 24.3 of 24.9 s, and the full build took 301 s at 200k orders. Replaced with a position lookup. A lesson for the habit list: profile before blaming a line.

## D-14 Realized counts are truth, not manifest (2026-12-28)
The spec put realized flaw counts in the landing manifest. Counts of planted flaws tell the pipeline how many exist, so they are written to TRUTH_DIR/realized_counts.json instead. The manifest keeps seed, orders_total, params hash, and per-file rows and checksums.

## D-15 Gateway files are named by UTC received date (2026-12-28)
Because of F06 and F02, files exist before 2025-01-01 (events created just after IST midnight on 1 January have a UTC date of 31 December) and for 3 days after 2025-12-31 (late deliveries). Freshness checks must expect this.

## D-16 Orders have outcomes (2026-12-29)
Of all orders: 2% cancelled (no attempts), 3% unpaid (one failed attempt, no capture), 0.2% phantom (no gateway activity; the ledger will wrongly say paid, F15), the rest paid. The label true_outcome lives only in the world table under TRUTH_DIR. It is drawn from its own random stream, so orders are unchanged for the same seed; payment and event ids shift. The volume figures in spec section 1 describe the old world and are estimates; computed figures replace them after the next full run.

## D-17 Ledger extract design (2026-12-29)
merchant_code equals merchant_id. Invoice numbers are per-merchant sequences assigned before orphan removal, so missing orders leave gaps (a realistic, discoverable signal, listed as a known property). ledger_status is the final status at extraction time. Orphan payments are drawn from paid orders. Phantom orders appear in the ledger as paid (F15). flaws.F15.orphan_order_rate must equal order_outcomes.phantom_share (tested); phantom_share drives the data. Merchant names are invented.
