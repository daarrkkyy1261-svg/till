# Design notes

Why Till is built the way it is, including the parts that did not work.

## The claim

A 850M-parameter vision model running on a laptop is good enough to read a receipt, but not good enough to be
believed. The product is therefore not "the model reads your receipts". It is:

> every number in the ledger is either proven by arithmetic, or carries a calibrated probability of being
> right, or is waiting for you.

That sentence is the whole design. Everything below supports it.

## What VisionPsy2 contributes

The statement alone cannot tell you what you bought, from whom, at what tax, or whether a line is a duplicate
of another receipt. On our synthetic set the statement gives a date, a description and an amount; the model
supplies vendor, currency, tax and line items, which is what makes an itemised, defensible ledger possible.
`RESULTS.md` reports the ablation: what a statement-only matcher recovers (amount + date within a window) and
what the model adds (vendor attribution, line items, duplicates, tax).

## Confidence from token probabilities

`llama-server` returns a log-probability for every generated token. The extractor reconstructs the JSON text
token by token, finds the character span of each leaf value, and takes the geometric mean of the token
probabilities inside that span. This gives a per-field score that costs nothing extra and needs no second
model.

Two things follow, and both are in the results:

- The raw score is **not** a probability of being right. It is monotone-ish in the model's certainty, so it is
  useful for ranking, but a 0.999 can still be wrong (currency `SR` on a Malaysian receipt).
- Isotonic calibration on a held-out half of the eval set fixes the scale, and a risk-bounded threshold turns
  it into a promise: among the fields we auto-accept, the upper confidence bound on the error rate stays at or
  below the chosen budget. We report the coverage that buys (see `RESULTS.md`).

The evaluation then showed the score alone is not enough: on 380 scored fields it could not certify a 1% or
2% budget at any useful coverage. So the decision uses a small logistic risk model over four features we
already have — the calibrated score, the validator's verdict, whether the receipt's arithmetic closed, and the
field type. At a 5% budget that model auto-accepts 82% of fields at a 3% observed error on the held-out half,
where the score alone accepted 30% at 0%. The mechanism is still risk control; the signal is richer.

This is conformal risk control in its simplest form. It is a statement about the *accepted set*, which is
exactly what a user needs: "you will review 22% of fields and the ones you do not review are wrong less than
1% of the time", not "the model is 96% accurate".

## Deterministic checks

The model is allowed to be wrong. The ledger is not allowed to be silently wrong. So every extracted field
passes through rules that cost microseconds:

| check | what it catches |
|---|---|
| ISO 4217 currency, mapped from the printed symbol | `SR`, `Rs`, `RM`, `$` and other echoes of the paper |
| real date, not in the future, day/month order only from locale evidence | `11/10/2026` ambiguity |
| `qty × unit_price = line_total` per line | the 850M model's most common slip: the line total in the unit-price slot |
| `Σ lines + tax = total` | dropped lines, misread digits, invented tax |
| single-error repair | if exactly one field explains the gap, propose it next to the original |

A repair never replaces the model's value silently: the original stays in the JSON, the issue carries the
detail, and the UI shows both.

## Reconciliation

Receipts and statement lines are matched one-to-one. Amount is a hard filter (within the currency's
tolerance), date is a hard filter inside a window, and vendor text only breaks ties. The output is deliberately
four-sided: matched, receipt-without-line, line-without-receipt, and duplicate. A tool that only reports matches
is how people miss the receipt they never got.

## Adaptation

Corrections are labels, and a local tool can keep them. Till stores each correction as one JSON line and uses
it for (a) vendor memory, (b) tax/currency priors per vendor, and (c) refitting the auto-accept threshold on the
user's own receipts. No training, no upload, and the file is plain text so the user owns it.

## Threats to validity, stated plainly

- **Synthetic receipts are not real receipts.** They are rendered with real fonts, thermal noise, skew, blur,
  fade, creases, shadows, crops and low resolution, but they are cleaner than a crumpled photo of a faded
  till roll. The SROIE sample is there to keep us honest on the fields it annotates.
- **SROIE is Malaysian, in English and Malay, from 2017–2019.** It has no line-item ground truth, so item
  accuracy is only measured on the synthetic set.
- **One device.** All latency numbers are from a single vCPU with 2 GB of RAM and no GPU. A phone or a laptop
  will be faster; a smaller quantisation will be slower to converge on hard cases.
- **The error budget is per field, not per ledger.** A wrong field that passes every arithmetic check is still
  possible, which is why the duplicate and unmatched buckets exist.
- **Small eval set.** 37 synthetic receipts and 40 real ones is enough to see the shape of the failure modes,
  not enough to claim a benchmark. Numbers are reported with the split they came from.
