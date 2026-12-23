"""End-to-end: photos in, reconciled ledger out.

The pipeline is deliberately linear and auditable:

    photo -> VisionPsy2 -> per-field confidence -> deterministic validation
          -> accept / review decision -> reconciliation -> ledger JSON

Nothing in the middle is allowed to change a number without leaving a trace: a
repair is recorded as an issue with the original value kept next to it.
"""

from __future__ import annotations

import csv
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .calibrate import Isotonic, Policy
from . import risk as risk_module
from .extract import Extraction, extract
from .match import Ledger, ReceiptRecord, StatementLine, reconcile
from .model import ModelServer
from .validate import Issue, Validation, validate

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_POLICY = ROOT / "data" / "policy.json"


@dataclass
class ReviewItem:
    receipt_id: str
    path: str
    field: str
    model_value: Any
    score: float
    reason: str


@dataclass
class ReceiptResult:
    id: str
    path: str
    fields: dict[str, Any]
    confidence: dict[str, float]
    issues: list[dict[str, Any]]
    arithmetic_ok: bool
    seconds: float
    raw_text: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_policy(path: str | Path | None = None) -> tuple[Policy | None, Isotonic | None]:
    """Policy file written by scripts/fit_policy.py: thresholds + isotonic knots."""
    p = Path(path or DEFAULT_POLICY)
    if not p.exists():
        return None, None
    blob = json.loads(p.read_text())
    policy = Policy(threshold=blob["threshold"], target_risk=blob["target_risk"],
                    alpha=blob["alpha"], cal_coverage=blob.get("cal_coverage", 0.0),
                    cal_upper_bound=blob.get("cal_error_upper_bound", 1.0),
                    n_cal=blob.get("n_calibration", 0))
    iso = Isotonic(xs=blob["isotonic"]["xs"], ys=blob["isotonic"]["ys"])
    return policy, iso


def review_decision(result: ReceiptResult, policy: Policy | None, iso: Isotonic | None,
                    risk_model: "risk_module.RiskModel | None" = None) -> list[ReviewItem]:
    """Fields that should not be auto-accepted.

    A failed deterministic check always goes to review. Otherwise the fitted risk model decides,
    using the model score, the validator verdict, whether the receipt's arithmetic closed, and
    which field it is. Without a risk model we fall back to the calibrated score policy, and
    without that to flagging only what the rules caught.
    """
    items: list[ReviewItem] = []
    issue_paths = {i["path"] for i in result.issues}
    flat = {k: v for k, v in result.fields.items() if not isinstance(v, list)}
    for i, item in enumerate(result.fields.get("items") or []):
        for k, v in item.items():
            flat[f"items.{i}.{k}"] = v
    for path, value in flat.items():
        score = result.confidence.get(path)
        reason = None
        if path in issue_paths:
            reason = next(i["detail"] for i in result.issues if i["path"] == path)
        elif score is None:
            reason = "no confidence available for this field"
        elif risk_model is not None and path.split(".")[0] in risk_module.FIELDS:
            # the risk model is fitted on the five receipt-level fields; line items have no
            # per-field labels yet, so they are only reviewed when a rule caught them
            field_name = path.split(".")[0]
            features = risk_module.field_features(score, False, result.arithmetic_ok, field_name)
            p_wrong = risk_model.risk(features)
            if p_wrong > risk_model.budget:
                reason = (f"estimated {p_wrong:.1%} chance this field is wrong "
                          f"(budget {risk_model.budget:.0%})")
        elif policy is not None:
            calibrated = iso.predict(score) if iso else score
            if not policy.accepts(calibrated):
                reason = f"confidence below the auto-accept threshold ({score:.3f})"
        if reason:
            items.append(ReviewItem(result.id, result.path, path, value, score or 0.0, reason))
    return items


def process(
    image_paths: Iterable[str | Path],
    statement_path: str | Path | None = None,
    policy_path: str | Path | None = None,
    server: ModelServer | None = None,
    window_days: int = 4,
) -> dict[str, Any]:
    paths = [Path(p) for p in image_paths]
    policy, iso = load_policy(policy_path)
    risk_model = risk_module.load()
    own_server = server is None
    server = server or ModelServer().start()
    results: list[ReceiptResult] = []
    started = time.time()
    try:
        for path in paths:
            t0 = time.time()
            ex: Extraction = extract(server, path)
            val: Validation = validate(ex.fields, ex.confidence, ex.raw_text)
            results.append(ReceiptResult(
                id=path.stem, path=str(path), fields=val.fields, confidence=ex.confidence,
                issues=[asdict(i) for i in val.issues], arithmetic_ok=val.arithmetic_ok,
                seconds=round(time.time() - t0, 2), raw_text=ex.raw_text,
            ))
    finally:
        if own_server:
            server.stop()

    review: list[ReviewItem] = []
    for r in results:
        review.extend(review_decision(r, policy, iso, risk_model))

    ledger: Ledger | None = None
    if statement_path:
        lines = read_statement(statement_path)
        receipts = [
            ReceiptRecord(id=r.id, vendor=r.fields.get("vendor"), date=r.fields.get("date"),
                          total=r.fields.get("total"), currency=r.fields.get("currency"), path=r.path)
            for r in results
        ]
        ledger = reconcile(receipts, lines, window_days=window_days)

    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "device": {"cores": __import__("os").cpu_count()},
        "policy": policy.as_dict() if policy else None,
        "receipts": [r.as_dict() for r in results],
        "review_queue": [asdict(i) for i in review],
        "ledger": None if ledger is None else {
            "summary": ledger.summary(),
            "matches": [asdict(m) for m in ledger.matches],
            "unmatched_receipts": ledger.unmatched_receipts,
            "unmatched_lines": ledger.unmatched_lines,
            "duplicates": ledger.duplicates,
        },
        "seconds": round(time.time() - started, 1),
    }


def read_statement(path: str | Path) -> list[StatementLine]:
    lines: list[StatementLine] = []
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for i, row in enumerate(reader, start=1):
            amount = row.get("amount") or row.get("Amount") or "0"
            lines.append(StatementLine(
                id=f"L{i:03d}",
                date=(row.get("date") or row.get("Date") or "").strip() or None,
                description=(row.get("description") or row.get("Description") or "").strip(),
                amount=float(str(amount).replace(",", "")),
                currency=(row.get("currency") or row.get("Currency") or "").strip() or None,
            ))
    return lines
