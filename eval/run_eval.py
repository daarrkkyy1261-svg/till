"""Run VisionPsy2 over a dataset and record every field, its confidence, and whether it was right.

Chunked on purpose: a 850M model on a single CPU core takes 20-40 s per receipt, so
the runner appends one JSON line per receipt and skips what it has already done.

  python3 eval/run_eval.py --dataset synthetic --limit 4
  python3 eval/run_eval.py --dataset sroie --limit 4
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from till.extract import extract  # noqa: E402
from till.model import ModelServer  # noqa: E402
from till.validate import normalize_currency, normalize_date, parse_amount, validate  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "eval" / "runs"


def norm_text(s: str | None) -> str:
    return " ".join((s or "").lower().replace(".", " ").replace(",", " ").split())


def field_correct(name: str, predicted, truth, day_first: bool | None = None) -> bool | None:
    if truth is None:
        return None  # not annotated in this dataset (SROIE has no currency or tax) -> not scored
    if name == "total":
        p, t = parse_amount(predicted), parse_amount(truth)
        if p is None or t is None:
            return False
        return abs(p - t) <= 0.011
    if name == "tax":
        if truth in (None, "", 0) and predicted in (None, "", 0):
            return True
        p, t = parse_amount(predicted), parse_amount(truth)
        if p is None or t is None:
            return p == t
        return abs(p - t) <= 0.011
    if name == "date":
        p, _ = normalize_date(predicted, day_first=day_first)
        t, _ = normalize_date(truth, day_first=day_first)
        return p is not None and p == t
    if name == "currency":
        p, _ = normalize_currency(predicted)
        return (p or "").upper() == (truth or "").upper()
    return norm_text(str(predicted)) == norm_text(str(truth))


def item_scores(pred_items: list[dict], truth_items: list[dict]) -> dict:
    """Greedy one-to-one matching of predicted lines to true lines by description+amount."""
    remaining = list(range(len(truth_items)))
    matched, wrong_amount = 0, 0
    for p in pred_items:
        best, best_score = None, 0.0
        for j in remaining:
            t = truth_items[j]
            desc_p, desc_t = norm_text(p.get("description")), norm_text(t.get("description"))
            same_desc = desc_p == desc_t or (desc_p and desc_t and (desc_p in desc_t or desc_t in desc_p))
            amt_p, amt_t = parse_amount(p.get("line_total")), parse_amount(t.get("line_total"))
            amt_ok = amt_p is not None and amt_t is not None and abs(amt_p - amt_t) <= 0.011
            score = (1.0 if same_desc else 0.0) + (0.5 if amt_ok else 0.0)
            if score > best_score:
                best, best_score = j, score
        if best is not None and best_score >= 0.5:
            t = truth_items[best]
            amt_p, amt_t = parse_amount(p.get("line_total")), parse_amount(t.get("line_total"))
            if amt_p is not None and amt_t is not None and abs(amt_p - amt_t) <= 0.011:
                matched += 1
            else:
                wrong_amount += 1
            remaining.remove(best)
    return {
        "truth_items": len(truth_items),
        "pred_items": len(pred_items),
        "items_matched": matched,
        "items_wrong_amount": wrong_amount,
        "items_missed": len(remaining),
    }


def load_done(path: Path) -> set[str]:
    if not path.exists():
        return set()
    done = set()
    for line in path.read_text(errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            done.add(json.loads(line)["id"])
        except (json.JSONDecodeError, KeyError):
            continue  # a line torn by an interrupted run is skipped, not fatal
    return done


def synthetic_tasks(dataset_dir: Path) -> list[dict]:
    manifest = json.loads((dataset_dir / "manifest.json").read_text())
    tasks = []
    for r in manifest["receipts"]:
        tasks.append({
            "id": r["id"],
            "image": str(dataset_dir / "receipts" / f"{r['id']}.png"),
            "truth": r["truth"],
            "kind": "synthetic",
            "degradation": r["truth"].get("degradation"),
        })
    dup = manifest.get("duplicate_receipt")
    if dup and (dataset_dir / "receipts" / f"{dup}.png").exists():
        truth = json.loads((dataset_dir / "receipts" / f"{dup}.json").read_text())
        tasks.append({"id": dup, "image": str(dataset_dir / "receipts" / f"{dup}.png"),
                      "truth": truth, "kind": "synthetic", "degradation": truth.get("degradation")})
    return tasks


def sroie_tasks(dataset_dir: Path, limit: int) -> list[dict]:
    rows = [json.loads(l) for l in (dataset_dir / "metadata.jsonl").read_text().splitlines()]
    tasks = []
    for row in rows[:limit]:
        gt = json.loads(row["ground_truth"])["gt_parse"]
        image = dataset_dir / row["file_name"]
        if not image.exists():
            continue
        tasks.append({
            "id": row["file_name"].replace(".jpg", ""),
            "image": str(image),
            "truth": {"vendor": gt.get("company"), "date": gt.get("date"), "total": gt.get("total"),
                      "currency": None, "tax": None, "items": []},
            "kind": "sroie",
            "degradation": "real-scan",
        })
    return tasks


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="synthetic", choices=["synthetic", "sroie"])
    ap.add_argument("--data-dir", default=None)
    ap.add_argument("--limit", type=int, default=4)
    ap.add_argument("--out", default=None)
    ap.add_argument("--sroie-limit", type=int, default=40, help="how many SROIE images to consider")
    args = ap.parse_args()

    data_dir = Path(args.data_dir or (ROOT / "data" / ("synthetic" if args.dataset == "synthetic" else "sroie")))
    out = Path(args.out or (RESULTS / f"{args.dataset}.jsonl"))
    out.parent.mkdir(parents=True, exist_ok=True)
    done = load_done(out)

    if args.dataset == "synthetic":
        tasks = synthetic_tasks(data_dir)
    else:
        tasks = sroie_tasks(data_dir, args.sroie_limit)
    todo = [t for t in tasks if t["id"] not in done][: args.limit]
    if not todo:
        print(f"nothing to do; {len(done)} already in {out}")
        return

    started = time.time()
    server = ModelServer().start()
    with open(out, "a") as fh:
        for n, task in enumerate(todo):
            # the server's resident memory creeps up over long batches; a reload costs ~2 s
            if n and n % 6 == 0:
                server.stop()
                server = ModelServer().start()
            t0 = time.time()
            try:
                ex = extract(server, task["image"])
            except Exception as exc:  # the server can die on a very long receipt; restart and retry once
                print(f"{task['id']} retry after {type(exc).__name__}: {exc}")
                server.stop()
                server = ModelServer().start()
                ex = extract(server, task["image"])
            val = validate(ex.fields, ex.confidence, ex.raw_text)
            truth = task["truth"]
            fields = {}
            for name in ("vendor", "date", "currency", "total", "tax"):
                ok = field_correct(name, val.fields.get(name), truth.get(name),
                                   day_first=True if task["kind"] == "sroie" else None)
                if ok is not None:
                    fields[name] = {"score": ex.confidence.get(name), "correct": bool(ok),
                                    "predicted": val.fields.get(name), "truth": truth.get(name)}
            items = item_scores(val.fields.get("items") or [], truth.get("items") or [])
            record = {
                "id": task["id"],
                "kind": task["kind"],
                "degradation": task["degradation"],
                "image": task["image"],
                "seconds": round(time.time() - t0, 2),
                "json_ok": ex.json_ok,
                "error": ex.error,
                "fields_model": ex.fields,
                "fields": fields,
                "items": items,
                "arithmetic_ok": val.arithmetic_ok,
                "issues": [{"path": i.path, "kind": i.kind, "detail": i.detail} for i in val.issues],
                "raw_text": ex.raw_text[:4000],
                "confidence": ex.confidence,
            }
            fh.write(json.dumps(record) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
            print(f"{task['id']} {record['seconds']}s fields={ {k: v['correct'] for k, v in fields.items()} } "
                  f"items={items['items_matched']}/{items['truth_items']} arith={val.arithmetic_ok}")
        server.stop()
    print(f"done {len(todo)} in {round(time.time()-started,1)}s -> {out}")


if __name__ == "__main__":
    main()
