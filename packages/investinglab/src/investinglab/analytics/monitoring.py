"""Whether live calls hit as often as they promised, or fall short beyond luck (ADR-0070).

CryptoWorld's ``PredictionMonitoringUseCase``. A model promises a hit rate, the one it
measured out of sample; once it calls bars live, the outcomes arrive later. The question is
whether the hits fall short of the promise **by more than chance allows**. CryptoWorld answers
it with fixed gaps (eight and fifteen points below the promise, from ten outcomes on): with ten
outcomes, fifteen points is luck a sixth of the time, and with a thousand, six points is
already beyond doubt but passes as stable.

* :func:`poisson_binomial_cdf`: the chance of at most ``k`` successes when each trial has its
  own probability. Calls made by models that promised different hit rates are not one
  binomial.
* :func:`shortfall`: the successes, what was expected of them and the exact one-sided
  p-value of so few. It serves the hit rate of the calls (each promised its model's
  out-of-sample accuracy) and the coverage of conformal sets (each promised ``1 - alpha``).
* :func:`independent`: the spans that do not overlap. Two calls five bars ahead made on
  consecutive bars share four of their five returns: counting both as independent trials
  shrinks every p-value. The ones kept are taken greedily in time: the first, then the first
  that starts when or after the last kept one ended.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from investinglab.analytics.validation.significance import Interval, wilson_interval

if TYPE_CHECKING:
    from numpy.typing import ArrayLike, NDArray

__all__ = ["Shortfall", "independent", "poisson_binomial_cdf", "shortfall"]


@dataclass(frozen=True, slots=True)
class Shortfall:
    """Successes against what each trial promised.

    Attributes:
        trials: Trials measured.
        successes: Those that succeeded.
        expected: Mean promised probability: the rate the trials should have shown.
        p_value: Chance of so few successes, or fewer, if each trial kept its promise.
    """

    trials: int
    successes: int
    expected: float
    p_value: float

    @property
    def rate(self) -> float:
        """Share that succeeded."""
        return self.successes / self.trials

    @property
    def gap(self) -> float:
        """The rate less the promise: below zero, it fell short."""
        return self.rate - self.expected

    @property
    def interval(self) -> Interval:
        """The rate with its 95 % Wilson interval."""
        found = wilson_interval(self.successes, self.trials)
        if found is None:  # pragma: no cover - a shortfall always has trials
            raise AssertionError("a shortfall has trials")
        return found

    def below(self, level: float) -> bool:
        """Whether it fell short beyond chance at ``level`` (one-sided)."""
        return self.p_value < level


def poisson_binomial_cdf(successes: int, probabilities: ArrayLike) -> float:
    """Chance of at most ``successes`` among independent trials with their own probabilities.

    Exact, by adding one trial at a time to the distribution of the count. With every
    probability equal it is the binomial's.

    Args:
        successes: The count; below zero the chance is zero, at the number of trials or more
            it is one.
        probabilities: Each trial's chance of success.

    Raises:
        ValueError: A probability outside [0, 1] or not finite.
    """
    chances = _probabilities(probabilities)
    if successes < 0:
        return 0.0
    if successes >= chances.size:
        return 1.0
    counts = np.zeros(chances.size + 1)
    counts[0] = 1.0
    for done, chance in enumerate(chances.tolist(), start=1):
        counts[1 : done + 1] = counts[1 : done + 1] * (1.0 - chance) + counts[:done] * chance
        counts[0] *= 1.0 - chance
    return float(min(1.0, max(0.0, counts[: successes + 1].sum())))


def shortfall(successes: ArrayLike, promised: ArrayLike | float) -> Shortfall | None:
    """The successes of some trials against what each promised.

    Args:
        successes: Whether each trial succeeded.
        promised: Each trial's promised chance, or one for all.

    Returns:
        The count, the rate expected and the one-sided exact p-value of so few; ``None``
        without trials.

    Raises:
        ValueError: Promises of another length, or outside [0, 1].
    """
    hits = np.asarray(successes, dtype=bool).ravel()
    if hits.size == 0:
        return None
    chances = _probabilities(np.broadcast_to(np.asarray(promised, dtype=np.float64), hits.shape))
    count = int(hits.sum())
    return Shortfall(
        trials=int(hits.size),
        successes=count,
        expected=float(chances.mean()),
        p_value=poisson_binomial_cdf(count, chances),
    )


def independent(starts: ArrayLike, ends: ArrayLike) -> NDArray[np.int64]:
    """Positions of the spans kept so that none overlaps another.

    Greedy in time: sorted by start (and by position on a tie), a span is kept if it starts
    when or after the last kept one ended. Spans that touch (one ends where the next starts)
    share no return and both stay.

    Args:
        starts: Where each span starts, in any comparable unit (bars, timestamps).
        ends: Where each ends.

    Returns:
        The positions kept, in time order.

    Raises:
        ValueError: Arrays of different lengths, or a span that ends before it starts.
    """
    begin = np.asarray(starts).ravel()
    finish = np.asarray(ends).ravel()
    if begin.shape != finish.shape:
        raise ValueError(f"starts and ends differ in length: {begin.size} and {finish.size}")
    if np.any(finish < begin):
        raise ValueError("a span ends before it starts")
    kept: list[int] = []
    last = None
    for position in np.argsort(begin, kind="stable").tolist():
        if last is None or begin[position] >= last:
            kept.append(position)
            last = finish[position]
    return np.asarray(kept, dtype=np.int64)


def _probabilities(values: ArrayLike) -> NDArray[np.float64]:
    """Chances as a flat array, validated."""
    found = np.asarray(values, dtype=np.float64).ravel()
    if not np.all(np.isfinite(found)) or np.any((found < 0.0) | (found > 1.0)):
        raise ValueError("every probability must be finite and in [0, 1]")
    return found
