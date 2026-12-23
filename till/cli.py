"""Command line entry point.

  python3 -m till.cli run  --receipts data/demo/receipts --statement data/demo/statement.csv --out ledger.json
  python3 -m till.cli serve --port 8000
  python3 -m till.cli policy            # refit the auto-accept policy from eval runs
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .pipeline import process
from .web import serve


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="till")
    sub = ap.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="reconcile a folder of receipt photos against a statement")
    run.add_argument("--receipts", required=True)
    run.add_argument("--statement", default=None)
    run.add_argument("--out", default="ledger.json")
    run.add_argument("--policy", default=None)
    run.add_argument("--window-days", type=int, default=4)

    srv = sub.add_parser("serve", help="open the local web UI")
    srv.add_argument("--port", type=int, default=8000)
    srv.add_argument("--folder", default=None)
    srv.add_argument("--statement", default=None)

    sub.add_parser("policy", help="refit the auto-accept policy from eval runs")

    args = ap.parse_args(argv)
    if args.cmd == "run":
        folder = Path(args.receipts)
        images = sorted(p for p in folder.glob("*") if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"})
        if not images:
            print(f"no images in {folder}", file=sys.stderr)
            return 1
        result = process(images, statement_path=args.statement, policy_path=args.policy,
                         window_days=args.window_days)
        Path(args.out).write_text(json.dumps(result, indent=1))
        summary = result["ledger"]["summary"] if result.get("ledger") else {}
        print(f"{len(result['receipts'])} receipts in {result['seconds']}s; "
              f"{len(result['review_queue'])} fields need review; ledger {summary}")
        print(f"wrote {args.out}")
        return 0
    if args.cmd == "serve":
        serve(args.port, args.folder, args.statement)
        return 0
    if args.cmd == "policy":
        from scripts.fit_policy import main as fit  # type: ignore
        sys.argv = ["fit_policy"]
        fit()
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
