"""A backtest's robustness in one score and one verdict (ADR-0054, ADR-0058).

CryptoWorld's ``backtest_report``, checked against its own output: the diagnostics of a
strategy weigh into a score from 0 to 100, and the score into a verdict: **robust**, it
passes the controls; **fragile**, mixed signals, it needs more data before any capital;
**overfit**, what it shows is most likely the search, not the market.

The weights and thresholds are a :class:`VerdictPolicy`. Two exist:

* :data:`CALIBRATED`, the default: chosen on SYNTHETIC worlds of known truth, as the policy
  that approves the most edges while staying at 5 % of false positives beyond doubt. All its
  weight goes to the permutation test of the selection: *robust* from 76 (a p-value of 1/41
  or less), *fragile* from 2 (below 0.1).
* :data:`CRYPTOWORLD`, kept for parity: the PBO (30 %), the permutation, the deflated Sharpe
  and the walk-forward (20 % each) and the trade bootstrap (10 %); *robust* from 70,
  *fragile* from 45.

What was not measured does not weigh: the weights of the rest are renormalised. Three
guardrails override the average:

* a PBO above 50 % keeps it below *robust*, above 70 % below *fragile*;
* recursive instability takes 10 % off;
* look-ahead caps it at 15 and makes it overfit, whatever the rest says.

A strategy that is not robust may have been kept out by one thing alone: its score, a PBO
that capped it, or its instability. :func:`near_miss` says which and by how much (ADR-0078),
without moving any verdict or threshold.

Numbers and codes without words: the findings are :class:`Finding` codes, and reports
phrase them in each language.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Final

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

__all__ = [
    "CALIBRATED",
    "CRYPTOWORLD",
    "DEFAULT_POLICY",
    "FRAGILE_FROM",
    "PERMUTATION_ALPHA",
    "ROBUST_FROM",
    "WEIGHTS",
    "Component",
    "Diagnostics",
    "Finding",
    "NearMiss",
    "Obstacle",
    "RobustnessVerdict",
    "Verdict",
    "VerdictPolicy",
    "WalkForwardEfficiency",
    "near_miss",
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


_MAX_SCORE: Final = 100
_SIGNIFICANT: Final = 0.05
_PBO_LOW: Final = 0.3
_PBO_HIGH: Final = 0.5
_WEAK: Final = 0.5
_STRONG: Final = 0.7


@dataclass(frozen=True, slots=True)
class VerdictPolicy:
    """How the controls weigh into a score, and from which score each verdict is given.

    Attributes:
        name: What the policy is called (``calibrated``, ``cryptoworld``).
        weights: Weight of each control; renormalised over those measured.
        robust_from: The lowest score that is *robust*.
        fragile_from: The lowest score that is *fragile*; below it, *overfit*.
        permutation_alpha: The permutation's p-value from which it adds nothing
            (``p = alpha / 2`` scores half).
        pbo_not_robust: A PBO above it caps the score at ``cap_not_robust``.
        pbo_overfit: A PBO above it caps the score at ``cap_overfit``.
        cap_not_robust: The most a strategy whose search most likely overfit can score.
        cap_overfit: The most a strategy whose search overfit beyond doubt can score.
        cap_lookahead: The most a strategy whose signals read the future can score.
        unstable_factor: What recursive instability leaves of the score.
    """

    name: str
    weights: Mapping[Component, float]
    robust_from: int
    fragile_from: int
    permutation_alpha: float = 0.10
    pbo_not_robust: float = 0.5
    pbo_overfit: float = 0.7
    cap_not_robust: int = 64
    cap_overfit: int = 44
    cap_lookahead: int = 15
    unstable_factor: float = 0.90

    def __post_init__(self) -> None:
        if set(self.weights) != set(Component):
            raise ValueError("a policy weighs every control, even if by zero")
        if any(w < 0 for w in self.weights.values()) or not math.isclose(
            sum(self.weights.values()), 1.0
        ):
            raise ValueError("the weights are not negative and add up to one")
        if not 0 < self.fragile_from < self.robust_from <= _MAX_SCORE:
            raise ValueError("0 < fragile_from < robust_from <= 100")
        if not self.cap_overfit < self.fragile_from <= self.cap_not_robust < self.robust_from:
            raise ValueError("the caps keep a strategy below the verdicts they deny")


CRYPTOWORLD: Final = VerdictPolicy(
    name="cryptoworld",
    weights=MappingProxyType(
        {
            Component.PBO: 0.30,
            Component.PERMUTATION: 0.20,
            Component.DSR: 0.20,
            Component.WALK_FORWARD: 0.20,
            Component.BOOTSTRAP: 0.10,
        }
    ),
    robust_from=70,
    fragile_from=45,
)
"""CryptoWorld's heuristic weights and thresholds (ADR-0054), kept for parity."""

