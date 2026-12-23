"""Re-run validation over stored model output, without re-running the model.

Useful when a rule improves (date order from locale words, currency from the statement,
arithmetic repairs): the model's raw text and per-field confidence are already on disk,
so a rule change can be measured in seconds instead of hours.

  python3 eval/revalidate.py --dataset sroie
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from till.extract import _coerce, find_json_object  # noqa: E402
from till.validate import validate  # noqa: E402
from eval.run_eval import field_correct  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "eval" / "runs"
FIELDS = ["vendor", "date", "currency", "total", "tax"]


def revalidate(records: list[dict]) -> list[dict]:
    out = []
    for r in records:
        found = find_json_object(r.get("raw_text") or "")
        if not found:
            continue
        try:
            payload = json.loads(found[0])
        except json.JSONDecodeError:
            continue
        fields = _coerce(payload)
        val = validate(fields, r.get("confidence") or {}, r.get("raw_text") or "")
        before = {f: r["fields"][f]["correct"] for f in FIELDS if f in r["fields"]}
        after = {}
        for f in FIELDS:
            if f not in r["fields"]:
                continue
            ok = field_correct(f, val.fields.get(f), r["fields"][f]["truth"],
                               day_first=True if r.get("kind") == "sroie" else None)
            if ok is not None:
                after[f] = ok
        out.append({"id": r["id"], "before": before, "after": after,
                    "issues": [i.kind for i in val.issues], "arithmetic_ok": val.arithmetic_ok})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="sroie")
    args = ap.parse_args()
    path = RUNS / f"{args.dataset}.jsonl"
    records = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    rows = revalidate(records)

    print(f"== {args.dataset}: {len(rows)} receipts revalidated from stored output\n")
    print(f"{'field':10} {'before':>8} {'after':>8}  delta")
    for f in FIELDS:
        b = [r["before"][f] for r in rows if f in r["before"]]
        a = [r["after"][f] for r in rows if f in r["after"]]
        if not b:
            continue
        print(f"{f:10} {sum(b)/len(b):>7.1%} {sum(a)/len(a):>7.1%}  {sum(a)/len(a) - sum(b)/len(b):+.1%}")
    fixed = [r["id"] for r in rows if any(r["after"].get(f) and not r["before"].get(f) for f in FIELDS)]
    broke = [r["id"] for r in rows if any(r["before"].get(f) and not r["after"].get(f) for f in FIELDS)]
    print(f"\nreceipts improved: {len(fixed)} {fixed[:6]}")
    print(f"receipts made worse: {len(broke)} {broke[:6]}")


if __name__ == "__main__":
    main()
