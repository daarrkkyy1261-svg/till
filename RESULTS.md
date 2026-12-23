# Results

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
| date | 40 | 20 | 50.0% | 1.000 | 0.994 |
| total | 40 | 37 | 92.5% | 1.000 | 1.000 |

Latency: median 23.2 s, max 30.7 s per receipt on 1 CPU core.


### Is the model's confidence trustworthy?

| raw score bin | n | observed accuracy |
|---|---|---|
| 0.50 - 0.80 | 2 | 0.0% |
| 0.80 - 0.90 | 2 | 50.0% |
| 0.90 - 0.95 | 7 | 14.3% |
| 0.95 - 0.99 | 29 | 72.4% |
| 0.99 - 1.00 | 80 | 80.0% |


### Auto-accept coverage at a chosen error budget

| error budget | raw score policy: coverage | raw: errors in accepted | calibrated: coverage | calibrated: errors in accepted |
|---|---|---|---|---|
| 1.0% | 10.0% | 0/6 | 0.0% | 0/0 |
| 2.0% | 10.0% | 0/6 | 0.0% | 0/0 |
| 5.0% | 10.0% | 0/6 | 0.0% | 0/0 |
| 10.0% | 10.0% | 0/6 | 0.0% | 0/0 |
| 20.0% | 36.7% | 1/22 | 36.7% | 1/22 |


If you simply auto-accept everything the model is at least this sure about:

| raw score cut | coverage | errors in accepted |
|---|---|---|
| 0.90 | 100.0% | 13/60 |
| 0.95 | 100.0% | 13/60 |
| 0.99 | 100.0% | 13/60 |

Wrong fields: 33, caught by validator or review queue 33, silently accepted 0.


### Difficult cases

| case | receipts | fields correct | all-fields-correct receipts | arithmetic ok |
|---|---|---|---|---|
| real-scan | 40 | 72.5% | 12/40 | 20/40 |


## What VisionPsy2 contributes

A statement alone supplies 74 of the 336 fields in this ledger (22.0%): a posting date and an amount per line, with an abbreviated merchant string that does not name the shop. The other 262 (78.0%) exist only because the model read the paper: vendor, currency, tax and 151 line items.

Deterministic checks that fired on the ordinary tier: arithmetic_line x2, date_problem x20, empty_description x1.


## Reconciliation against the statement — synthetic

Receipt-to-statement pairs: 35/36 recovered (precision 100.0%, recall 97.2%).

Ledger summary: {"matched": 35, "unmatched_receipts": 1, "unmatched_lines": 10, "duplicates": 1, "matched_total": 88321.41, "receipt_total": 88321.41, "balanced": true}

Duplicate receipts flagged: [('syn-dup-syn-001', 'possible duplicate of another receipt')]


## Reconciliation against the statement — hard

Receipt-to-statement pairs: 8/14 recovered (precision 100.0%, recall 57.1%).

Ledger summary: {"matched": 8, "unmatched_receipts": 7, "unmatched_lines": 15, "duplicates": 0, "matched_total": 12894.52, "receipt_total": 12894.52, "balanced": true}

Duplicate receipts flagged: []
