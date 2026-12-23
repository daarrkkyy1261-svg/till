"""Turning raw model confidence into a promise about the auto-accepted fields.

Two steps, both standard and both cheap:

1. Calibration. Token probabilities are not probabilities of being right. We fit a
   monotone (isotonic) map from raw score to observed accuracy on a calibration
   split, so a score of 0.9 means "about 90% of fields that looked like this were
   right" rather than "the model felt strongly".

2. Risk-bounded selection. We pick the lowest score we are willing to auto-accept
   such that the upper end of a one-sided binomial confidence bound on the error
   rate among auto-accepted fields stays at or below the target. Everything below
   it goes to the review queue. This is conformal risk control in its simplest
   form: the guarantee is about the *accepted* set, not about the model.

The result is a number a user can act on: "accepting 78% of fields automatically
at a 1% error budget" instead of "the model is 96% accurate".
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Sequence


# ---------------------------------------------------------------------------
# Isotonic regression (pool adjacent violators)
# ---------------------------------------------------------------------------
@dataclass
class Isotonic:
    xs: list[float] = field(default_factory=list)
    ys: list[float] = field(default_factory=list)

    def fit(self, scores: Sequence[float], labels: Sequence[int]) -> "Isotonic":
        pairs = sorted(zip(scores, labels), key=lambda p: p[0])
        xs = [p[0] for p in pairs]
        ys = [float(p[1]) for p in pairs]
        weights = [1.0] * len(ys)
        i = 0
        while i < len(ys) - 1:
            if ys[i] > ys[i + 1]:
                total_w = weights[i] + weights[i + 1]
                merged = (ys[i] * weights[i] + ys[i + 1] * weights[i + 1]) / total_w
                ys[i : i + 2] = [merged]
                weights[i : i + 2] = [total_w]
                xs[i : i + 2] = [(xs[i] + xs[i + 1]) / 2]
                if i > 0:
                    i -= 1
            else:
                i += 1
        self.xs, self.ys = xs, ys
        return self

    def predict(self, score: float) -> float:
        if not self.xs:
            return score
        if score <= self.xs[0]:
            return self.ys[0]
        if score >= self.xs[-1]:
            return self.ys[-1]
        lo, hi = 0, len(self.xs) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self.xs[mid] <= score:
                lo = mid
            else:
                hi = mid
        span = self.xs[hi] - self.xs[lo]
        if span <= 0:
            return self.ys[lo]
        w = (score - self.xs[lo]) / span
        return self.ys[lo] * (1 - w) + self.ys[hi] * w


# ---------------------------------------------------------------------------
# Binomial bounds
# ---------------------------------------------------------------------------
def _binom_cdf(k: int, n: int, p: float) -> float:
    if p <= 0.0:
        return 1.0
    if p >= 1.0:
        return 0.0 if k < n else 1.0
    total = 0.0
    for i in range(0, k + 1):
        total += math.comb(n, i) * (p ** i) * ((1 - p) ** (n - i))
    return min(1.0, total)


def clopper_pearson_upper(errors: int, n: int, alpha: float = 0.1) -> float:
    """One-sided upper confidence bound on the error rate (exact, via bisection)."""
    if n == 0:
        return 1.0
    if errors >= n:
        return 1.0
    lo, hi = errors / n, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        # P(X <= errors | p=mid) should equal alpha at the bound
        if _binom_cdf(errors, n, mid) > alpha:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# ---------------------------------------------------------------------------
# Threshold selection
# ---------------------------------------------------------------------------
@dataclass
class Policy:
    threshold: float
    target_risk: float
    alpha: float
    cal_coverage: float
    cal_upper_bound: float
    n_cal: int

    def accepts(self, score: float) -> bool:
        return score >= self.threshold

    def as_dict(self) -> dict[str, float]:
        return {
            "threshold": round(self.threshold, 6),
            "target_risk": self.target_risk,
            "alpha": self.alpha,
            "cal_coverage": round(self.cal_coverage, 4),
            "cal_error_upper_bound": round(self.cal_upper_bound, 4),
            "n_calibration": self.n_cal,
        }


def choose_policy(scores: Sequence[float], correct: Sequence[int], target_risk: float = 0.01,
                  alpha: float = 0.1) -> Policy:
    """Largest coverage whose accepted-set error upper bound stays within target."""
    pairs = sorted(zip(scores, correct), key=lambda p: -p[0])
    n = len(pairs)
    best: Policy | None = None
    errors = 0
    for i, (score, ok) in enumerate(pairs, start=1):
        errors += 0 if ok else 1
        upper = clopper_pearson_upper(errors, i, alpha)
        if upper <= target_risk:
            best = Policy(threshold=score, target_risk=target_risk, alpha=alpha,
                          cal_coverage=i / n, cal_upper_bound=upper, n_cal=n)
    if best is None:
        # even the single most confident field cannot meet the budget: accept nothing
        top = pairs[0][0] if pairs else 1.0
        best = Policy(threshold=top + 1e-9, target_risk=target_risk, alpha=alpha,
                      cal_coverage=0.0, cal_upper_bound=1.0, n_cal=n)
    return best


@dataclass
class CoverageReport:
    n: int
    accepted: int
    coverage: float
    accepted_errors: int
    accepted_error_rate: float
    reviewed: int
    reviewed_errors: int

    def as_dict(self) -> dict[str, float]:
        return {
            "fields": self.n,
            "auto_accepted": self.accepted,
            "coverage": round(self.coverage, 4),
            "errors_in_accepted": self.accepted_errors,
            "error_rate_in_accepted": round(self.accepted_error_rate, 4),
            "sent_to_review": self.reviewed,
            "errors_in_review": self.reviewed_errors,
        }


def measure(policy: Policy, scores: Sequence[float], correct: Sequence[int]) -> CoverageReport:
    accepted = errors = reviewed = reviewed_errors = 0
    for score, ok in zip(scores, correct):
        if policy.accepts(score):
            accepted += 1
            errors += 0 if ok else 1
        else:
            reviewed += 1
            reviewed_errors += 0 if ok else 1
    n = len(scores)
    return CoverageReport(
        n=n,
        accepted=accepted,
        coverage=accepted / n if n else 0.0,
        accepted_errors=errors,
        accepted_error_rate=errors / accepted if accepted else 0.0,
        reviewed=reviewed,
        reviewed_errors=reviewed_errors,
    )


def split_indices(n: int, frac: float = 0.5) -> tuple[list[int], list[int]]:
    """Deterministic interleaved split so both halves see every vendor/receipt kind."""
    cal = [i for i in range(n) if i % 2 == 0]
    test = [i for i in range(n) if i % 2 == 1]
    return cal, test
