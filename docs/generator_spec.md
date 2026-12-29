# SettleSense generator specification (draft for review)

All data is synthetic. Every fee, lag, cut-off and rate here is an assumption held in generator/params.yaml, never a real-world rate. Figures marked (est) are estimates, not computed.

## 1. Scope and defaults (confirmed by the owner, 2026-12-28)
- Setting: Indian. Money is integer paise, INR. Business time is IST (UTC+05:30).
- Methods: upi, card, netbanking, wallet. Mix (assumption): 55%, 25%, 10%, 10%.
- Merchants: 8, with skewed volume weights (the largest about 30%, assumption). Ids M1 to M8.
- History: 2025-01-01 to 2025-12-31 (365 days). Drift scenario S1: 2026-01-01 to 2026-01-30, generated separately.
- Seed: 20261228, fixed. Same seed and params must give identical files, proven by a manifest of SHA-256 checksums.
- Volume (est): about 200k orders, 216k payment attempts, 450k gateway events after duplicates, 2.3k settlement batches, about 300 MB of landing files. Amounts are log-normal with a minimum of 5000 paise.

## 2. Entities
- merchant: merchant_id, legal name, settlement account alias, fee plan.
- order: held in the ledger.
- payment: one or more attempts per order; about 8% of orders see a failed first attempt (assumption).
- refund: partial or full, against a captured payment.
- settlement batch: one per merchant per settlement day, netting every payment captured before the cut-off (18:00 IST, assumption) and every refund processed, less fees and tax. Settlement lag is per method (assumption), set in params.
- bank credit: one row per batch; the narration holds the settlement id and the merchant name as the bank knows it.

## 3. Source contracts (what ingestion sees)
| | Ledger extract | Gateway webhooks | Bank settlement |
|-|-|-|-|
| File | ledger_orders_YYYYMMDD.csv, by order date | gateway_events_YYYYMMDD.jsonl, by received date | bank_settlement_YYYYMMDD.csv, by value date |
| Amount | rupees, 2 dp, plain (1234.50) | integer paise | rupees, Indian grouping (1,23,456.78), debits and refunds in parentheses |
| Time | YYYY-MM-DD HH:MM:SS, IST, no zone | ISO 8601 UTC with Z | DD/MM/YYYY, IST, date only |
| Key | order_id | event_id, stable across retries | utr, with the settlement id inside the narration |

Columns:
- Ledger: order_id, merchant_code, merchant_name, created_at, amount, method_hint, ledger_status (paid, unpaid, cancelled), invoice_no.
- Gateway: one JSON object per line with event_id, delivery_id, event_type, created_at, received_at and a nested payload. Types: payment.authorized, payment.captured, payment.failed, refund.processed, settlement.processed (lists the payment and refund ids netted, with gross, fee, tax and net).
- Bank: value_date, utr, narration, credit, debit, balance.

## 4. Planted flaws (numbered)
Class clean: the pipeline must reconcile it with no mismatch raised. Class defect: it must be flagged with the stated cause. Rates are targets. The manifest records realized counts, and a generator test checks them against a binomial range computed by code. A defect that is corrected in a later batch also makes that later batch a mismatch with the same cause; truth records both.

