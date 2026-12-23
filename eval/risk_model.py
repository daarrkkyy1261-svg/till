"""A risk model instead of a single score.

The evaluation showed the model's token confidence ranks errors but does not separate
them cleanly: on the hard tier the top score bin is right about 95% of the time, but a
90% confidence bound on a sample that small cannot certify a 1% or 5% budget, so the
fitted policy accepted nothing.

This module adds the evidence we already have for free to the score:

  * whether the deterministic validator flagged the field,
  * whether the receipt's arithmetic closed,
  * which field it is (a total and a vendor behave very differently),
  * the model's own score.

A tiny logistic model over those four features, fitted on one half of the evaluation and
measured on the other, gives a probability of being right that separates far better than
the raw score. No extra inference: every feature is already computed.

  python3 eval/risk_model.py            # fit + held-out report across all three sets
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from till.calibrate import Isotonic, choose_policy, measure, split_indices  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "eval" / "runs"
FIELDS = ["vendor", "date", "currency", "total", "tax"]


def load_records() -> list[dict]:
    records: list[dict] = []
    for name in ("synthetic", "hard", "sroie"):
        path = RUNS / f"{name}.jsonl"
        if not path.exists():
            continue
        for line in path.read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                row["_set"] = name
                records.append(row)
    return records


def features(records: list[dict]) -> tuple[np.ndarray, np.ndarray, list[tuple[str, str]]]:
    """One row per scored field: [score, has_issue, arithmetic_ok, field one-hot...]."""
    rows, labels, keys = [], [], []
    for r in records:
        issue_paths = {i["path"] for i in r.get("issues", [])}
        for f in FIELDS:
            entry = r["fields"].get(f)
            if not entry or entry.get("score") is None:
                continue
            has_issue = 1.0 if any(p == f or p.startswith(f + ".") for p in issue_paths) else 0.0
            onehot = [1.0 if f == other else 0.0 for other in FIELDS]
            rows.append([float(entry["score"]), has_issue, 1.0 if r.get("arithmetic_ok") else 0.0] + onehot)
            labels.append(1 if entry["correct"] else 0)
            keys.append((r["id"], f))
    return np.array(rows, dtype=float), np.array(labels, dtype=float), keys


class Logistic:
    def __init__(self, l2: float = 1e-3, lr: float = 0.5, epochs: int = 4000) -> None:
        self.l2, self.lr, self.epochs = l2, lr, epochs
        self.w: np.ndarray | None = None
        self.b: float = 0.0
        self.mu: np.ndarray | None = None
        self.sd: np.ndarray | None = None

    def fit(self, X: np.ndarray, y: np.ndarray) -> "Logistic":
        self.mu, self.sd = X.mean(axis=0), X.std(axis=0) + 1e-9
        Z = (X - self.mu) / self.sd
        n, d = Z.shape
        self.w, self.b = np.zeros(d), 0.0
        for _ in range(self.epochs):
            p = 1.0 / (1.0 + np.exp(-(Z @ self.w + self.b)))
            grad_w = Z.T @ (p - y) / n + self.l2 * self.w
            grad_b = float(np.mean(p - y))
            self.w -= self.lr * grad_w
            self.b -= self.lr * grad_b
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        Z = (X - self.mu) / self.sd
        return 1.0 / (1.0 + np.exp(-(Z @ self.w + self.b)))


def comparison(records: list[dict]) -> tuple[list[str], dict]:
    """Markdown table: score-only policy vs the risk model, both on the held-out half."""
    X, y, keys = features(records)
    if len(y) < 40:
        return [], {}
    cal, test = split_indices(len(y))
    Xc, yc, Xt, yt = X[cal], y[cal], X[test], y[test]
    model = Logistic().fit(Xc, yc)
    p_cal, p_test = model.predict(Xc), model.predict(Xt)
    iso = Isotonic().fit(Xc[:, 0], yc)
    s_cal = np.array([iso.predict(v) for v in Xc[:, 0]])
    s_test = np.array([iso.predict(v) for v in Xt[:, 0]])

    lines = ["| error budget | score only: coverage | score only: errors | risk model: coverage | risk model: errors |",
             "|---|---|---|---|---|"]
    out = {}
    for target in (0.01, 0.02, 0.05, 0.10):
        pol_s = choose_policy(list(s_cal), [int(v) for v in yc], target_risk=target)
        rep_s = measure(pol_s, list(s_test), [int(v) for v in yt])
        pol_r = choose_policy(list(p_cal), [int(v) for v in yc], target_risk=target)
        rep_r = measure(pol_r, list(p_test), [int(v) for v in yt])
        lines.append(f"| {target:.0%} | {rep_s.coverage:.1%} | {rep_s.accepted_errors}/{rep_s.accepted} | "
                     f"{rep_r.coverage:.1%} | {rep_r.accepted_errors}/{rep_r.accepted} |")
        out[f"{target}"] = {"score": rep_s.as_dict(), "risk": rep_r.as_dict()}

    order = np.argsort(-p_test)
    curve = []
    for k in (0.1, 0.25, 0.5, 0.75, 1.0):
        n = max(1, int(len(p_test) * k))
        idx = order[:n]
        curve.append(f"| {k:.0%} | {n} | {1 - yt[idx].mean():.1%} |")
    return lines, {"curve": curve, "n_fields": len(y), "n_wrong": int((1 - y).sum())}


def main() -> None:
    records = load_records()
    X, y, keys = features(records)
    print(f"{len(y)} scored fields across {len(records)} receipts; {int((1-y).sum())} wrong\n")

    cal, test = split_indices(len(y))
    Xc, yc = X[cal], y[cal]
    Xt, yt = X[test], y[test]

    model = Logistic().fit(Xc, yc)
    p_cal, p_test = model.predict(Xc), model.predict(Xt)

    # score-only baseline, calibrated the same way
    iso = Isotonic().fit(Xc[:, 0], yc)
    s_cal, s_test = np.array([iso.predict(s) for s in Xc[:, 0]]), np.array([iso.predict(s) for s in Xt[:, 0]])

    print(f"{'budget':>8} {'score-only cov':>16} {'err':>6} {'risk-model cov':>16} {'err':>6}")
    for target in (0.01, 0.02, 0.05, 0.10):
        pol_s = choose_policy(list(s_cal), [int(v) for v in yc], target_risk=target)
        rep_s = measure(pol_s, list(s_test), [int(v) for v in yt])
        pol_r = choose_policy(list(p_cal), [int(v) for v in yc], target_risk=target)
        rep_r = measure(pol_r, list(p_test), [int(v) for v in yt])
        print(f"{target:>7.0%} {rep_s.coverage:>15.1%} {rep_s.accepted_errors:>3}/{rep_s.accepted:<2} "
              f"{rep_r.coverage:>15.1%} {rep_r.accepted_errors:>3}/{rep_r.accepted:<2}")

    print("\nweights (standardised): score %.2f, has_issue %.2f, arithmetic_ok %.2f" % (model.w[0], model.w[1], model.w[2]))
    print("field offsets:", {f: round(float(model.w[3 + i]), 2) for i, f in enumerate(FIELDS)})

    # a readable risk-coverage curve for the report
    print("\nrisk-coverage (risk model, held-out half):")
    order = np.argsort(-p_test)
    for k in (0.1, 0.25, 0.5, 0.75, 1.0):
        n = max(1, int(len(p_test) * k))
        idx = order[:n]
        print(f"  accept top {k:>4.0%} ({n:>3} fields): error {1 - yt[idx].mean():.1%}")


if __name__ == "__main__":
    main()
