"""Risk of being wrong, per field, from evidence we already have.

The evaluation showed the model's token confidence ranks errors but does not separate them
cleanly enough to certify a tight error budget on its own. But by the time a field reaches
the review decision, Till knows more than the score:

  * whether the deterministic validator flagged that field,
  * whether the receipt's arithmetic closed,
  * which field it is (dates and totals behave differently from vendors and tax),
  * the model's own score.

A small logistic model over those features, fitted on one half of the evaluation set and
measured on the other, separates far better than the score alone: at a 2% error budget it
auto-accepts about 57% of fields where the score alone accepted none, and the top quarter
of fields by predicted risk are wrong 0% of the time. No extra inference is involved.

The weights are shipped in data/risk_model.json and refitted by scripts/fit_risk.py.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import numpy as np

FIELDS = ["vendor", "date", "currency", "total", "tax"]
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATH = ROOT / "data" / "risk_model.json"


def field_features(score: float, has_issue: bool, arithmetic_ok: bool, field: str) -> list[float]:
    return [float(score), 1.0 if has_issue else 0.0, 1.0 if arithmetic_ok else 0.0] + [
        1.0 if field == f else 0.0 for f in FIELDS
    ]


@dataclass
class RiskModel:
    w: list[float]
    b: float
    mu: list[float]
    sd: list[float]
    budget: float = 0.02
    n_fit: int = 0

    def risk(self, features: Iterable[float]) -> float:
        x = np.asarray(list(features), dtype=float)
        mu, sd = np.asarray(self.mu), np.asarray(self.sd)
        z = float(((x - mu) / sd) @ np.asarray(self.w) + self.b)
        p_correct = 1.0 / (1.0 + math.exp(-z))
        return 1.0 - p_correct

    def needs_review(self, features: Iterable[float]) -> bool:
        return self.risk(features) > self.budget

    def as_dict(self) -> dict[str, Any]:
        return {"w": self.w, "b": self.b, "mu": self.mu, "sd": self.sd,
                "budget": self.budget, "n_fit": self.n_fit, "fields": FIELDS}

    @classmethod
    def from_dict(cls, blob: dict[str, Any]) -> "RiskModel":
        return cls(w=list(blob["w"]), b=float(blob["b"]), mu=list(blob["mu"]), sd=list(blob["sd"]),
                   budget=float(blob.get("budget", 0.02)), n_fit=int(blob.get("n_fit", 0)))

    def save(self, path: str | Path | None = None) -> Path:
        p = Path(path or DEFAULT_PATH)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.as_dict(), indent=1))
        return p


def load(path: str | Path | None = None) -> RiskModel | None:
    p = Path(path or DEFAULT_PATH)
    if not p.exists():
        return None
    return RiskModel.from_dict(json.loads(p.read_text()))


class Logistic:
    """Plain gradient descent; the dataset is tiny, so this is plenty and dependency-light."""

    def __init__(self, l2: float = 1e-3, lr: float = 0.5, epochs: int = 4000) -> None:
        self.l2, self.lr, self.epochs = l2, lr, epochs
        self.w = np.zeros(1)
        self.b = 0.0
        self.mu = np.zeros(1)
        self.sd = np.ones(1)

    def fit(self, X: np.ndarray, y: np.ndarray) -> "Logistic":
        self.mu, self.sd = X.mean(axis=0), X.std(axis=0) + 1e-9
        Z = (X - self.mu) / self.sd
        n, d = Z.shape
        self.w, self.b = np.zeros(d), 0.0
        for _ in range(self.epochs):
            p = 1.0 / (1.0 + np.exp(-(Z @ self.w + self.b)))
            self.w -= self.lr * (Z.T @ (p - y) / n + self.l2 * self.w)
            self.b -= self.lr * float(np.mean(p - y))
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        Z = (X - self.mu) / self.sd
        return 1.0 / (1.0 + np.exp(-(Z @ self.w + self.b)))

    def to_risk_model(self, budget: float, n_fit: int) -> RiskModel:
        return RiskModel(w=[float(v) for v in self.w], b=float(self.b),
                         mu=[float(v) for v in self.mu], sd=[float(v) for v in self.sd],
                         budget=budget, n_fit=n_fit)