F01 clean. Duplicate webhook retries: 3% of events are delivered 2 to 4 times, same event_id, different delivery_id. Correct: counted once.
F02 clean. Late and out-of-order events: 4% delayed 1 minute to 3 days; 2% of refund or capture events arrive before an earlier event of the same payment. Correct: state follows created_at, not arrival.
F03 clean. Batch netting: every bank credit nets many payments and refunds. Correct: payout = captured - fees - tax - refunds, within tolerance.
F04 clean. Refunds: 3% of captured payments get 1 or 2 partial refunds (each at least 1000 paise, total at most the amount); 1% are fully refunded.
F05 clean. Fee rounding: the gateway rounds fee and tax per payment, the bank rounds on the batch total. For a batch of n payments they differ by at most n paise. Tolerance = n paise.
F06 clean. Midnight timezone shift: UTC and IST dates differ from 00:00 to 05:30 IST. Correct: the business date is the IST date. This emerges from the clocks and has no rate.
F07 clean. Renamed merchants: 2 of 8 change name mid-history (days 120 and 240, assumption). The bank narration follows at once, the ledger a week later, the gateway keeps merchant_id. Correct: one merchant_id throughout.
F08 clean. Documented rule changes: R1 card fee plan changes on 2025-07-01; R2 wallet settlement lag goes from T+2 to T+1 on 2025-09-01. Correct: the rule in force on the payment date applies.
F09 clean. Missing days, later recovered: 2 bank files arrive 5 days late; 1 gateway day is empty and replayed the next day as late events. Correct: freshness alert while missing, clean afterwards.
F10 defect. Short-pay: 0.8% of batches are paid 1% to 5% below net. Cause: short_pay.
F11 defect. Payment left out of a batch: 0.6% of captured payments; 70% appear in a batch 1 to 5 business days later, 30% never. Cause: omitted_payment.
F12 defect. Refund not netted: 0.5% of refunds are missing from the payout; half are reversed in the next batch. Cause: refund_not_netted.
F13 defect. Duplicate bank credit: 0.2% of batches are credited twice (new utr, same settlement id). Cause: duplicate_credit.
F14 defect. Fee overcharge: merchants M3 and M6, netbanking only, from 2025-04-01, 10% of those payments are charged 0.40 percentage points above plan (assumption). Cause: fee_overcharge. The gateway reports the overcharged fee, so the balance test cannot see it; the fee test must.
F15 defect. Orphans: 0.3% of gateway payments have no ledger order; 0.2% of ledger orders marked paid have no gateway payment; 2 bank credits have no settlement event. Causes: orphan_payment, orphan_order, orphan_credit.
F16 defect. Evidence gap: 1 bank file never arrives. Its batches are unverifiable, not mismatched. Status: unverifiable.
Defects are planted only where the effect is at least 1000 paise.

## 5. Held-back flaws (HELD-BACK)
No test, rule, dashboard query or model feature may be designed using these. The rules and model are frozen in a commit before any held-back scoring, and results on them are reported separately. What the pipeline does with them is unknown by design.
H1. Split payout: 0.3% of batches are credited as two bank rows on different days that sum correctly. Correct: matched after joining the parts.
H2. Clawback: 0.4% of payments are reversed by a bank debit in a later batch with no refund event. Correct: mismatch, cause clawback.
H3. Unit error: 0.05% of gateway events carry the amount in rupees, not paise. Correct: mismatch, cause unit_error.

## 6. Drift scenario S1
A separate 30-day file set. On 2026-01-15 an undocumented rule change defers wallet capture (median delay from seconds to hours) and the wallet share rises from 10% to 20% (assumption). A control scenario with the same generator and no change is also written. The drift monitor sees scores and features, never truth.

## 7. Ground truth (kept apart)
- Location: TRUTH_DIR, default ~/settlesense_truth, outside the repo. Never mounted in a container, never loaded into Postgres, never put in the object store. Only code under scoring/ reads it.
- Files (Parquet): truth_flaws (flaw_id, entity_type, entity_id, business_date, effect_paise, expected_outcome, held_back), truth_batches (settlement_id, true_expected_net, true_paid, status, cause), truth_payments (payment_id, true_final_state, settled_batch_id, label_problem), truth_events (event_id, deliveries).
- A test fails if any file under ingestion/, dbt_project/, ml/, serving/ or pipeline/ contains the text TRUTH_DIR or truth_. Crude, but cheap.
- The manifest (seed, orders_total, params hash, per-file row counts and checksums) sits with the landing files and holds no truth. Realized flaw counts are truth and go to TRUTH_DIR/realized_counts.json.
- Generator tests: G1 same seed twice gives identical checksums; G2 realized rates sit inside a binomial 99.9% range computed by code; G3 every defect has effect of at least 1000 paise; G4 every batch with no defect has |payout - expected| at most n paise.

## 8. Pass and fail rules (written before any code)
Thresholds are chosen now, not tuned. Changing one later needs a dated entry in design_decisions.md. Truth is read only by scoring/.

### Data engineer
- DE1 Re-running a loaded day changes nothing: content hashes of the raw tables before and after are identical and ops.extract_log shows the second run skipped. Fail: any hash differs.
- DE2 A replayed webhook file adds zero rows to staging and zero to captured totals. Raw keeps every delivery as received (F01).
- DE3 Content, not counts: per-file content hashes after load equal the manifest.
- DE4 Freshness per source against an expected-file calendar (bank: Monday to Saturday except 12 holiday dates in params; gateway and ledger: daily). Pass: an alert on exactly the F09 and F16 days while missing and none on Sundays or holidays. Fail: any miss or false alert.
- DE5 setup.sh builds a blank database; the pipeline role has lock_timeout and statement_timeout; every pipeline step has a time limit.

