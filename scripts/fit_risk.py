"""Fit the per-field risk model from evaluation runs and write data/risk_model.json.

  python3 scripts/fit_risk.py --budget 0.02

The model is fitted on one half of the evaluated fields (interleaved split, so every
vendor and every degradation appears in both halves) and the shipped budget is the
target error rate among auto-accepted fields.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from till.calibrate import Isotonic, choose_policy, measure, split_indices  # noqa: E402
from till.risk import FIELDS, Logistic, field_features  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "eval" / "runs"


def load_pairs() -> tuple[np.ndarray, np.ndarray]:
    rows, labels = [], []
    for name in ("synthetic", "hard", "sroie"):
        path = RUNS / f"{name}.jsonl"
        if not path.exists():
            continue
        for line in path.read_text().splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            issue_paths = {i["path"] for i in r.get("issues", [])}
            for f in FIELDS:
                entry = r["fields"].get(f)
                if not entry or entry.get("score") is None:
                    continue
                has_issue = any(p == f or p.startswith(f + ".") for p in issue_paths)
                rows.append(field_features(float(entry["score"]), has_issue, bool(r.get("arithmetic_ok")), f))
                labels.append(1 if entry["correct"] else 0)
    return np.array(rows, dtype=float), np.array(labels, dtype=float)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=float, default=0.02)
    ap.add_argument("--out", default=str(ROOT / "data" / "risk_model.json"))
    args = ap.parse_args()

    X, y = load_pairs()
    if len(y) < 40:
        raise SystemExit(f"not enough evaluated fields ({len(y)})")
    cal, test = split_indices(len(y))
    model = Logistic().fit(X[cal], y[cal])

    p_cal, p_test = model.predict(X[cal]), model.predict(X[test])
    risk_model = model.to_risk_model(budget=args.budget, n_fit=len(cal))
    accepted = p_test >= (1 - args.budget)
    print(f"fitted on {len(cal)} fields, tested on {len(test)}")
    print(f"budget {args.budget:.0%}: accepts {accepted.mean():.1%} of fields, "
          f"error {1 - y[test][accepted].mean() if accepted.any() else 0:.2%}")

    # compare against the score-only policy on the same split
    iso = Isotonic().fit(X[cal, 0], y[cal])
    pol = choose_policy([iso.predict(s) for s in X[cal, 0]], [int(v) for v in y[cal]], target_risk=args.budget)
    rep = measure(pol, [iso.predict(s) for s in X[test, 0]], [int(v) for v in y[test]])
    print(f"score-only policy at the same budget: coverage {rep.coverage:.1%}, "
          f"errors {rep.accepted_errors}/{rep.accepted}")

    path = risk_model.save(args.out)
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
