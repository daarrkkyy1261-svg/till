# Three worked examples

The hackathon asks for three examples from the Everyday apps track, one of them blurry, incomplete or
confusing, each showing the image, what was expected, what VisionPsy2 returned, and the final result with any
correction marked. These are the three. The numbers come from the recorded runs in `eval/runs/*.jsonl`; the
images are the ones the model was given.

---

## 1. A clean receipt that worked end to end

![A clean synthetic receipt](examples/case1-clean.png)

`data/synthetic/receipts/syn-002.png` · 23.2 s on 1 vCPU · `eval/runs/synthetic.jsonl`

**Expected** (from the generator's ground truth): vendor `SRI LAKSHMI PROVISIONS`, date `2026-10-16`,
currency `INR`, total `759.68`, tax `36.18`, two line items.

**What VisionPsy2 returned**

```json
{"vendor": "SRI LAKSHMI PROVISIONS", "date": "2026-10-16", "currency": "Rs",
 "total": 759.68, "tax": 36.18,
 "items": [{"description": "TOOR DAL 1KG", "qty": 1, "unit_price": 178.5, "line_total": 178.5},
           {"description": "ATTA 10KG",   "qty": 1, "unit_price": 545,   "line_total": 545}]}
```

**Final result**: every field correct. The printed symbol `Rs` was normalised to `INR` by the ISO check, not
guessed. `qty × unit_price = line_total` holds on both lines, `Σ lines + tax = total` holds, so nothing was
queued for review. **Corrections: none.**

Token confidence on the fields: vendor 0.999, date 0.986, total 1.000, tax 1.000.

---

## 2. A badly blurred photo, where the model is wrong and confident

![A severely blurred receipt](examples/case2-blur.png)

`data/hard/receipts/syn-001.png` (severe blur) · 26.3 s · `eval/runs/hard.jsonl`

**Expected**: vendor `GREENLEAF GROCERS`, date `2026-12-15`, currency `INR`, total `2722.65`, tax `129.65`,
four line items.

**What VisionPsy2 returned**: vendor, total and tax correct; date `2025-12-15`; all four line descriptions
present but one line's amount wrong and one line's amount missing.

**Final result**

| field | expected | model | confidence | outcome |
|---|---|---|---|---|
| vendor | GREENLEAF GROCERS | GREENLEAF GROCERS | 0.948 | accepted |
| date | 2026-12-15 | **2025-12-15** | 0.955 | **queued for review** |
| currency | INR | `Rs` → INR | 0.981 | accepted, normalised |
| total | 2722.65 | 2722.65 | 1.000 | accepted |
| tax | 129.65 | 129.65 | 1.000 | accepted |
| line items | 4 | 4 read, 2 amounts correct | — | flagged: 1 wrong amount, 1 missing |

**Correction marked**: the year. The blur turned `2026` into `2025` and the model was 95.5% confident about
it. Arithmetic cannot catch a year, and the vendor and total were right, so this is exactly the case the
confidence layer exists for: the field's calibrated probability of being correct sits below the threshold and
it lands in the review queue with the image beside it. One click fixes it, and the correction is remembered
for that vendor.

The line items are a second honest miss: the bill's lines sum to 27 short of the printed total, and the sum
check allows 2% slack for rounding and discounts, so arithmetic stayed quiet. The two misread amounts were
caught by the item count and by the per-line `qty × unit_price` check, not by the total.

---

## 3. A real scanned receipt where the model invented a currency

![A real Malaysian receipt with no currency symbol](examples/case3-real-scan.jpg)

`data/sroie/X00016469671.jpg` · 23.6 s · `eval/runs/sroie.jsonl` (SROIE, ICDAR 2019)

**Expected**: vendor `OJC MARKETING SDN BHD`, date `02/01/2019` (2 January 2019, Malaysia), total `170.00`.
SROIE does not annotate currency.

**What VisionPsy2 returned**

```json
{"vendor": "OJC MARKETING SDN BHD", "date": "02/01/2019", "currency": "IDR",
 "total": 170.00, "tax": null,
 "items": [{"description": "KINGS SAFETY", "qty": "1", "unit_price": 170.00, "line_total": 170.00}]}
```

**Final result**: vendor correct, total correct, `qty × unit_price = line_total` holds, no arithmetic issue.

- **Date**: `02/01/2019` is ambiguous. The paper's own evidence (a Johor address, `SDN BHD`, `JALAN`,
  `MALAYSIA`) settles it as day-first, so Till reads **2019-01-02** and still queues the field for
  confirmation, because the order was inferred rather than printed.
- **Currency**: the receipt carries **no currency symbol anywhere** — the amounts are bare `170.00` — and the
  model answered `IDR`. That is a real ISO code, so the ISO check passes it. Nothing in the image supports it;
  it is a confident guess about a field the paper does not contain.

**Correction marked**: the date is resolved and flagged; the currency is wrong and, on this receipt, nothing in
Till catches it. In the app the statement supplies the currency, but because `IDR` is a valid code the hint does
not override it, and matching uses the amount only. **This is the gap to close** (see below).

---

## What could still go wrong

1. **A wrong but valid ISO currency passes silently** (example 3). The fix is a receipt-versus-statement
   currency comparison that queues the field instead of trusting either side, and a constrained decode over the
   ISO list so the model has to choose from the set rather than spell a code from memory. This is the single
   change most likely to remove a silent error class.
2. **A confident year or digit error on a blurry photo** (example 2) is caught only by the confidence layer.
   If the model is both wrong and confident, and arithmetic has nothing to check, the field is accepted. The
   measured error rate among auto-accepted fields is in `RESULTS.md`; it is small, not zero.
3. **Line-item amounts on long receipts** are the weakest field measured (see the table in `RESULTS.md`).
   Two misreads on a four-line bill inside the 2% sum slack went unflagged.
4. **Locale**: day/month order is inferred from the paper's language and country words and the statement's
   currency. A receipt in English with no address and an ambiguous date stays ambiguous; Till queues it rather
   than picking.
