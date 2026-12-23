"""Rewrite eval/runs/*.jsonl so the stored per-field flags match the shipped rules.

`eval/report.py` already re-applies the current validator to the stored model output before
building every table, so the published numbers always describe the code that ships. The raw
run files keep whatever flags the run wrote on the day, which drifts as rules improve (date
order from locale words, currency mapping, arithmetic repair). A judge reading a run record
should see the same verdict the tables show, so this script refreshes them.

  python3 eval/refresh_runs.py            # rewrite in place, keep .bak
  python3 eval/refresh_runs.py --dry-run  # show what would change
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eval.report import RUNS, load  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", action="append")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    names = args.dataset or sorted(p.stem for p in RUNS.glob("*.jsonl"))
    for name in names:
        raw = [json.loads(l) for l in (RUNS / f"{name}.jsonl").read_text().splitlines() if l.strip()]
        before = {(r["id"], f): r["fields"][f]["correct"] for r in raw for f in r["fields"]}
        fresh = load(name)
        after = {(r["id"], f): r["fields"][f]["correct"] for r in fresh for f in r["fields"]}
        changed = [(k, before[k], after.get(k)) for k in before if before[k] != after.get(k)]
        print(f"{name}: {len(fresh)} records, {len(changed)} field flags change")
        for k, b, a in changed[:10]:
            print(f"   {k[0]}/{k[1]}: {b} -> {a}")
        if args.dry_run or not changed:
            continue
        (RUNS / f"{name}.jsonl.bak").write_text((RUNS / f"{name}.jsonl").read_text())
        with (RUNS / f"{name}.jsonl").open("w") as fh:
            for r in fresh:
                fh.write(json.dumps(r) + "\n")


if __name__ == "__main__":
    main()
