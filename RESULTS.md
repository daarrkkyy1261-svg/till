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


## Reconciliation against the statement — synthetic

Receipt-to-statement pairs: 35/36 recovered (precision 100.0%, recall 97.2%).

Ledger summary: {"matched": 35, "unmatched_receipts": 1, "unmatched_lines": 10, "duplicates": 1, "matched_total": 88321.41, "receipt_total": 88321.41, "balanced": true}

Duplicate receipts flagged: [('syn-dup-syn-001', 'possible duplicate of another receipt')]
