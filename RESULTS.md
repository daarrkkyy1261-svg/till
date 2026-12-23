# Results

Line items, measured field by field: [RESULTS-ITEMS.md](RESULTS-ITEMS.md).

Every number here comes from `python3 eval/run_eval.py` against the pinned model, prompt and seed described in README.md. Raw per-receipt records are in `eval/runs/`.


## Synthetic receipts, ordinary tier (exact ground truth, seeded)

| field | n | correct | accuracy | median score | median score when wrong |
|---|---|---|---|---|---|
| vendor | 37 | 35 | 94.6% | 0.998 | 0.834 |
| date | 37 | 36 | 97.3% | 0.996 | 0.996 |
| currency | 37 | 37 | 100.0% | 0.985 | - |
| total | 37 | 37 | 100.0% | 1.000 | - |
| tax | 37 | 37 | 100.0% | 1.000 | - |

Line items: 150/151 true lines recovered (recall 99.3%, precision 99.3%).

Latency: median 26.4 s, max 32.1 s per receipt on 1 CPU core.


### Is the model's confidence trustworthy?

| raw score bin | n | observed accuracy |
|---|---|---|
| 0.80 - 0.90 | 3 | 33.3% |
| 0.90 - 0.95 | 2 | 100.0% |
| 0.95 - 0.99 | 39 | 100.0% |
| 0.99 - 1.00 | 141 | 99.3% |


### Auto-accept coverage at a chosen error budget

| error budget | raw score policy: coverage | raw: errors in accepted | calibrated: coverage | calibrated: errors in accepted |
|---|---|---|---|---|
| 1.0% | 0.0% | 0/0 | 0.0% | 0/0 |
| 2.0% | 0.0% | 0/0 | 0.0% | 0/0 |
| 5.0% | 96.7% | 0/89 | 100.0% | 2/92 |
| 10.0% | 96.7% | 0/89 | 100.0% | 2/92 |
| 20.0% | 96.7% | 0/89 | 100.0% | 2/92 |


If you simply auto-accept everything the model is at least this sure about:

| raw score cut | coverage | errors in accepted |
|---|---|---|
| 0.90 | 94.6% | 0/87 |
| 0.95 | 93.5% | 0/86 |
| 0.99 | 64.1% | 0/59 |

Wrong fields: 3, caught by validator or review queue 3, silently accepted 0.


### Difficult cases

| case | receipts | fields correct | all-fields-correct receipts | arithmetic ok |
|---|---|---|---|---|
| blur | 3 | 100.0% | 3/3 | 3/3 |
| clean | 9 | 100.0% | 9/9 | 9/9 |
| crease | 3 | 100.0% | 3/3 | 3/3 |
| crop | 3 | 100.0% | 3/3 | 3/3 |
| fade | 3 | 93.3% | 2/3 | 3/3 |
| low_contrast | 3 | 93.3% | 2/3 | 3/3 |
| low_res | 3 | 100.0% | 3/3 | 3/3 |
| shadow | 3 | 93.3% | 2/3 | 3/3 |
| skew | 4 | 100.0% | 4/4 | 4/4 |
| skew_blur | 3 | 100.0% | 3/3 | 3/3 |


## Synthetic receipts, hard tier (sideways, folded, occluded, faded, torn)

| field | n | correct | accuracy | median score | median score when wrong |
|---|---|---|---|---|---|
| vendor | 15 | 13 | 86.7% | 0.996 | 0.950 |
| date | 15 | 9 | 60.0% | 0.985 | 0.952 |
| currency | 15 | 14 | 93.3% | 0.980 | 0.750 |
| total | 15 | 11 | 73.3% | 1.000 | 0.983 |
| tax | 15 | 15 | 100.0% | 1.000 | - |

Line items: 44/54 true lines recovered (recall 81.5%, precision 84.6%).

Latency: median 25.5 s, max 31.6 s per receipt on 1 CPU core.


### Is the model's confidence trustworthy?

| raw score bin | n | observed accuracy |
|---|---|---|
| 0.50 - 0.80 | 1 | 0.0% |
| 0.80 - 0.90 | 2 | 50.0% |
| 0.90 - 0.95 | 6 | 33.3% |
| 0.95 - 0.99 | 22 | 77.3% |
| 0.99 - 1.00 | 44 | 95.5% |


