"""Risk model: features, monotonicity, and the review decision it drives."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from till.pipeline import ReceiptResult, review_decision
from till.risk import RiskModel, field_features


def _model():
    # a deliberately simple shape: only the score matters, and it matters steeply
    return RiskModel(w=[6.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], b=0.0,
                     mu=[0.9] + [0.0] * 7, sd=[0.1] + [1.0] * 7, budget=0.05, n_fit=100)


def test_higher_score_means_lower_risk():
    m = _model()
    assert m.risk(field_features(0.999, False, True, "total")) < m.risk(field_features(0.60, False, True, "total"))


def test_budget_decides_review():
    m = _model()
    assert m.needs_review(field_features(0.30, True, False, "date"))
    assert not m.needs_review(field_features(0.999, False, True, "currency"))


def test_review_uses_risk_model():
    m = _model()
    result = ReceiptResult(id="r", path="/x.png",
                           fields={"vendor": "V", "date": "2026-01-01", "currency": "INR", "total": 10.0,
                                   "tax": 0.0, "items": []},
                           confidence={"vendor": 0.99, "date": 0.30, "currency": 0.99, "total": 0.99, "tax": 0.99},
                           issues=[], arithmetic_ok=True, seconds=1.0)
    flagged = review_decision(result, None, None, m)
    assert [f.field for f in flagged] == ["date"]
    assert "chance this field is wrong" in flagged[0].reason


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
