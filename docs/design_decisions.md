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