### Auto-accept coverage at a chosen error budget

| error budget | raw score policy: coverage | raw: errors in accepted | calibrated: coverage | calibrated: errors in accepted |
|---|---|---|---|---|
| 1.0% | 0.0% | 0/0 | 0.0% | 0/0 |
| 2.0% | 0.0% | 0/0 | 0.0% | 0/0 |
| 5.0% | 0.0% | 0/0 | 0.0% | 0/0 |
| 10.0% | 0.0% | 0/0 | 0.0% | 0/0 |
| 20.0% | 94.6% | 5/35 | 94.6% | 5/35 |


If you simply auto-accept everything the model is at least this sure about:

| raw score cut | coverage | errors in accepted |
|---|---|---|
| 0.90 | 100.0% | 7/37 |
| 0.95 | 100.0% | 7/37 |
| 0.99 | 86.5% | 4/32 |

Wrong fields: 13, caught by validator or review queue 13, silently accepted 0.


### Difficult cases

| case | receipts | fields correct | all-fields-correct receipts | arithmetic ok |
|---|---|---|---|---|
| fold | 2 | 100.0% | 2/2 | 1/2 |
| heavy_fade | 2 | 100.0% | 2/2 | 2/2 |
| no_total | 2 | 80.0% | 0/2 | 0/2 |
| occlusion | 2 | 100.0% | 2/2 | 2/2 |
| rotated | 2 | 90.0% | 1/2 | 2/2 |
| severe_blur | 3 | 73.3% | 0/3 | 3/3 |
| tiny | 2 | 40.0% | 0/2 | 1/2 |


## Real scanned receipts (SROIE sample, key fields only)

| field | n | correct | accuracy | median score | median score when wrong |
|---|---|---|---|---|---|
| vendor | 40 | 30 | 75.0% | 0.982 | 0.955 |
| date | 40 | 34 | 85.0% | 0.999 | 0.998 |
| total | 40 | 37 | 92.5% | 1.000 | 1.000 |

Latency: median 23.2 s, max 30.7 s per receipt on 1 CPU core.


### Is the model's confidence trustworthy?

| raw score bin | n | observed accuracy |
|---|---|---|
| 0.50 - 0.80 | 2 | 0.0% |
| 0.80 - 0.90 | 2 | 50.0% |
| 0.90 - 0.95 | 7 | 57.1% |
| 0.95 - 0.99 | 29 | 86.2% |
| 0.99 - 1.00 | 80 | 88.8% |


### Auto-accept coverage at a chosen error budget

| error budget | raw score policy: coverage | raw: errors in accepted | calibrated: coverage | calibrated: errors in accepted |
|---|---|---|---|---|
| 1.0% | 10.0% | 0/6 | 0.0% | 0/0 |
| 2.0% | 10.0% | 0/6 | 0.0% | 0/0 |
| 5.0% | 10.0% | 0/6 | 0.0% | 0/0 |
| 10.0% | 10.0% | 0/6 | 0.0% | 0/0 |
| 20.0% | 75.0% | 5/45 | 75.0% | 5/45 |


If you simply auto-accept everything the model is at least this sure about:

| raw score cut | coverage | errors in accepted |
|---|---|---|
| 0.90 | 100.0% | 8/60 |
| 0.95 | 100.0% | 8/60 |
| 0.99 | 98.3% | 7/59 |

Wrong fields: 19, caught by validator or review queue 19, silently accepted 0.


### Difficult cases

| case | receipts | fields correct | all-fields-correct receipts | arithmetic ok |
|---|---|---|---|---|
| real-scan | 40 | 84.2% | 24/40 | 20/40 |


## What VisionPsy2 contributes

A statement alone supplies 74 of the 336 fields in this ledger (22.0%): a posting date and an amount per line, with an abbreviated merchant string that does not name the shop. The other 262 (78.0%) exist only because the model read the paper: vendor, currency, tax and 151 line items.

Deterministic checks that fired on the ordinary tier: arithmetic_line x2, date_problem x20, empty_description x1.


## Reconciliation against the statement — synthetic

Receipt-to-statement pairs: 35/36 recovered (precision 100.0%, recall 97.2%).

