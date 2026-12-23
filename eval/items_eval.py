"""Per-line-item evaluation, from the stored runs, with no extra inference.

Every run record already keeps the model's confidence for each line-item field
(`items.0.line_total`, `items.1.unit_price`, ...), because the extractor flattens the
JSON into dotted paths. What was missing was a per-item correctness label, so line items
could only be reported as a count ("150 of 151 lines matched").

This script matches predicted lines to true lines, labels every predicted item field
correct or wrong, and then measures the same two things the field-level report measures:

  * how often a line-item field is wrong at all,
  * how well the model's score separates right from wrong, and what a risk model that
    also knows the field kind and whether the validator complained buys you.

  python3 eval/items_eval.py                  # print the tables
  python3 eval/items_eval.py --out RESULTS-ITEMS.md
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eval.report import RUNS, load  # noqa: E402
from eval.run_eval import norm_text  # noqa: E402
from till.risk import Logistic  # noqa: E402
from till.validate import parse_amount  # noqa: E402

ITEM_KEYS = ["description", "qty", "unit_price", "line_total"]
SETS = ["synthetic", "hard"]  # SROIE annotates company/date/total only, so it has no line truth
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def truth_items(name: str, rid: str) -> list[dict]:
    """Ground-truth lines for one receipt, read from the dataset's own manifest."""
    folder = DATA / ("synthetic" if name == "synthetic" else "hard")
    manifest = json.loads((folder / "manifest.json").read_text())
    for r in manifest["receipts"]:
        if r["id"] == rid:
            return (r.get("truth") or {}).get("items") or []
    sidecar = folder / "receipts" / f"{rid}.json"
    if sidecar.exists():
        return (json.loads(sidecar.read_text()) or {}).get("items") or []
    return []


def _same_desc(a, b) -> bool:
    da, db = norm_text(a), norm_text(b)
    return bool(da and db and (da == db or da in db or db in da))


def _same_num(a, b) -> bool:
    x, y = parse_amount(a), parse_amount(b)
    return x is not None and y is not None and abs(x - y) <= 0.011


def match_items(pred: list[dict], truth: list[dict]) -> list[tuple[int, int, float]]:
    """Greedy one-to-one match, same rule the field report uses, returning the pairs."""
    remaining = list(range(len(truth)))
    pairs = []
    for i, p in enumerate(pred):
        best, best_score = None, 0.0
        for j in remaining:
            t = truth[j]
            score = (1.0 if _same_desc(p.get("description"), t.get("description")) else 0.0)
            score += 0.5 if _same_num(p.get("line_total"), t.get("line_total")) else 0.0
            if score > best_score:
                best, best_score = j, score
        if best is not None and best_score >= 0.5:
            pairs.append((i, best, best_score))
            remaining.remove(best)
    return pairs


def rows_for(name: str) -> tuple[list[dict], dict]:
    """One row per (receipt, predicted item, field) that the model produced a score for."""
    rows: list[dict] = []
    stats = {"receipts": 0, "pred_lines": 0, "truth_lines": 0, "matched": 0, "spurious": 0, "missed": 0}
    for r in load(name):
        pred = r.get("fields_model", {}).get("items") or []
        truth = truth_items(name, r["id"])
        conf = r.get("confidence") or {}
        issues = {i.get("path") for i in r.get("issues", [])}
        pairs = match_items(pred, truth)
        matched_pred = {i for i, _, _ in pairs}
        stats["receipts"] += 1
        stats["pred_lines"] += len(pred)
        stats["truth_lines"] += len(truth)
        stats["matched"] += len(pairs)
        stats["spurious"] += len(pred) - len(pairs)
        stats["missed"] += len(truth) - len(pairs)

        for i, j, mscore in pairs:
            t = truth[j]
            for key in ITEM_KEYS:
                pv, tv = pred[i].get(key), t.get(key)
                if pv is None and tv is None:
                    continue
                if key == "description":
                    ok = _same_desc(pv, tv)
                else:
                    ok = _same_num(pv, tv)
                rows.append({"set": name, "id": r["id"], "item": i, "key": key,
                             "score": conf.get(f"items.{i}.{key}"),
                             "correct": bool(ok), "spurious": False,
                             "has_issue": any(p == f"items.{i}.{key}" or p == f"items.{i}"
                                              for p in issues),
                             "arithmetic_ok": bool(r.get("arithmetic_ok"))})
        # a line the model produced that no true line explains: every field of it is wrong
        for i in range(len(pred)):
            if i in matched_pred:
                continue
            for key in ITEM_KEYS:
                if pred[i].get(key) is None:
                    continue
                rows.append({"set": name, "id": r["id"], "item": i, "key": key,
                             "score": conf.get(f"items.{i}.{key}"), "correct": False,
                             "spurious": True,
                             "has_issue": any(p == f"items.{i}.{key}" or p == f"items.{i}"
                                              for p in issues),
                             "arithmetic_ok": bool(r.get("arithmetic_ok"))})
    return rows, stats


