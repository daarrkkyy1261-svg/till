"""Tests for the parts of the pipeline that do not need the model."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from till.calibrate import Isotonic, Policy
from till.pipeline import ReceiptResult, read_statement, review_decision
from till.adapt import Correction, build_memory, apply


def _result(**fields):
    base = {"vendor": "GREENLEAF GROCERS", "date": "2026-12-18", "currency": "INR",
            "total": 1510.95, "tax": 71.95, "items": [{"description": "A", "qty": 1,
                                                       "unit_price": 1439.0, "line_total": 1439.0}]}
    base.update(fields)
    return ReceiptResult(id="r1", path="/x.png", fields=base,
                         confidence={"vendor": 0.99, "date": 0.99, "currency": 0.99, "total": 0.99,
                                     "tax": 0.99, "items.0.line_total": 0.99, "items.0.unit_price": 0.99,
                                     "items.0.qty": 0.99, "items.0.description": 0.99},
                         issues=[], arithmetic_ok=True, seconds=1.0)


def test_review_flags_low_confidence():
    policy = Policy(threshold=0.95, target_risk=0.01, alpha=0.1, cal_coverage=0.5,
                    cal_upper_bound=0.01, n_cal=100)
    iso = Isotonic(xs=[0.0, 1.0], ys=[0.0, 1.0])
    r = _result()
    r.confidence["total"] = 0.40
    items = review_decision(r, policy, iso)
    assert [i.field for i in items] == ["total"]
    assert "threshold" in items[0].reason


def test_review_flags_validator_issue():
    r = _result()
    r.issues = [{"path": "total", "kind": "arithmetic_total", "detail": "items do not add up"}]
    items = review_decision(r, None, None)
    assert any(i.field == "total" and "add up" in i.reason for i in items)


def test_review_passes_clean_receipt():
    policy = Policy(threshold=0.9, target_risk=0.01, alpha=0.1, cal_coverage=0.5,
                    cal_upper_bound=0.01, n_cal=100)
    iso = Isotonic(xs=[0.0, 1.0], ys=[0.0, 1.0])
    assert review_decision(_result(), policy, iso) == []


def test_read_statement(tmp_path=None):
    path = Path("/tmp/till_stmt_test.csv")
    path.write_text("date,description,amount,currency\n2026-12-18,\"SQ *GREE GRO 4471\",1510.95,INR\n")
    lines = read_statement(path)
    assert lines[0].amount == 1510.95 and lines[0].date == "2026-12-18" and lines[0].id == "L001"


def test_vendor_memory_needs_two_corrections():
    corrections = [Correction("r1", "GREENLEAF GROCERS", "currency", "RS", "INR"),
                   Correction("r2", "GREENLEAF GROCERS", "currency", "RS", "INR")]
    memory = build_memory(corrections)
    fields, used = apply({"vendor": "GREENLEAF GROCERS", "currency": "RS"}, memory)
    assert fields["currency"] == "INR" and used == ["currency"]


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
