"""A backtest's robustness in one score and one verdict (ADR-0054).

CryptoWorld's ``backtest_report``, checked against its own output: the diagnostics of a
strategy weigh into a score from 0 to 100, and the score into a verdict:

* **robust** from 70: it passes the controls;
* **fragile** from 45: mixed signals, it needs more data before any capital;
* **overfit** below: what it shows is most likely the search, not the market.

The weights favour the tests specific to overfitting and edge: the PBO (30 %), the
permutation, the deflated Sharpe and the walk-forward (20 % each), the trade bootstrap
(10 %), which a lucky streak can inflate. What was not measured does not weigh: the
weights of the rest are renormalised. Three guardrails override the average:

* a PBO above 50 % caps the score at 64 (never robust), above 70 % at 44 (overfit);
* recursive instability takes 10 % off;
* look-ahead caps it at 15 and makes it overfit, whatever the rest says.

Numbers and codes without words: the findings are :class:`Finding` codes, and reports
phrase them in each language.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Final

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

__all__ = [
    "FRAGILE_FROM",
    "PERMUTATION_ALPHA",
    "ROBUST_FROM",
    "WEIGHTS",
    "Component",
    "Finding",
    "RobustnessVerdict",
    "Verdict",
    "WalkForwardEfficiency",
    "robustness_verdict",
]


class Verdict(StrEnum):
    """What the controls say of a strategy."""

    ROBUST = "robust"
    FRAGILE = "fragile"
    OVERFIT = "overfit"


class Component(StrEnum):
    """A control that weighs in the score."""

    PBO = "pbo"
    DSR = "dsr"
    WALK_FORWARD = "walk_forward"
    BOOTSTRAP = "bootstrap"
    PERMUTATION = "permutation"


class Finding(StrEnum):
    """What a control found: a weakness or a strength."""

    LOOKAHEAD = "lookahead"
    HIGH_PBO = "high_pbo"
    LOW_PBO = "low_pbo"
    LOW_DSR = "low_dsr"
    SOLID_DSR = "solid_dsr"
    LOW_WALK_FORWARD = "low_walk_forward"
    CONSISTENT_WALK_FORWARD = "consistent_walk_forward"
    NOT_SIGNIFICANT = "not_significant"
    SIGNIFICANT = "significant"
    UNLIKELY_PROFIT = "unlikely_profit"
    RECURSIVE_INSTABILITY = "recursive_instability"


WEIGHTS: Final[Mapping[Component, float]] = MappingProxyType(
    {
        Component.PBO: 0.30,
        Component.PERMUTATION: 0.20,
        Component.DSR: 0.20,
        Component.WALK_FORWARD: 0.20,
        Component.BOOTSTRAP: 0.10,
    }
)
"""Weight of each control; renormalised over those measured."""

ROBUST_FROM: Final = 70
FRAGILE_FROM: Final = 45
PERMUTATION_ALPHA: Final = 0.10
"""The permutation's p-value from which it adds nothing (``p = 0.05`` scores half)."""

_SIGNIFICANT: Final = 0.05
_PBO_NOT_ROBUST: Final = 0.5
_PBO_OVERFIT: Final = 0.7
_PBO_LOW: Final = 0.3
_CAP_NOT_ROBUST: Final = 64.0
_CAP_OVERFIT: Final = 44.0
_CAP_LOOKAHEAD: Final = 15.0
_UNSTABLE_FACTOR: Final = 0.90
_WEAK: Final = 0.5
_STRONG: Final = 0.7


@dataclass(frozen=True, slots=True)
class WalkForwardEfficiency:
    """A walk-forward's out-of-sample performance against its in-sample one.

    Attributes:
        efficiency: Mean out-of-sample Sharpe over mean in-sample Sharpe.
        out_of_sample_sharpe: Mean out-of-sample Sharpe ratio.
    """

    efficiency: float
    out_of_sample_sharpe: float

    @property
    def score(self) -> float:
        """Its part of the score: the efficiency, nothing if it loses out of sample."""
        return _clip(self.efficiency) if self.out_of_sample_sharpe > 0 else 0.0


@dataclass(frozen=True, slots=True)
class RobustnessVerdict:
    """The score and the verdict of a strategy, with what decided them.

    Attributes:
        score: From 0 to 100.
        verdict: Robust, fragile or overfit.
        components: The part of each control measured, from 0 to 1, before the weights.
        weaknesses: What failed, the most important first.
        strengths: What passed.
    """

    score: int
    verdict: Verdict
    components: Mapping[Component, float] = field(repr=False)
    weaknesses: tuple[Finding, ...]
    strengths: tuple[Finding, ...]


def _clip(value: float) -> float:
    return float(max(0.0, min(1.0, value)))