def features(row: dict) -> list[float]:
    return [float(row["score"] or 0.0), 1.0 if row["has_issue"] else 0.0,
            1.0 if row["arithmetic_ok"] else 0.0, 1.0 if row["spurious"] else 0.0] + [
        1.0 if row["key"] == k else 0.0 for k in ITEM_KEYS]


def coverage(risk: np.ndarray, labels: np.ndarray, budget: float) -> tuple[float, float]:
    keep = risk <= budget
    if not keep.any():
        return 0.0, 0.0
    return float(keep.mean()), float(1.0 - labels[keep].mean())


def build_report() -> str:
    all_rows: list[dict] = []
    stats_all: dict[str, dict] = {}
    for name in SETS:
        rows, stats = rows_for(name)
        all_rows.extend(rows)
        stats_all[name] = stats

    lines = ["# Line items, field by field", "",
             "Generated by `eval/items_eval.py` from the stored runs. No extra inference: the per-item",
             "confidence the extractor records was already on disk, but only the counts were reported.", ""]

    lines += ["| set | receipts | true lines | lines read | matched | spurious | missed |",
              "|---|---|---|---|---|---|---|"]
    for name in SETS:
        s = stats_all[name]
        lines.append(f"| {name} | {s['receipts']} | {s['truth_lines']} | {s['pred_lines']} | "
                     f"{s['matched']} | {s['spurious']} | {s['missed']} |")
    lines.append("")

    lines += ["## Accuracy of each line-item field (matched lines)", "",
              "| field | n | correct | accuracy | median score | median score when wrong |",
              "|---|---|---|---|---|---|"]
    for key in ITEM_KEYS:
        sel = [r for r in all_rows if r["key"] == key and not r["spurious"]]
        if not sel:
            continue
        ok = sum(1 for r in sel if r["correct"])
        scores_ok = [r["score"] for r in sel if r["correct"] and r["score"] is not None]
        scores_bad = [r["score"] for r in sel if not r["correct"] and r["score"] is not None]
        med_ok = f"{np.median(scores_ok):.3f}" if scores_ok else "-"
        med_bad = f"{np.median(scores_bad):.3f}" if scores_bad else "-"
        lines.append(f"| {key} | {len(sel)} | {ok} | {100 * ok / len(sel):.1f}% | {med_ok} | {med_bad} |")
    lines.append("")

    scored = [r for r in all_rows if r["score"] is not None]
    labels = np.array([1 if r["correct"] else 0 for r in scored], dtype=float)
    raw = np.array([float(r["score"]) for r in scored], dtype=float)
    feats = np.array([features(r) for r in scored], dtype=float)

    order = np.arange(len(scored))
    fit_idx, hold_idx = order[order % 2 == 0], order[order % 2 == 1]
    model = Logistic(l2=1e-2).fit(feats[fit_idx], labels[fit_idx])
    risk = 1.0 - model.predict(feats[hold_idx])

    lines += ["## Auto-accept on line items (held-out half)", "",
              f"{len(scored)} scored item fields, {int(labels.sum())} correct, "
              f"{len(hold_idx)} in the held-out half. 'Score only' accepts a field when the model's own "
              "confidence clears the budget's cut; 'risk model' adds the validator's verdict, whether the "
              "receipt's arithmetic closed, whether the line has no counterpart in the true receipt, and "
              "which item field it is.", "",
              "| error budget | score only: accepted | error rate | risk model: accepted | error rate |",
              "|---|---|---|---|---|"]
    for budget in (0.01, 0.02, 0.05, 0.10):
        # score only: threshold on the score, chosen on the fit half
        best_t, best_cov = 1.0, 0.0
        for t in sorted(set(raw[fit_idx])):
            keep = raw[fit_idx] >= t
            if keep.any() and (1.0 - labels[fit_idx][keep].mean()) <= budget and keep.mean() > best_cov:
                best_t, best_cov = t, keep.mean()
        # no threshold on the fit half met the budget: accept nothing rather than break the promise
        acc_s = (raw[hold_idx] >= best_t) if best_cov > 0 else np.zeros(len(hold_idx), dtype=bool)
        cov_s = float(acc_s.mean())
        err_s = float(1.0 - labels[hold_idx][acc_s].mean()) if acc_s.any() else 0.0
        cov_r, err_r = coverage(risk, labels[hold_idx], budget)
        lines.append(f"| {int(budget * 100)}% | {100 * cov_s:.1f}% | {100 * err_s:.1f}% | "
                     f"{100 * cov_r:.1f}% | {100 * err_r:.1f}% |")
    lines.append("")

    lines += ["## What this says", "",
              "Line items are the weakest part of the extraction and the least covered by the field-level "
              "policy, which is why they are measured separately here. A line the model invented is always "
              "wrong, so those are counted as wrong rather than ignored; a true line it never read cannot be "
              "auto-accepted at all and is reported as a miss in the first table.", ""]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    text = build_report()
    print(text)
    if args.out:
        Path(args.out).write_text(text)
        print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()