CALIBRATED: Final = VerdictPolicy(
    name="calibrated",
    weights=MappingProxyType(
        {
            Component.PBO: 0.0,
            Component.DSR: 0.0,
            Component.WALK_FORWARD: 0.0,
            Component.BOOTSTRAP: 0.0,
            Component.PERMUTATION: 1.0,
        }
    ),
    robust_from=76,
    fragile_from=2,
    cap_not_robust=75,
    cap_overfit=1,
)
"""What the calibration chose on worlds of known truth (ADR-0058): ``just calibration``.

All the weight goes to the permutation test of the selection, which tells edges apart best
in those worlds: *robust* is a p-value of 1/41 or less, *fragile* one below 0.1. The other
controls are still measured and reported, and the PBO and the look-ahead still cap it.
"""

DEFAULT_POLICY: Final = CALIBRATED
"""The policy a verdict uses unless told otherwise."""

WEIGHTS: Final[Mapping[Component, float]] = DEFAULT_POLICY.weights
"""Weight of each control under the default policy; renormalised over those measured."""
ROBUST_FROM: Final = DEFAULT_POLICY.robust_from
FRAGILE_FROM: Final = DEFAULT_POLICY.fragile_from
PERMUTATION_ALPHA: Final = DEFAULT_POLICY.permutation_alpha
"""The permutation's p-value from which it adds nothing under the default policy."""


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
        policy: The weights and thresholds that gave the score and the verdict.
    """

    score: int
    verdict: Verdict
    components: Mapping[Component, float] = field(repr=False)
    weaknesses: tuple[Finding, ...]
    strengths: tuple[Finding, ...]
    policy: VerdictPolicy = field(default=DEFAULT_POLICY, repr=False)


def _clip(value: float) -> float:
    return float(max(0.0, min(1.0, value)))


def _components(
    pbo: float | None,
    dsr: float | None,
    walk: list[float],
    profit_share: float | None,
    p_value: float | None,
    *,
    alpha: float,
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
        found[Component.PERMUTATION] = _clip(1 - p_value / alpha)
    return found


def _weight(components: Mapping[Component, float], policy: VerdictPolicy) -> float:
    """The weight of the controls measured."""
    return sum(policy.weights[c] for c in components)


def _base(components: Mapping[Component, float], policy: VerdictPolicy) -> float:
    """The weighted mean of the components, from 0 to 100, before any guardrail."""
    weights = policy.weights
    weight = _weight(components, policy)
    base = sum(components[c] * weights[c] for c in components) / weight if weight > 0 else 0.0
    return base * 100


def _rounded(score: float) -> int:
    """A score as the verdict gives it: whole, from 0 to 100."""
    return round(max(0.0, min(100.0, score)))


def _score(
    components: Mapping[Component, float],
    pbo: float | None,
    *,
    leaky: bool | None,
    unstable: bool | None,
    policy: VerdictPolicy,
) -> int:
    """The weighted mean of the components, with the guardrails, from 0 to 100."""
    score = _base(components, policy)
    if pbo is not None and pbo > policy.pbo_not_robust:
        score = min(score, policy.cap_not_robust)
    if pbo is not None and pbo > policy.pbo_overfit:
        score = min(score, policy.cap_overfit)
    if unstable:
        score *= policy.unstable_factor
    if leaky:
        score = min(score, policy.cap_lookahead)
    return _rounded(score)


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
            weak=lambda v: v > _PBO_HIGH,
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
    policy: VerdictPolicy = DEFAULT_POLICY,
) -> RobustnessVerdict:
    """Weigh what each control found into a score and a verdict.

    ``None`` is a control that was not run or could not measure: it does not weigh, and
    it neither passes nor fails. The findings do not depend on the policy; the score and
    the verdict do.

    Args:
        pbo: Probability of backtest overfitting.
        dsr: Deflated Sharpe ratio.
        walk_forward: Each walk-forward run (rolling, anchored...).
        profit_share: Share of the trade bootstrap's simulations ending in profit.
        p_value: The permutation test's p-value.
        leaky: Whether a signal read the future.
        unstable: Whether an indicator depends on where its history starts.
        policy: The weights and thresholds.
    """
    walk = [run.score for run in walk_forward]
    components = _components(pbo, dsr, walk, profit_share, p_value, alpha=policy.permutation_alpha)
    score = _score(components, pbo, leaky=leaky, unstable=unstable, policy=policy)
    weaknesses, strengths = _findings(
        pbo, dsr, walk, profit_share, p_value, leaky=leaky, unstable=unstable
    )
    if leaky:
        verdict = Verdict.OVERFIT
    elif score >= policy.robust_from:
        verdict = Verdict.ROBUST
    elif score >= policy.fragile_from:
        verdict = Verdict.FRAGILE
    else:
        verdict = Verdict.OVERFIT
    return RobustnessVerdict(
        score=score,
        verdict=verdict,
        components=MappingProxyType(components),
        weaknesses=weaknesses,
        strengths=strengths,
        policy=policy,
    )


@dataclass(frozen=True, slots=True)
class Diagnostics:
    """What each control measured, before any policy weighs it.

    The inputs of :func:`robustness_verdict`, kept so that a verdict can be given again with
    another policy (the calibration does, on thousands of tests; ADR-0058).
    """

    pbo: float | None = None
    dsr: float | None = None
    walk_forward: tuple[WalkForwardEfficiency, ...] = ()
    profit_share: float | None = None
    p_value: float | None = None
    leaky: bool | None = None
    unstable: bool | None = None

    def verdict(self, policy: VerdictPolicy = DEFAULT_POLICY) -> RobustnessVerdict:
        """The score and the verdict under ``policy``."""
        return robustness_verdict(
            pbo=self.pbo,
            dsr=self.dsr,
            walk_forward=self.walk_forward,
            profit_share=self.profit_share,
            p_value=self.p_value,
            leaky=self.leaky,
            unstable=self.unstable,
            policy=policy,
        )

    def near_miss(self, policy: VerdictPolicy = DEFAULT_POLICY) -> NearMiss | None:
        """What alone kept it from *robust* under ``policy``, if one thing did."""
        return near_miss(self, policy)


class Obstacle(StrEnum):
    """What can keep a strategy from the *robust* verdict."""

    SCORE = "score"
    """The controls that weigh scored below ``robust_from``."""
    OVERFITTING = "overfitting"
    """Its PBO is above ``pbo_not_robust``, which caps any score below ``robust_from``."""
    INSTABILITY = "instability"
    """Its recursive instability alone takes its score below ``robust_from``."""


@dataclass(frozen=True, slots=True)
class NearMiss:
    """A strategy that one obstacle alone kept from *robust*, and by how much (ADR-0078).

    It moves nothing: the verdict is the one given and the thresholds stay where the
    calibration put them. Lowering a threshold after seeing a candidate fall short of it is
    the bias the gate exists to stop; the margin is reported, so that falling short by a hair
    and falling short by far read differently.

    Attributes:
        obstacle: What kept it out.
        observed: What it measured: its score, or its PBO (``None`` for its instability,
            which is a yes or a no).
        required: What *robust* asks of it: ``robust_from``, or the highest PBO that does not
            cap the score (``None`` for its instability).
    """

    obstacle: Obstacle
    observed: float | None = None
    required: float | None = None

    @property
    def gap(self) -> float | None:
        """How far it fell short, in the obstacle's own units (``None`` without a scale)."""
        if self.observed is None or self.required is None:
            return None
        if self.obstacle is Obstacle.SCORE:
            return self.required - self.observed
        return self.observed - self.required

    @property
    def gap_ratio(self) -> float | None:
        """The gap over the threshold: comparable between obstacles of different units."""
        gap = self.gap
        if gap is None or self.required is None or self.required <= 0:
            return None
        return gap / self.required


