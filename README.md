# Till

**Receipt photos in. A reconciled ledger out. On your own machine.**

Till reads a folder of receipt photos with a sub-1B vision model running locally, checks every number it
extracted with arithmetic, matches the receipts one-to-one against your bank or card statement, and tells you
which fields it is not sure about instead of quietly guessing.

Built for the VisionPsy Hackathon (Tether QVAC x DoraHacks), track 01 · Everyday apps.

![Till reading a folder of receipts and reconciling them against a statement](docs/screenshot.png)

Two-minute demo (narrated, real UI, no mockups): https://daarrkkyy1261-svg.github.io/till/docs/till-demo.mp4

Three worked examples, including a blurred photo and a real scan: [docs/EXAMPLES.md](docs/EXAMPLES.md)

```
$ python3 -m till.cli run --receipts data/demo/receipts --statement data/demo/statement.csv --out ledger.json
7 receipts in 184.2s; 6 fields need review; ledger {'matched': 5, 'unmatched_receipts': 1,
'unmatched_lines': 1, 'duplicates': 1, 'matched_total': 9121.03, 'receipt_total': 9121.03, 'balanced': True}
```

## The problem

Anyone who claims expenses — freelancers, a small shop, a household checking a card bill — ends up with a
month of receipt photos and a statement, and has to prove the two agree. Cloud receipt scanners solve half of
it: they read the paper, then send it to someone else's server. They also return a single confident-looking
number with no way to know which numbers are wrong, which is the part that costs you an afternoon.

Till does the whole job locally and reports its own uncertainty.

## What it actually does

1. **Reads** each photo with **VisionPsy2-850M** (Q4_K_M, `llama.cpp`, ~578 MB) and asks for one fixed JSON
   shape: vendor, date, currency, total, tax, line items.
2. **Scores** every field from the model's own token probabilities, maps the score to a calibrated
   probability of being correct, and compares it with a threshold chosen so that the error rate among
   *auto-accepted* fields stays inside a budget you pick (default 1%).
3. **Checks** what arithmetic can check: `qty × unit_price = line_total`, `Σ lines + tax = total`, real ISO
   currency, a currency the paper actually supports (the model asserts one even when the receipt prints none),
   real dates, day/month order from the receipt's own locale. A failed check never silently
   overwrites the model — it files an issue with the original value and, where exactly one repair explains
   the gap, a proposal.
4. **Reconciles** receipts against statement lines one-to-one, with amount and date as hard filters and vendor
   text only as a tie-break. Receipts that would double-match are reported as duplicates rather than dropped.
5. **Adapts** on your corrections: a correction is stored locally and changes what the next run accepts
   (see `data/corrections.jsonl` and `till/adapt.py`).

Nothing leaves the machine. No account, no key, no network call at run time.

## Run it

```bash
# 0. the only Python dependency
pip install -r requirements.txt      # Pillow; numpy is optional

# 1. weights (~578 MB) and a CPU build of llama.cpp — one command each
./scripts/download_model.sh
./scripts/build_llama.sh            # prebuilt binary for the pinned tag; TILL_BUILD_FROM_SOURCE=1 to compile

# 2. the UI
python3 -m till.cli serve           # http://127.0.0.1:8000
# or the CLI
python3 -m till.cli run --receipts data/demo/receipts --statement data/demo/statement.csv --out ledger.json
```

Requirements: Python 3.10+, `Pillow`, `numpy` (optional), ~2 GB RAM. No GPU needed. CPU-only is the tested
configuration: **1 vCPU, 2 GB RAM, no GPU** — the numbers in `RESULTS.md` were measured there, at
20–45 s per receipt.

## Tests

```bash
python3 tests/run_tests.py     # 18 tests, standard library only, no model needed, ~0.2 s
```
The same modules run under `pytest -q` if you have it. They cover the deterministic parts: amount and date
parsing, currency normalisation, arithmetic validation, one-to-one matching, calibration and the risk model.