Ledger summary: {"matched": 35, "unmatched_receipts": 1, "unmatched_lines": 9, "duplicates": 1, "not_expenses": 1, "matched_total": 88321.41, "receipt_total": 88321.41, "balanced": true}

Duplicate receipts flagged: [('syn-dup-syn-001', 'possible duplicate of another receipt')]


## Reconciliation against the statement — hard

Receipt-to-statement pairs: 8/14 recovered (precision 100.0%, recall 57.1%).

Ledger summary: {"matched": 8, "unmatched_receipts": 7, "unmatched_lines": 9, "duplicates": 0, "not_expenses": 6, "matched_total": 12894.52, "receipt_total": 12894.52, "balanced": true}

Duplicate receipts flagged: []


## Risk model versus raw confidence

The same 380 scored fields, 35 of them wrong, split into a calibration half and a held-out half. The score-only column is the model's own confidence, calibrated and thresholded. The risk model adds the validator's verdict, whether the receipt's arithmetic closed, and which field it is.

| error budget | score only: coverage | score only: errors | risk model: coverage | risk model: errors |
|---|---|---|---|---|
| 1% | 0.0% | 0/0 | 0.0% | 0/0 |
| 2% | 0.0% | 0/0 | 0.0% | 0/0 |
| 5% | 29.5% | 0/56 | 82.1% | 5/156 |
| 10% | 93.2% | 9/177 | 95.3% | 11/181 |

Risk-coverage on the held-out half (accept the fields the model is most sure about):

| share accepted | fields | error rate |
|---|---|---|
| 10% | 19 | 0.0% |
| 25% | 47 | 0.0% |
| 50% | 95 | 1.1% |
| 75% | 142 | 1.4% |
| 100% | 190 | 8.4% |


## Currency asserted but not on the paper

The model states a currency for every receipt, including receipts that print none. A valid but wrong ISO code passes every other check, so `validate` now compares the model's code with what the paper itself points at (vendor suffix, country words, printed symbol). On the 40 real scanned receipts this fires 9 times, all of them the same model bias: a Malaysian `SDN BHD` receipt read as `IDR`.

| receipt | what the check says |
|---|---|
| X00016469671 | the paper points at MYR (SDN BHD) but the model said IDR |
| X51005230616 | the paper points at MYR (SDN BHD) but the model said IDR |
| X51005230659 | the paper points at MYR (SDN BHD) but the model said IDR |
| X51005361923 | the paper points at MYR (SDN BHD) but the model said IDR |
| X51005433518 | the paper points at MYR (SDN BHD) but the model said IDR |
| X51005433543 | the paper points at MYR (SDN BHD) but the model said IDR |
| X51005442334 | the paper points at MYR (SDN BHD) but the model said IDR |
| X51005442375 | the paper points at MYR (SDN BHD) but the model said IDR |
| X51005442382 | the paper points at MYR (SDN BHD) but the model said IDR |


## Reading these numbers

Three things are true at once, and the entry is honest about all of them.

1. **Nothing wrong reached the ledger unreviewed.** Across the 92 receipts, every field the model got wrong was caught by an arithmetic check, a closed-world rule (ISO currency, real date, day/month order) or a confidence below the review threshold. The silent-error count is zero in every set.
2. **Confidence ranks errors but does not separate them cleanly enough for a tight budget.** On ordinary receipts it is nearly useless as a filter because there is almost nothing to filter; on the hard tier it does rank (the top score bin is right about 95% of the time, the middle bins far less), but with 15 receipts a 90% confidence bound cannot certify a 1% or 5% error budget, so the fitted policy accepts nothing. That is the mathematically correct answer to a small sample, and it is reported rather than papered over.
3. **The deterministic layer is what earns the trust.** Arithmetic and closed-world checks caught every error the confidence filter would have let through. That is the part of the design worth keeping, and the part a reviewer can audit without trusting a probability.

Known weakness worth naming: dates on real receipts were the worst field (50% on SROIE before the locale fix, 85% after) because the model returns the printed day/month order and Till refuses to guess it without locale evidence. That fix is in: the day/month order now comes from the paper's own country words, vendor suffixes and printed symbol, re-validated offline from the stored raw text with no re-inference. The remaining weak field on real paper is currency, where the model asserts a valid but wrong ISO code on receipts that print no symbol at all.
