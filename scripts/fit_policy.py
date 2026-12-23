"""Fit the auto-accept policy from evaluation runs and write data/policy.json.

The policy is fitted once at build time on the calibration half of the eval set and
then frozen, so a user running Till gets the same promise we report. Re-fitting on
a user's own corrections is a separate, explicit action (`till calibrate`).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from till.calibrate import Isotonic, choose_policy, measure, split_indices  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FIELDS = ["vendor", "date", "currency", "total", "tax"]


def pairs(records: list[dict]) -> tuple[list[float], list[int]]:
    scores, correct = [], []
    for r in records:
        for f in FIELDS:
            entry = r["fields"].get(f)
            if not entry or entry.get("score") is None:
                continue
            scores.append(float(entry["score"]))
            correct.append(1 if entry["correct"] else 0)
    return scores, correct


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target-risk", type=float, default=0.01)
    ap.add_argument("--alpha", type=float, default=0.1)
    ap.add_argument("--out", default=str(ROOT / "data" / "policy.json"))
    args = ap.parse_args()

    records: list[dict] = []
    for name in ("synthetic", "sroie"):
        path = ROOT / "eval" / "runs" / f"{name}.jsonl"
        if path.exists():
            records += [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    scores, correct = pairs(records)
    if len(scores) < 20:
        raise SystemExit(f"not enough evaluated fields to fit a policy ({len(scores)})")

    cal, test = split_indices(len(scores))
    cal_s = [scores[i] for i in cal]
    cal_c = [correct[i] for i in cal]
    test_s = [scores[i] for i in test]
    test_c = [correct[i] for i in test]

    iso = Isotonic().fit(cal_s, cal_c)
    cal_iso = [iso.predict(s) for s in cal_s]
    test_iso = [iso.predict(s) for s in test_s]

    policy = choose_policy(cal_iso, cal_c, target_risk=args.target_risk, alpha=args.alpha)
    report = measure(policy, test_iso, test_c)

    # compress the isotonic knots: keep the points where the value changes
    knots_x, knots_y = [], []
    for x, y in zip(iso.xs, iso.ys):
        if not knots_y or abs(y - knots_y[-1]) > 1e-6:
            knots_x.append(round(x, 6))
            knots_y.append(round(y, 6))

    blob = {
        **policy.as_dict(),
        "isotonic": {"xs": knots_x, "ys": knots_y},
        "held_out": report.as_dict(),
        "n_fields_total": len(scores),
        "source": "eval/runs/{synthetic,sroie}.jsonl",
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(blob, indent=1))
    print(json.dumps(blob, indent=1))


if __name__ == "__main__":
    main()