## Reproduce the numbers

```bash
python3 eval/gen_data.py --out data/synthetic --count 36 --seed 7   # seeded synthetic set, exact ground truth
python3 eval/run_eval.py --dataset synthetic --limit 4              # resumable; run until it says nothing to do
python3 eval/run_eval.py --dataset sroie --limit 4                  # 40 real scanned receipts (SROIE sample)
python3 eval/report.py --out RESULTS.md                             # every table in RESULTS.md
python3 scripts/fit_policy.py                                       # refit data/policy.json from those runs
```

The SROIE sample (`data/sroie/`) is 40 receipts from the ICDAR 2019 SROIE dataset (company, date, total
annotated), used as a check that the synthetic set is not flattering us.

## Current results (see RESULTS.md for the tables, RESULTS-ITEMS.md for line items)

| set | receipts | vendor | date | currency | total | tax | line items |
|---|---|---|---|---|---|---|---|
| ordinary synthetic | 37 | 94.6% | 97.3% | 100% | 100% | 100% | 150/151 |
| hard synthetic (sideways, folded, occluded, faded, torn, no total) | 15 | 86.7% | 60% | 93.3% | 73.3% | 100% | 44/54 |
| real scanned receipts (SROIE) | 40 | 75.0% | 85.0% | n/a | 92.5% | n/a | n/a |

Across all 92 receipts, **zero wrong fields reached the ledger unreviewed**: every one was caught by an
arithmetic check, a closed-world rule, or a confidence below the review threshold. Reconciliation on the
ordinary set recovers 35 of 36 receipt-to-statement pairs, flags the duplicate, and balances.

Line items, measured field by field (`RESULTS-ITEMS.md`): descriptions 96.0%, quantities 99.5%, unit prices
98.0%, line totals 98.0% across 198 matched lines. On held-out line-item fields the model's own score cannot
hold a 1, 2 or 5% budget at all (3.5-3.7% error however the threshold is set); the risk model holds 2% at 91.6%
coverage with 1.1% error.

Raw confidence alone cannot certify a tight error budget on this sample: thresholded on its own it accepts
nothing at 1% or 2% and only 30% of fields at 5%. Adding the evidence the pipeline already has — the
validator's verdict, whether the receipt's arithmetic closed, and which field it is — to a small logistic
risk model changes that: at a 5% budget it auto-accepts 82% of fields with a 3% observed error on the
held-out half, and the top half of fields by predicted risk are wrong 1.1% of the time. Weights ship in
`data/risk_model.json`; `scripts/fit_risk.py` refits them. RESULTS.md has both columns side by side.

## Where the model is weak, and what we do about it

Written up with numbers in `RESULTS.md`; the short version:

- Confidence is **not** trustworthy on its own. On a real scanned receipt the model wrote currency `SR` with
  0.999 confidence; the ISO check caught it. That is why the deterministic layer exists.
- Long, dense receipts lose line items before they lose totals.
- Day/month order is genuinely ambiguous on many receipts; Till resolves it only when the receipt itself
  says which country it is from, and flags it otherwise.
- Blur and thermal fade cost fields; skew costs almost nothing.

## Layout

```
till/model.py      llama-server wrapper, token log-probabilities
till/extract.py    prompt, JSON parsing, per-field confidence from token probabilities
till/validate.py   ISO currency, date order, line and receipt arithmetic, single-error repair
till/calibrate.py  isotonic calibration + risk-bounded auto-accept threshold
till/match.py      one-to-one reconciliation, duplicates, balance
till/adapt.py      corrections -> local memory
till/pipeline.py   the whole chain, one function
till/web.py        local UI (stdlib http.server, no build step)
eval/              data generation, runner, metrics, report
```

## License

MIT for this code. VisionPsy2 weights: Apache-2.0, © Tether Data, S.A. de C.V.