def near_miss(diagnostics: Diagnostics, policy: VerdictPolicy = DEFAULT_POLICY) -> NearMiss | None:
    """What alone kept a strategy from *robust* under ``policy``, if one thing did.

    Each obstacle would deny *robust* by itself: the score of the controls that weigh below
    ``robust_from``; a PBO above ``pbo_not_robust``, which caps any score below it; recursive
    instability, which takes the score below it. With none the strategy is robust; with two
    or more there is no single cause to point to.

    Look-ahead is no obstacle with a margin: a signal that reads the future disqualifies a
    strategy, it does not fall short of it. Nor is a score with nothing measured that weighs:
    a control that could not measure does not approve, and does not fall short by an amount
    either.

    Args:
        diagnostics: What each control measured.
        policy: The weights and thresholds the verdict was given with.

    Returns:
        The obstacle with what it measured and what *robust* asks, or ``None``: robust,
        disqualified, unmeasured or kept out by more than one obstacle.
    """
    if diagnostics.leaky:
        return None
    walk = [run.score for run in diagnostics.walk_forward]
    components = _components(
        diagnostics.pbo,
        diagnostics.dsr,
        walk,
        diagnostics.profit_share,
        diagnostics.p_value,
        alpha=policy.permutation_alpha,
    )
    if _weight(components, policy) <= 0:
        return None
    base = _base(components, policy)
    found: list[NearMiss] = []
    if (score := _rounded(base)) < policy.robust_from:
        found.append(NearMiss(Obstacle.SCORE, float(score), float(policy.robust_from)))
    if diagnostics.pbo is not None and diagnostics.pbo > policy.pbo_not_robust:
        found.append(NearMiss(Obstacle.OVERFITTING, diagnostics.pbo, policy.pbo_not_robust))
    if diagnostics.unstable and _rounded(base * policy.unstable_factor) < policy.robust_from:
        found.append(NearMiss(Obstacle.INSTABILITY))
    return found[0] if len(found) == 1 else None
