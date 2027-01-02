"""The verdict's weights and thresholds, chosen on what they approve and reject (ADR-0058).

A policy (:class:`~investinglab.analytics.validation.verdict.VerdictPolicy`) makes two
errors: it calls *robust* what has no edge (a false positive) and fails to call *robust*
what does (a miss). Both are measured on tests whose truth is known, null worlds and worlds
with memory, and the policy is chosen as a test is (Neyman and Pearson):

* **robust** is a test at level 5 %: among the weights on a grid of the simplex, and for each
  the lowest threshold whose false positive rate stays at or below 5 % *beyond doubt* (the
  upper end of its Wilson interval) in every group (each budget and procedure), the one
  that approves the most tests with an edge worth finding;
* **fragile** weighs both errors alike: the threshold below *robust* where the share of edges
  that pass minus the share of null tests that pass is largest (Youden's J).

The guardrails stay rules, not weights: a PBO above 0.5 keeps a strategy below *robust*,
above 0.7 below *fragile*, and a look-ahead makes it *overfit*.

Everything here is vectorised over thousands of tests, and gives the same scores as
:func:`~investinglab.analytics.validation.verdict.robustness_verdict` one by one.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import TYPE_CHECKING, Final

import numpy as np

from investinglab.analytics.validation.significance import wilson_interval
from investinglab.analytics.validation.verdict import (
    CRYPTOWORLD,
    Component,
    Verdict,
    VerdictPolicy,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from numpy.typing import NDArray

    from investinglab.analytics.validation.significance import Interval
    from investinglab.analytics.validation.verdict import Diagnostics

__all__ = [
    "DEFAULT_STEP",
    "FALSE_POSITIVE_LIMIT",
    "CalibratedPolicy",
    "DiagnosticArrays",
    "Rate",
    "calibrate",
    "null_tests_needed",
    "relative_caps",
    "weight_grid",
]

FALSE_POSITIVE_LIMIT: Final = 0.05
"""The most a verdict may approve without edge (the plan's 5 %), beyond doubt."""
DEFAULT_STEP: Final = 0.05
"""Step of the weight grid: 10 626 weightings of the five controls."""
_SCORES: Final = 101
_Z: Final = 1.959963984540054
"""The normal quantile of a two-sided 95 % interval."""
_ORDER: Final = (
    Component.PBO,
    Component.DSR,
    Component.WALK_FORWARD,
    Component.BOOTSTRAP,
    Component.PERMUTATION,
)
"""The order the scalar verdict adds the components in (the sums must match to the bit)."""


@dataclass(frozen=True, slots=True)
class Rate:
    """How many tests a verdict approved out of how many.

    Attributes:
        tested: Tests.
        approved: Tests called *robust*.
    """

    tested: int
    approved: int

    @property
    def rate(self) -> float:
        """The share approved (``NaN`` without tests)."""
        return self.approved / self.tested if self.tested else float("nan")

    def interval(self, confidence: float = 0.95) -> Interval | None:
        """The share with its Wilson interval (``None`` without tests)."""
        return wilson_interval(self.approved, self.tested, confidence=confidence)


@dataclass(frozen=True, slots=True)
class DiagnosticArrays:
    """What each control measured in many tests, column by column (``NaN``: not measured).

    Attributes:
        pbo: Probability of backtest overfitting.
        dsr: Deflated Sharpe ratio.
        walk: The walk-forward's part of the score (its mean over runs).
        profit_share: Share of the trade bootstrap ending in profit.
        p_value: The permutation test's p-value.
        leaky: Whether a signal read the future.
        unstable: Whether an indicator depends on where its history starts.
    """

    pbo: NDArray[np.float64]
    dsr: NDArray[np.float64]
    walk: NDArray[np.float64]
    profit_share: NDArray[np.float64]
    p_value: NDArray[np.float64]
    leaky: NDArray[np.bool_]
    unstable: NDArray[np.bool_]

    @classmethod
    def of(cls, diagnostics: Sequence[Diagnostics]) -> DiagnosticArrays:
        """The columns of ``diagnostics``."""

        def column(values: Sequence[float | None]) -> NDArray[np.float64]:
            return np.array([np.nan if v is None else v for v in values], dtype=np.float64)

        walks = [[run.score for run in d.walk_forward] for d in diagnostics]
        return cls(
            pbo=column([d.pbo for d in diagnostics]),
            dsr=column([d.dsr for d in diagnostics]),
            walk=column([float(np.mean(w)) if w else None for w in walks]),
            profit_share=column([d.profit_share for d in diagnostics]),
            p_value=column([d.p_value for d in diagnostics]),
            leaky=np.array([bool(d.leaky) for d in diagnostics], dtype=np.bool_),
            unstable=np.array([bool(d.unstable) for d in diagnostics], dtype=np.bool_),
        )

    def __len__(self) -> int:
        return int(self.pbo.size)

    def components(self, alpha: float) -> dict[Component, NDArray[np.float64]]:
        """Each control's part, from 0 to 1, as the scalar verdict computes it."""
        return {
            Component.PBO: np.clip(1 - self.pbo, 0.0, 1.0),
            Component.DSR: np.clip(self.dsr, 0.0, 1.0),
            Component.WALK_FORWARD: self.walk,
            Component.BOOTSTRAP: np.clip(self.profit_share, 0.0, 1.0),
            Component.PERMUTATION: np.clip(1 - self.p_value / alpha, 0.0, 1.0),
        }

    def base(self, policy: VerdictPolicy) -> NDArray[np.float64]:
        """The weighted mean of the measured components, times 100, before any guardrail."""
        parts = self.components(policy.permutation_alpha)
        terms, weights = [], []
        for component in _ORDER:
            part = parts[component]
            measured = ~np.isnan(part)
            w = policy.weights[component]
            terms.append(np.where(measured, np.where(measured, part, 0.0) * w, 0.0))
            weights.append(np.where(measured, w, 0.0))
        total, weight = _sum(terms), _sum(weights)
        safe = np.where(weight > 0, weight, 1.0)
        found: NDArray[np.float64] = np.where(weight > 0, total / safe, 0.0) * 100
        return found

    def scores(self, policy: VerdictPolicy) -> NDArray[np.int64]:
        """Each test's score under ``policy``: the scalar verdict's, to the point."""
        score = self.base(policy)
        measured = ~np.isnan(self.pbo)
        score = np.where(
            measured & (self.pbo > policy.pbo_not_robust),
            np.minimum(score, policy.cap_not_robust),
            score,
        )
        score = np.where(
            measured & (self.pbo > policy.pbo_overfit),
            np.minimum(score, policy.cap_overfit),
            score,
        )
        score = np.where(self.unstable, score * policy.unstable_factor, score)
        score = np.where(self.leaky, np.minimum(score, policy.cap_lookahead), score)
        found: NDArray[np.int64] = np.round(np.clip(score, 0.0, 100.0)).astype(np.int64)
        return found

    def verdicts(self, policy: VerdictPolicy) -> NDArray[np.str_]:
        """Each test's verdict under ``policy``."""
        score = self.scores(policy)
        found: NDArray[np.str_] = np.where(
            self.leaky,
            Verdict.OVERFIT.value,
            np.where(
                score >= policy.robust_from,
                Verdict.ROBUST.value,
                np.where(
                    score >= policy.fragile_from, Verdict.FRAGILE.value, Verdict.OVERFIT.value
                ),
            ),
        )
        return found

    def robust(self, policy: VerdictPolicy) -> NDArray[np.bool_]:
        """Whether each test is called *robust* under ``policy``."""
        found: NDArray[np.bool_] = self.verdicts(policy) == Verdict.ROBUST.value
        return found


def _sum(terms: Sequence[NDArray[np.float64]]) -> NDArray[np.float64]:
    """Python's ``sum`` of floats, element by element: Neumaier's compensated sum.

    Since Python 3.12 ``sum`` compensates the rounding of each addition; the scalar verdict
    adds with it, so a score that lands on a half rounds the same way here. A term of zero
    (a control not measured) changes nothing, as leaving it out would not.
    """
    total = np.zeros_like(terms[0])
    compensation = np.zeros_like(terms[0])
    for term in terms:
        added = total + term
        compensation += np.where(
            np.abs(total) >= np.abs(term), (total - added) + term, (term - added) + total
        )
        total = added
    found: NDArray[np.float64] = np.where(
        (compensation != 0) & np.isfinite(compensation), total + compensation, total
    )
    return found


def weight_grid(step: float = DEFAULT_STEP) -> NDArray[np.float64]:
    """Every weighting of the five controls on a grid of ``step`` (rows add up to one).

    Raises:
        ValueError: A step that does not divide one.
    """
    parts = round(1 / step)
    if parts < 1 or not np.isclose(parts * step, 1.0):
        raise ValueError(f"the step must divide one, got {step}")
    rows = [
        counts
        for counts in itertools.product(range(parts + 1), repeat=len(_ORDER) - 1)
        if sum(counts) <= parts
    ]
    grid = np.array([(*counts, parts - sum(counts)) for counts in rows], dtype=np.float64)
    found: NDArray[np.float64] = grid / parts
    return found


def relative_caps(policy: VerdictPolicy) -> VerdictPolicy:
    """``policy`` with its caps just below the verdicts they deny."""
    return replace(
        policy, cap_not_robust=policy.robust_from - 1, cap_overfit=policy.fragile_from - 1
    )


def _policy(weights: NDArray[np.float64], robust_from: int, fragile_from: int) -> VerdictPolicy:
    return relative_caps(
        replace(
            CRYPTOWORLD,
            name="calibrated",
            weights=MappingProxyType(
                {c: round(float(w), 6) for c, w in zip(_ORDER, weights, strict=True)}
            ),
            robust_from=robust_from,
            fragile_from=fragile_from,
            cap_not_robust=robust_from - 1,
            cap_overfit=min(fragile_from, robust_from - 1) - 1,
        )
    )


def _upper(approved: NDArray[np.int64], tested: int, z: float = _Z) -> NDArray[np.float64]:
    """The upper end of the Wilson interval of ``approved / tested``, for many counts."""
    p = approved / tested
    centre = p + z**2 / (2 * tested)
    spread = z * np.sqrt(p * (1 - p) / tested + z**2 / (4 * tested**2))
    found: NDArray[np.float64] = (centre + spread) / (1 + z**2 / tested)
    return found


def null_tests_needed(limit: float = FALSE_POSITIVE_LIMIT) -> int:
    """How many null tests a group needs to show a rate at or below ``limit`` beyond doubt.

    With none approved, the upper end of the 95 % Wilson interval is ``z² / (n + z²)``: it
    reaches 5 % at 73 tests. A group with fewer can never show it, whatever the policy.

    Raises:
        ValueError: A limit outside (0, 1).
    """
    if not 0 < limit < 1:
        raise ValueError("the limit is a rate between 0 and 1")
    return max(1, math.ceil(_Z**2 * (1 - limit) / limit))


def _passing(
    score: NDArray[np.int64], eligible: NDArray[np.bool_], mask: NDArray[np.bool_]
) -> NDArray[np.int64]:
    """How many tests in ``mask`` would pass each threshold from 0 to 100."""
    counts = np.bincount(score[mask & eligible], minlength=_SCORES)
    found: NDArray[np.int64] = np.cumsum(counts[::-1])[::-1]
    return found


@dataclass(frozen=True, slots=True)
class CalibratedPolicy:
    """The policy the calibration chose, and what it approved where it was chosen.

    Attributes:
        policy: The weights and thresholds.
        power: The tests with an edge worth finding it calls *robust*.
        false_positives: The null tests it calls *robust*, in each group.
    """

    policy: VerdictPolicy
    power: Rate
    false_positives: tuple[Rate, ...]


def calibrate(
    diagnostics: DiagnosticArrays,
    *,
    null: NDArray[np.bool_],
    edge: NDArray[np.bool_],
    groups: Sequence[NDArray[np.bool_]],
    limit: float = FALSE_POSITIVE_LIMIT,
    step: float = DEFAULT_STEP,
) -> CalibratedPolicy:
    """Choose the weights and thresholds that approve the most edges at a 5 % level.

    For each weighting of the grid, *robust* starts at the lowest score whose false positive
    rate stays at or below ``limit`` beyond doubt (the upper end of its 95 % Wilson interval)
    in every group of null tests; the weighting that then approves the most ``edge`` tests
    wins, its threshold raised as far as it keeps them all. Ties go to the fewest false
    positives, then to the weighting closest to equal weights: no control weighs more than
    the data asks. *Fragile* then starts where the share of edges that pass minus that of null
    tests that pass is largest (Youden's J), below *robust*.

    Args:
        diagnostics: What each control measured in every test.
        null: The tests without edge.
        edge: The tests with an edge worth finding.
        groups: Subsets within which the limit must hold (each budget and procedure).
        limit: The most the verdict may approve without edge.
        step: Step of the weight grid.

    Raises:
        ValueError: No null or no edge tests, no group, a group with too few null tests to
            show the limit beyond doubt (:func:`null_tests_needed`), or no weighting whose
            rate can stay below the limit.
    """
    if not null.any() or not edge.any():
        raise ValueError("the calibration needs null tests and tests with an edge")
    if not groups:
        raise ValueError("the limit must hold in at least one group")
    sizes = [int((null & group).sum()) for group in groups]
    needed = null_tests_needed(limit)
    if min(sizes) < needed:
        raise ValueError(
            f"every group needs {needed} null tests to show {limit:.0%} beyond doubt; "
            f"group {sizes.index(min(sizes))} has {min(sizes)}"
        )
    pbo = diagnostics.pbo
    eligible_robust = ~diagnostics.leaky & ~(~np.isnan(pbo) & (pbo > CRYPTOWORLD.pbo_not_robust))
    eligible_fragile = ~diagnostics.leaky & ~(~np.isnan(pbo) & (pbo > CRYPTOWORLD.pbo_overfit))
    grid = weight_grid(step)
    uniform = np.full(len(_ORDER), 1 / len(_ORDER))
    best: tuple[tuple[int, int, float], int, NDArray[np.float64]] | None = None
    for weights in grid:
        probe = _policy(weights, robust_from=100, fragile_from=1)
        score = np.clip(np.round(_guarded(diagnostics, probe)), 0, 100).astype(np.int64)
        feasible = np.ones(_SCORES, dtype=np.bool_)
        alarms = np.zeros(_SCORES, dtype=np.int64)
        for group, size in zip(groups, sizes, strict=True):
            passing = _passing(score, eligible_robust, null & group)
            feasible &= _upper(passing, size) <= limit
            alarms += passing
        feasible[0] = False
        if not feasible.any():
            continue
        hits = _passing(score, eligible_robust, edge)
        lowest = int(np.argmax(feasible))
        # As many edges as the lowest threshold allowed, with as few false positives as that
        # leaves: the highest threshold that still approves them all.
        threshold = int(np.flatnonzero(hits == hits[lowest])[-1])
        key = (
            int(hits[threshold]),
            -int(alarms[threshold]),
            -float(np.abs(weights - uniform).sum()),
        )
        if best is None or key > best[0]:
            best = (key, threshold, weights)
    if best is None:
        raise ValueError(f"no weighting keeps the false positive rate below {limit:.0%}")
    _, robust_from, weights = best
    probe = _policy(weights, robust_from=robust_from, fragile_from=1)
    score = np.clip(np.round(_guarded(diagnostics, probe)), 0, 100).astype(np.int64)
    found = _passing(score, eligible_fragile, edge) / int(edge.sum())
    false = _passing(score, eligible_fragile, null) / int(null.sum())
    youden = (found - false)[1:robust_from]
    fragile_from = int(np.argmax(youden)) + 1
    policy = _policy(weights, robust_from=robust_from, fragile_from=fragile_from)
    robust = diagnostics.robust(policy)
    return CalibratedPolicy(
        policy=policy,
        power=Rate(tested=int(edge.sum()), approved=int((robust & edge).sum())),
        false_positives=tuple(
            Rate(tested=size, approved=int((robust & null & group).sum()))
            for group, size in zip(groups, sizes, strict=True)
        ),
    )


def _guarded(diagnostics: DiagnosticArrays, policy: VerdictPolicy) -> NDArray[np.float64]:
    """The score before rounding, with the instability and look-ahead guardrails only.

    The PBO caps are left out: in the search they are rules on who may pass, not on the
    score, so that the threshold they sit below can move.
    """
    score = diagnostics.base(policy)
    score = np.where(diagnostics.unstable, score * policy.unstable_factor, score)
    found: NDArray[np.float64] = np.where(
        diagnostics.leaky, np.minimum(score, policy.cap_lookahead), score
    )
    return found
