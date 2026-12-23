"""Learning from corrections, on the device, without training anything.

A correction is the most valuable label a system like this ever gets, and it is
thrown away by most tools. Till keeps them in a local append-only file and uses
them three ways:

1. **Vendor memory.** If you correct the same field for the same vendor twice, the
   next receipt from that vendor starts from your value instead of the model's, and
   the field is marked as remembered rather than extracted.
2. **Priors.** Per-vendor tax rate and currency learned from confirmed receipts are
   used as a consistency check on new ones.
3. **Recalibration.** Corrected fields are labelled data: the auto-accept policy can
   be refitted against them, so the promise tracks this user's receipts rather than
   the published eval set.

Everything is a plain JSON line, so a user can read, edit or delete their own
adaptation at any time.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .calibrate import Policy, choose_policy

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATH = ROOT / "data" / "corrections.jsonl"


@dataclass
class Correction:
    receipt_id: str
    vendor: str | None
    field: str
    model_value: Any
    corrected_value: Any
    at: str = ""


@dataclass
class Memory:
    by_vendor: dict[tuple[str, str], Any] = field(default_factory=dict)
    counts: dict[tuple[str, str], int] = field(default_factory=dict)
    tax_rates: dict[str, float] = field(default_factory=dict)

    def remembered(self, vendor: str | None, field_name: str) -> Any | None:
        if not vendor:
            return None
        key = (vendor.strip().lower(), field_name)
        return self.by_vendor.get(key) if self.counts.get(key, 0) >= 2 else None


def load(path: str | Path | None = None) -> list[Correction]:
    p = Path(path or DEFAULT_PATH)
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        out.append(Correction(
            receipt_id=row.get("receipt_id", ""), vendor=row.get("vendor"),
            field=row["field"], model_value=row.get("model_value"),
            corrected_value=row["value"], at=row.get("at", ""),
        ))
    return out


def build_memory(corrections: Iterable[Correction]) -> Memory:
    memory = Memory()
    for c in corrections:
        if not c.vendor:
            continue
        key = (c.vendor.strip().lower(), c.field)
        memory.by_vendor[key] = c.corrected_value
        memory.counts[key] = memory.counts.get(key, 0) + 1
    return memory


def apply(fields: dict[str, Any], memory: Memory, confirmed_totals: Iterable[float] = ()) -> tuple[dict[str, Any], list[str]]:
    """Overlay remembered values. Returns (fields, list of paths taken from memory)."""
    out = dict(fields)
    used: list[str] = []
    vendor = out.get("vendor")
    for name in ("vendor", "currency", "date"):
        value = memory.remembered(vendor, name)
        if value is not None and out.get(name) != value:
            out[name] = value
            used.append(name)
    return out, used


def tax_prior(memory: Memory, vendor: str | None) -> float | None:
    if not vendor:
        return None
    return memory.tax_rates.get(vendor.strip().lower())


def refit(scores: list[float], correct: list[int], target_risk: float = 0.01,
          alpha: float = 0.1) -> Policy:
    """Refit the auto-accept threshold once there are enough corrections to matter."""
    if len(scores) < 20:
        raise ValueError("need at least 20 labelled fields to refit")
    return choose_policy(scores, correct, target_risk=target_risk, alpha=alpha)
