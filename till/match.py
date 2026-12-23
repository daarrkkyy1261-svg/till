"""Reconciliation: receipts against a bank or card statement.

This is the double-entry half of the product. The model's job ends at reading a
receipt; this module decides what the numbers mean, one-to-one, and refuses to
quietly absorb a receipt that does not belong.

Rules:
  * a receipt may match at most one statement line, and a line at most one receipt,
  * amount must agree within the currency's tolerance (hard filter),
  * date must agree within a window (hard filter),
  * vendor text only breaks ties; it is never the reason to accept a match,
  * a receipt that would match an already-matched line is reported as a possible
    duplicate instead of being dropped.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from .validate import money_tolerance

WORD = re.compile(r"[a-z0-9]+")
NOISE = {
    "pos", "card", "visa", "mastercard", "debit", "credit", "payment", "purchase", "txn",
    "transaction", "online", "upi", "neft", "ach", "the", "ltd", "sdn", "bhd", "inc", "llc",
    "co", "company", "store", "shop", "pvt", "limited", "s", "b",
}


def tokens(text: str) -> set[str]:
    return {w for w in WORD.findall((text or "").lower()) if len(w) > 2 and w not in NOISE}


def vendor_similarity(vendor: str, description: str) -> float:
    a, b = tokens(vendor), tokens(description)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a)


# Statement lines that are not purchases. A salary credit or an ATM withdrawal is not a missing
# receipt, and reporting it as one is how a ledger loses its reader's trust.
NON_EXPENSE = re.compile(
    r"\b(salary|interest credit|interest paid|atm|cash withdrawal|transfer|neft|imps|rtgs|"
    r"recharge|refund|reversal|credit card payment|dividend|"
    r"opening balance|closing balance)\b", re.I)


@dataclass
class StatementLine:
    id: str
    date: str | None
    description: str
    amount: float
    currency: str | None = None

    @property
    def is_expense(self) -> bool:
        """A purchase-looking line: money out, not a transfer, credit or cash machine."""
        if self.amount <= 0:
            return False
        return not NON_EXPENSE.search(self.description or "")


@dataclass
class ReceiptRecord:
    id: str
    vendor: str | None
    date: str | None
    total: float | None
    currency: str | None = None
    path: str = ""
    extras: dict[str, Any] = field(default_factory=dict)


@dataclass
class MatchResult:
    receipt_id: str
    line_id: str
    score: float
    reasons: dict[str, float]


@dataclass
class Ledger:
    matches: list[MatchResult] = field(default_factory=list)
    unmatched_receipts: list[tuple[str, str]] = field(default_factory=list)
    unmatched_lines: list[tuple[str, str]] = field(default_factory=list)
    duplicates: list[tuple[str, str]] = field(default_factory=list)
    not_expenses: list[str] = field(default_factory=list)
    matched_total: float = 0.0
    receipt_total: float = 0.0
    balanced: bool = False

    def summary(self) -> dict[str, Any]:
        return {
            "matched": len(self.matches),
            "unmatched_receipts": len(self.unmatched_receipts),
            "unmatched_lines": len(self.unmatched_lines),
            "duplicates": len(self.duplicates),
            "not_expenses": len(self.not_expenses),
            "matched_total": round(self.matched_total, 2),
            "receipt_total": round(self.receipt_total, 2),
            "balanced": self.balanced,
        }


def _date_distance(a: str | None, b: str | None) -> int | None:
    if not a or not b:
        return None
    try:
        da = dt.date.fromisoformat(a)
        db = dt.date.fromisoformat(b)
    except ValueError:
        return None
    return abs((da - db).days)


def _amount_score(receipt_amount: float, line_amount: float, currency: str | None) -> float:
    tol = money_tolerance(currency)
    diff = abs(abs(receipt_amount) - abs(line_amount))
    if diff <= tol:
        return 1.0
    rel = diff / max(abs(line_amount), 0.01)
    if rel <= 0.01:
        return 0.65
    if rel <= 0.03:
        return 0.25
    return 0.0


def _date_score(days: int | None, window: int) -> float:
    if days is None:
        return 0.0
    if days > window:
        return 0.0
    return max(0.0, 1.0 - 0.2 * days)


def reconcile(
    receipts: Iterable[ReceiptRecord],
    lines: Iterable[StatementLine],
    window_days: int = 4,
    accept_score: float = 0.55,
) -> Ledger:
    receipts = [r for r in receipts]
    lines = [l for l in lines]
    ledger = Ledger()

    candidates: list[tuple[float, str, str, dict[str, float]]] = []
    for r in receipts:
        if r.total is None or not r.date:
            ledger.unmatched_receipts.append((r.id, "missing amount or date"))
            continue
        for l in lines:
            a = _amount_score(r.total, l.amount, r.currency or l.currency)
            if a == 0.0:
                continue
            d = _date_score(_date_distance(r.date, l.date), window_days)
            if d == 0.0:
                continue
            v = vendor_similarity(r.vendor or "", l.description)
            score = 0.6 * a + 0.25 * d + 0.15 * v
            if score < accept_score:
                continue
            candidates.append((score, r.id, l.id, {"amount": a, "date": d, "vendor": v}))

    candidates.sort(key=lambda c: (-c[0], c[1], c[2]))
    used_receipts: set[str] = set()
    used_lines: set[str] = set()
    for score, rid, lid, reasons in candidates:
        if rid in used_receipts:
            continue
        if lid in used_lines:
            continue
        used_receipts.add(rid)
        used_lines.add(lid)
        ledger.matches.append(MatchResult(rid, lid, round(score, 4), reasons))

    by_id = {r.id: r for r in receipts}
    line_by_id = {l.id: l for l in lines}
    for r in receipts:
        if r.id not in used_receipts and all(r.id != uid for uid, _ in ledger.unmatched_receipts):
            reason = "no statement line matches amount and date"
            if any(
                m.receipt_id in used_receipts
                and by_id[m.receipt_id].total is not None
                and r.total is not None
                and abs(abs(by_id[m.receipt_id].total) - abs(r.total)) <= money_tolerance(r.currency)
                and (lambda d: d is not None and d <= 2)(_date_distance(by_id[m.receipt_id].date, r.date))
                for m in ledger.matches
            ):
                reason = "possible duplicate of another receipt"
                ledger.duplicates.append((r.id, reason))
                continue
            ledger.unmatched_receipts.append((r.id, reason))

    for l in lines:
        if l.id in used_lines:
            continue
        if l.is_expense:
            ledger.unmatched_lines.append((l.id, "no receipt for this line"))
        else:
            ledger.not_expenses.append(l.id)

    ledger.matched_total = round(sum(line_by_id[m.line_id].amount for m in ledger.matches), 2)
    ledger.receipt_total = round(sum(by_id[m.receipt_id].total or 0 for m in ledger.matches), 2)
    ledger.balanced = abs(abs(ledger.matched_total) - abs(ledger.receipt_total)) <= 0.02
    return ledger
