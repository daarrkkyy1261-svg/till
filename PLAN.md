# Till — internal build plan (not shipped in the repo)

Product: **Till** — an on-device receipt → reconciled-ledger tool.
Track: 01 Everyday apps (VisionPsy Hackathon, Tether QVAC x DoraHacks).
Deadline: submissions 2027-01-17 21:30 IST; window opens 2027-01-11 17:30 IST.
Rules allow pre-work (datasets, prototype, harness); the submission must show what was built/improved during 11–17 Jan.

## The task, stated so it can be scored
Input: N receipt photos + one bank/card statement CSV.
Output: a reconciled ledger —
  * every receipt matched to at most one statement line, with the matched amount,
  * statement expense lines with no receipt flagged (missing documentation),
  * receipts with no statement line flagged (unmatched / duplicate / not on this account),
  * arithmetic proven: items → subtotal → tax → total, and receipt total = statement amount,
  * every extracted field carries a calibrated confidence; low-confidence fields go to a review queue with one-tap correction.

## Rubric mapping (100 pts)
- 40 task completion → field accuracy + reconciliation accuracy vs ground truth on a fixed eval set; ledger balances.
- 25 what VisionPsy2 contributes → ablation: statement-only baseline vs model extraction; the model supplies vendor, line items, tax, date that the statement cannot. Plus honest failure analysis.
- 20 reproducibility → one-command harness, pinned model + quant + prompt + seed, RESULTS.md, exact device.
- 10 difficult cases → skew, blur, low contrast, creased/folded, dense long receipts, multi-currency, ambiguous dates, missing totals.
- 5 demo clarity → 2-min narrated video, one tricky case shown with expected vs predicted.

## Mechanism (why this is not a wrapper)
1. Per-field confidence from token log-probabilities, mapped to JSON leaf spans, then **calibrated** (isotonic) and thresholded by **risk-bounded selection** (Clopper–Pearson upper bound on error among auto-accepted fields ≤ target).
2. Deterministic arithmetic validator that catches the model's own errors (unit price vs line total, misread digits) and proposes the consistent repair.
3. Double-entry reconciliation against the statement (one-to-one assignment, tolerances, duplicate detection).
4. On-device adaptation from corrections: vendor alias map, per-vendor priors, threshold recalibration. No network, no training.
5. Optional second opinion (re-sample) only for uncertain fields; measured effect on coverage at fixed risk.

## Repo layout
till/{model,extract,validate,match,calibrate,adapt,store,web}.py, eval/, scripts/, tests/, RESULTS.md

## Milestones
- M1 model runs locally + smoke test (done 2026-12-23)
- M2 extraction + confidence + arithmetic validator
- M3 matching + ledger + CLI
- M4 eval harness + datasets (synthetic hard cases + SROIE sample) + RESULTS.md
- M5 web UI + corrections + adaptation measurement
- M6 docs, one-command run, demo video, submission (during build week)
