"""Unit tests for the deterministic parts. No model needed: `python3 -m pytest -q` or `python3 tests/test_units.py`."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from till.calibrate import Isotonic, choose_policy, clopper_pearson_upper, measure
from till.extract import scalar_spans
from till.match import ReceiptRecord, StatementLine, reconcile
from till.validate import normalize_currency, normalize_date, parse_amount, validate

TODAY = dt.date(2026, 12, 23)


def test_amounts():
    assert parse_amount("1,234.56") == 1234.56
    assert parse_amount("1.234,56") == 1234.56
    assert parse_amount("Rs 649.00") == 649.0
    assert parse_amount(649) == 649.0
    assert parse_amount(None) is None


def test_currency():
    assert normalize_currency("Rs")[0] == "INR"
    assert normalize_currency("inr")[0] == "INR"
    assert normalize_currency("RM", "")[0] == "MYR"
    assert normalize_currency("SR", "TOTAL RM 193.00")[0] == "MYR"  # falls back to the printed symbol
    assert normalize_currency("XYZ", "no symbols here")[0] is None


def test_dates():
    assert normalize_date("2026-12-18", TODAY)[0] == "2026-12-18"
    assert normalize_date("18/12/2026", TODAY)[0] == "2026-12-18"
    assert normalize_date("12/18/2026", TODAY)[0] == "2026-12-18"
    # ambiguous: unresolved without locale evidence, resolved with it
    assert normalize_date("05/06/2026", TODAY)[0] is None
    assert normalize_date("05/06/2026", TODAY, day_first=True)[0] == "2026-06-05"
    assert normalize_date("05/06/2026", TODAY, day_first=False)[0] == "2026-05-06"
    assert normalize_date("2027-01-01", TODAY)[0] == "2027-01-01"       # future, but still parsed


def test_arithmetic_repair():
    fields = {"vendor": "V", "date": "18/12/2026", "currency": "INR", "total": 1510.95, "tax": 71.95,
              "items": [{"description": "A", "qty": 2, "unit_price": 357.0, "line_total": 714.0},
                        {"description": "B", "qty": 1, "unit_price": 725.0, "line_total": 725.0}]}
    v = validate(fields, {}, "", today=TODAY)
    assert v.arithmetic_ok is True


def test_total_gap_is_flagged():
    fields = {"vendor": "V", "date": "18/12/2026", "currency": "INR", "total": 2000.0, "tax": None,
              "items": [{"description": "A", "qty": 1, "unit_price": 1000.0, "line_total": 1000.0}]}
    v = validate(fields, {}, "", today=TODAY)
    assert not v.arithmetic_ok
    assert any(i.kind == "arithmetic_total" for i in v.issues)


def test_unit_price_slip_is_caught():
    # the classic 850M mistake: it reports the line total in the unit price slot
    fields = {"vendor": "V", "date": "18/12/2026", "currency": "INR", "total": 357.0, "tax": 0.0,
              "items": [{"description": "TOOR DAL", "qty": 2, "unit_price": 357.0, "line_total": 357.0}]}
    v = validate(fields, {}, "", today=TODAY)
    assert any(i.kind == "arithmetic_line" for i in v.issues)


def test_json_spans():
    text = '{"a": 1, "b": {"c": "x"}, "d": [{"e": 2}]}'
    spans = scalar_spans(text)
    assert set(spans) == {"a", "b.c", "d.0.e"}
    assert text[spans["b.c"][0]:spans["b.c"][1]] == '"x"'


def test_reconcile_one_to_one():
    receipts = [ReceiptRecord("r1", "GREENLEAF GROCERS", "2026-12-18", 1510.95, "INR"),
                ReceiptRecord("r2", "GREENLEAF GROCERS", "2026-12-18", 1510.95, "INR")]
    lines = [StatementLine("L1", "2026-12-18", "POS GREENLEAF GROCERS", 1510.95, "INR")]
    ledger = reconcile(receipts, lines)
    assert len(ledger.matches) == 1
    assert len(ledger.duplicates) == 1
    assert ledger.balanced


def test_calibration_bound():
    assert clopper_pearson_upper(0, 10, 0.1) < 0.25
    assert clopper_pearson_upper(5, 10, 0.1) > 0.6
    scores = [0.99] * 50 + [0.5] * 50
    correct = [1] * 50 + [0] * 50
    policy = choose_policy(scores, correct, target_risk=0.05)
    assert policy.threshold > 0.9
    report = measure(policy, scores, correct)
    assert report.coverage == 0.5 and report.accepted_errors == 0


def test_isotonic_is_monotone():
    iso = Isotonic().fit([0.1, 0.4, 0.35, 0.8, 0.9], [0, 0, 1, 1, 1])
    ys = [iso.predict(x) for x in (0.05, 0.2, 0.5, 0.85, 0.99)]
    assert ys == sorted(ys)


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok   {name}")
            except AssertionError as exc:
                failures += 1
                print(f"FAIL {name}: {exc}")
    print(f"{failures} failures")
    raise SystemExit(1 if failures else 0)

def test_currency_from_country():
    """A valid ISO code the paper does not support is a conflict, not a fact."""
    raw = '{"vendor": "OJC MARKETING SDN BHD", "date": "02/01/2019", "currency": "IDR", "total": 170.00}'
    v = validate({"vendor": "OJC MARKETING SDN BHD", "date": "02/01/2019", "currency": "IDR", "total": 170.0},
                 {}, raw)
    kinds = [i.kind for i in v.issues]
    assert "currency_conflict" in kinds, kinds
    assert v.fields["currency"] == "IDR", "the model's value is kept, the issue carries the doubt"

    raw_in = '{"vendor": "SRI LAKSHMI PROVISIONS", "date": "2026-10-16", "currency": "Rs", "total": 759.68}'
    v_in = validate({"vendor": "SRI LAKSHMI PROVISIONS", "date": "2026-10-16", "currency": "Rs", "total": 759.68},
                    {}, raw_in)
    assert not [i for i in v_in.issues if i.kind == "currency_conflict"]
    assert v_in.fields["currency"] == "INR"


def test_symbols_do_not_match_inside_words():
    """'RM' inside 'PERFUME' must not invent a Malaysian currency."""
    raw = '{"vendor": "BLOSSOM PERFUME HOUSE", "currency": "INR", "total": 640.00}'
    v = validate({"vendor": "BLOSSOM PERFUME HOUSE", "currency": "INR", "total": 640.0}, {}, raw)
    assert not [i for i in v.issues if i.kind == "currency_conflict"], [i.detail for i in v.issues]
    assert v.fields["currency"] == "INR"