def _components(
    pbo: float | None,
    dsr: float | None,
    walk: list[float],
    profit_share: float | None,
    p_value: float | None,
) -> dict[Component, float]:
    """The part of each control measured, in CryptoWorld's order (the sums follow it)."""
    found: dict[Component, float] = {}
    if pbo is not None:
        found[Component.PBO] = _clip(1 - pbo)
    if dsr is not None:
        found[Component.DSR] = _clip(dsr)
    if walk:
        found[Component.WALK_FORWARD] = float(np.mean(walk))
    if profit_share is not None:
        found[Component.BOOTSTRAP] = _clip(profit_share)
    if p_value is not None:
        found[Component.PERMUTATION] = _clip(1 - p_value / PERMUTATION_ALPHA)
    return found


def _score(
    components: Mapping[Component, float],
    pbo: float | None,
    *,
    leaky: bool | None,
    unstable: bool | None,
) -> int:
    """The weighted mean of the components, with the guardrails, from 0 to 100."""
    weight = sum(WEIGHTS[c] for c in components)
    base = sum(components[c] * WEIGHTS[c] for c in components) / weight if weight > 0 else 0.0
    score = base * 100
    if pbo is not None and pbo > _PBO_NOT_ROBUST:
        score = min(score, _CAP_NOT_ROBUST)
    if pbo is not None and pbo > _PBO_OVERFIT:
        score = min(score, _CAP_OVERFIT)
    if unstable:
        score *= _UNSTABLE_FACTOR
    if leaky:
        score = min(score, _CAP_LOOKAHEAD)
    return round(max(0.0, min(100.0, score)))


def _graded(
    value: float | None,
    *,
    weak: Callable[[float], bool],
    strong: Callable[[float], bool],
    findings: tuple[Finding, Finding],
) -> tuple[list[Finding], list[Finding]]:
    """A control's weakness or strength, if it was measured and is either."""
    if value is None:
        return [], []
    if weak(value):
        return [findings[0]], []
    return [], [findings[1]] if strong(value) else []


def _findings(
    pbo: float | None,
    dsr: float | None,
    walk: list[float],
    profit_share: float | None,
    p_value: float | None,
    *,
    leaky: bool | None,
    unstable: bool | None,
) -> tuple[tuple[Finding, ...], tuple[Finding, ...]]:
    """What failed (the most important first) and what passed."""
    graded = [
        _graded(
            pbo,
            weak=lambda v: v > _PBO_NOT_ROBUST,
            strong=lambda v: v <= _PBO_LOW,
            findings=(Finding.HIGH_PBO, Finding.LOW_PBO),
        ),
        _graded(
            dsr,
            weak=lambda v: v < _WEAK,
            strong=lambda v: v >= _STRONG,
            findings=(Finding.LOW_DSR, Finding.SOLID_DSR),
        ),
        _graded(
            float(np.mean(walk)) if walk else None,
            weak=lambda v: v < _WEAK,
            strong=lambda v: v >= _STRONG,
            findings=(Finding.LOW_WALK_FORWARD, Finding.CONSISTENT_WALK_FORWARD),
        ),
        _graded(
            p_value,
            weak=lambda v: v >= _SIGNIFICANT,
            strong=lambda _: True,
            findings=(Finding.NOT_SIGNIFICANT, Finding.SIGNIFICANT),
        ),
    ]
    weaknesses = [Finding.LOOKAHEAD] if leaky else []
    strengths = []
    for weak, strong in graded:
        weaknesses += weak
        strengths += strong
    if profit_share is not None and profit_share < _WEAK:
        weaknesses.append(Finding.UNLIKELY_PROFIT)
    if unstable:
        weaknesses.append(Finding.RECURSIVE_INSTABILITY)
    return tuple(weaknesses), tuple(strengths)


def robustness_verdict(
    *,
    pbo: float | None = None,
    dsr: float | None = None,
    walk_forward: Sequence[WalkForwardEfficiency] = (),
    profit_share: float | None = None,
    p_value: float | None = None,
    leaky: bool | None = None,
    unstable: bool | None = None,
) -> RobustnessVerdict:
    """Weigh what each control found into a score and a verdict.

    ``None`` is a control that was not run or could not measure: it does not weigh, and
    it neither passes nor fails.

    Args:
        pbo: Probability of backtest overfitting.
        dsr: Deflated Sharpe ratio.
        walk_forward: Each walk-forward run (rolling, anchored...).
        profit_share: Share of the trade bootstrap's simulations ending in profit.
        p_value: The permutation test's p-value.
        leaky: Whether a signal read the future.
        unstable: Whether an indicator depends on where its history starts.
    """
    walk = [run.score for run in walk_forward]
    components = _components(pbo, dsr, walk, profit_share, p_value)
    score = _score(components, pbo, leaky=leaky, unstable=unstable)
    weaknesses, strengths = _findings(
        pbo, dsr, walk, profit_share, p_value, leaky=leaky, unstable=unstable
    )
    if leaky:
        verdict = Verdict.OVERFIT
    elif score >= ROBUST_FROM:
        verdict = Verdict.ROBUST
    elif score >= FRAGILE_FROM:
        verdict = Verdict.FRAGILE
    else:
        verdict = Verdict.OVERFIT
    return RobustnessVerdict(
        score=score,
        verdict=verdict,
        components=MappingProxyType(components),
        weaknesses=weaknesses,
        strengths=strengths,
    )