### Analytics engineer
- AE1 Balance test: payout = captured - fees - tax - refunds, within n paise. Pass: fails on exactly the batches truth marks F10 to F13 (precision 1.0 and recall 1.0) and passes on every clean batch. Held-back batches are scored separately.
- AE2 Fee test: each payment's fee equals the plan in force on its date, from params, within 1 paise. Pass: fails on exactly the F14 payments.
- AE3 Rule-in-force: a fixture that applies today's card plan to all history must fail on card batches before 2025-07-01, proving the test can fail (F08).
- AE4 Rebuild: drop the derived schemas, rebuild, and every mart checksum is identical.
- AE5 Conservation: staging rows equal raw rows; the collapse rule keeps a count and a conflict flag; F15 orphans land in a quarantine model by type and none is dropped.
- AE6 dim_merchant: every bank narration name and ledger name maps to exactly one merchant_id on its date (F07). Unmapped: 0.

### Data analyst
- DA1 Root cause: each flagged batch gets one cause from short_pay, omitted_payment, refund_not_netted, duplicate_credit, orphan_*, unverifiable, unexplained. Pass: the cause matches truth for at least 90% of F10 to F13, F15 and F16 batches. Held-back batches should mostly be unexplained: pass if at most 20% of them get a wrong named cause. Reported separately, no tuning.
- DA2 Fee leakage by method: pass if the flagged method-by-merchant cells are exactly netbanking at M3 and M6 and the leaked amount is within 10% of the truth total. Fail: any other cell flagged, or a miss.
- DA3 Out-of-sample: find the leakage on January to June only; it must reproduce on July to December in the same cells.
- DA4 Dashboard queries are saved in the repo; the dashboard and memo say synthetic; the memo states limits (assumed fees, planted flaws only, held-back results separate).

### Data scientist
- Target: per payment, label_problem = a captured payment settled later than its expected date plus 2 business days, or never (F11 only). Features: only what is known when the capture event arrives (method, merchant, amount, IST hour, weekday, delivery delay, retry count). Nothing from settlement events, bank files or later webhooks.
- Planted signal: F11 probability rises with method, amount band and late delivery, with one wallet-by-large-amount interaction, all in params. Large amount means above the global 90th percentile of order amount over the full history. The model can only find what was planted; it is not evidence of real-world skill.
- Baselines first: B1 per-method base rate; B2 rule "wallet, or amount above the 95th percentile, or late delivery"; B3 trailing per-merchant rate. Then logistic regression; gradient boosting only if logistic fails the pass rule.
- Evaluation: rolling-origin by month, 6 origins (July to December), the same refit schedule for every method. Metrics: precision and recall at a 3% flag budget per month, and PR-AUC. Not accuracy.
- DS1 Pass: recall at the budget is at least 0.05 above the best baseline in at least 4 of 6 months, and pooled precision at the budget is not below the best baseline's. Months share training data, so 6 origins are fewer independent tests; differences under 0.03 are not read.
- DS2 Leak check: replace every post-capture field and all future rows with random values; scores must be exactly unchanged.
- DS3 Held-back: report mean score and the top-3% hit rate for H2 payments against clean ones. No threshold.

### ML engineer
- MLE1 Served equals evaluated: for 1000 fixed payments the container's score equals the offline score within 1e-9. Fail: any larger difference.
- MLE2 Registry: aliases champion, candidate, previous; promote and rollback behind a sanity gate (scores in 0 to 1, no nulls, on a fixed sample). Rollback restores the previous champion's scores exactly.
- MLE3 Container: batch scoring service, read-only filesystem, non-root, 256 MB memory limit (assumption), answers from exported files only.
- MLE4 Drift: PSI of the score distribution (10 bins, reference = last 30 days of history) over 3-day windows, alert at PSI of at least 0.2 (a common rule of thumb, not derived here). Pass: the alert fires within 3 days after 2026-01-15 in S1 and the control raises no alert in any of its 28 windows (30 - 3 + 1). Fail: otherwise.
- MLE5 Daily job: every step time-limited; every score is logged with its model version for a forward test.
