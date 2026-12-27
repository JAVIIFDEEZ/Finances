"""What probabilistic calls are worth: skill, reliability and the value of following them.

A hit rate says how often a call was right, not how good its probabilities were nor whether
acting on it pays. Three questions, each on calls whose spans do not overlap (independent
trials, :func:`investinglab.analytics.monitoring.independent`):

* :func:`brier_skill`: the Brier score of the probabilities against a reference that knows
  nothing but the past (the base rate so far, :func:`base_rates`), and whether the gap is
  beyond chance: Diebold and Mariano's test on the loss differences, with Harvey, Leybourne
  and Newbold's Student-t, one-sided. A model that does not beat the base rate has no skill,
  whatever its hit rate.
* :func:`reliability`: each band of probabilities against how often the event happened in
  it, with Wilson's interval. A calibrated 70 % rises seven times in ten.
* :func:`follow`: the mean return of following the calls (long on "up", short on "down")
  against holding long over the same spans, with a paired t-test, and the cost per call at
  which following stops paying (break-even). Gross: costs are the market's, not the model's.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

import numpy as np
from scipy.stats import t as student_t

from investinglab.analytics.validation.significance import Interval, wilson_interval

if TYPE_CHECKING:
    from numpy.typing import ArrayLike, NDArray

__all__ = [
    "MIN_SCORED",
    "RELIABILITY_BINS",
    "BrierSkill",
    "FollowedCalls",
    "PairedTest",
    "ReliabilityBin",
    "base_rates",
    "brier_skill",
    "follow",
    "reliability",
]

MIN_SCORED: Final = 2
"""Fewest calls for a test: a mean difference needs a deviation."""

RELIABILITY_BINS: Final = 5
"""Bands of probability, each a fifth of [0, 1]."""


@dataclass(frozen=True, slots=True)
class PairedTest:
    """Whether a mean difference is above zero beyond chance.

    Attributes:
        mean: Mean of the differences.
        statistic: Student's t of that mean; ``None`` with fewer than :data:`MIN_SCORED`
            differences or none varying.
        p_value: One-sided: the chance of so large a mean if the true one were zero;
            ``None`` where there is no statistic.
    """

    mean: float
    statistic: float | None
    p_value: float | None


@dataclass(frozen=True, slots=True)
class BrierSkill:
    """The Brier score of some probabilities against a reference.

    Attributes:
        calls: Calls scored.
        brier: Mean squared error of the probabilities (0 is perfect, 0.25 a coin).
        reference: The same of the reference's probabilities.
        skill: ``1 - brier / reference``: the share of the reference's error removed;
            negative when worse; ``None`` when the reference made no error.
        test: Whether the reference's loss exceeds the model's beyond chance (Diebold and
            Mariano, one-sided).
    """

    calls: int
    brier: float
    reference: float
    skill: float | None
    test: PairedTest


@dataclass(frozen=True, slots=True)
class ReliabilityBin:
    """The calls whose probability fell in one band, and how often the event happened.

    Attributes:
        low: Lower edge of the band (included).
        high: Upper edge (excluded, but for the last band).
        calls: Calls in it.
        mean_probability: Their mean probability.
        frequency: How often the event happened, with Wilson's 95 % interval.
    """

    low: float
    high: float
    calls: int
    mean_probability: float
    frequency: Interval


@dataclass(frozen=True, slots=True)
class FollowedCalls:
    """What following some calls returned, against holding long over the same spans.

    Attributes:
        calls: Calls followed.
        followed: Mean return of following them (long on "up", short on "down"), gross,
            tested against zero.
        held: Mean return of holding long over the same spans.
        excess: Mean of following minus holding, tested against zero (paired).
        break_even: The cost per call, as a fraction of the position, at which following
            returns nothing: its mean gross return; ``None`` when that is not positive.
    """

    calls: int
    followed: PairedTest
    held: float
    excess: PairedTest
    break_even: float | None


def _paired(differences: NDArray[np.float64]) -> PairedTest:
    """One-sided t-test that the mean of ``differences`` is above zero."""
    mean = float(differences.mean())
    if differences.size < MIN_SCORED:
        return PairedTest(mean=mean, statistic=None, p_value=None)
    deviation = float(differences.std(ddof=1))
    if not deviation > 0:
        return PairedTest(mean=mean, statistic=None, p_value=None)
    statistic = mean / (deviation / math.sqrt(differences.size))
    p_value = float(student_t.sf(statistic, df=differences.size - 1))
    return PairedTest(mean=mean, statistic=statistic, p_value=p_value)


def _outcomes(values: ArrayLike) -> NDArray[np.float64]:
    found = np.asarray(values).ravel()
    if found.dtype != np.bool_ and not np.all(np.isin(found, (0, 1))):
        raise ValueError("every outcome must be 0 or 1")
    return found.astype(np.float64)


def _probabilities(values: ArrayLike) -> NDArray[np.float64]:
    found = np.asarray(values, dtype=np.float64).ravel()
    if not np.all(np.isfinite(found)) or np.any((found < 0.0) | (found > 1.0)):
        raise ValueError("every probability must be finite and in [0, 1]")
    return found


def base_rates(outcomes: ArrayLike) -> NDArray[np.float64]:
    """The base rate each outcome would have been given, knowing only the ones before it.

    Laplace's rule of succession, ``(events + 1) / (seen + 2)``: one half before the first,
    and never 0 or 1. The outcomes must be in the order they became known: the reference of
    a call cannot know how a later one turned out.
    """
    found = _outcomes(outcomes)
    events = np.concatenate([[0.0], np.cumsum(found)[:-1]]) if found.size else found
    seen = np.arange(found.size, dtype=np.float64)
    rates: NDArray[np.float64] = (events + 1.0) / (seen + 2.0)
    return rates


def brier_skill(
    probabilities: ArrayLike, outcomes: ArrayLike, reference: ArrayLike
) -> BrierSkill | None:
    """The Brier score of ``probabilities`` against ``reference``'s, on the same outcomes.

    The test is Diebold and Mariano's on the loss differences (the reference's squared
    error minus the model's), with the Student-t of Harvey, Leybourne and Newbold: the calls
    must not overlap, so no correction for autocorrelation is needed.

    Returns:
        ``None`` without calls.

    Raises:
        ValueError: Arrays of different lengths, a probability outside [0, 1] or an outcome
            other than 0 or 1.
    """
    model = _probabilities(probabilities)
    base = _probabilities(reference)
    happened = _outcomes(outcomes)
    if not model.size == base.size == happened.size:
        raise ValueError("probabilities, outcomes and reference differ in length")
    if not model.size:
        return None
    own = (model - happened) ** 2
    theirs = (base - happened) ** 2
    brier, ref = float(own.mean()), float(theirs.mean())
    return BrierSkill(
        calls=int(model.size),
        brier=brier,
        reference=ref,
        skill=1.0 - brier / ref if ref > 0 else None,
        test=_paired(theirs - own),
    )


def reliability(
    probabilities: ArrayLike, outcomes: ArrayLike, *, bins: int = RELIABILITY_BINS
) -> tuple[ReliabilityBin, ...]:
    """Each band of probability with how often the event happened in it; empty ones left out.

    Raises:
        ValueError: Fewer than one band, arrays of different lengths, a probability outside
            [0, 1] or an outcome other than 0 or 1.
    """
    if bins < 1:
        raise ValueError(f"bins must be one or more, got {bins}")
    found = _probabilities(probabilities)
    happened = _outcomes(outcomes)
    if found.size != happened.size:
        raise ValueError("probabilities and outcomes differ in length")
    edges = np.linspace(0.0, 1.0, bins + 1)
    band = np.minimum((found * bins).astype(np.int64), bins - 1)
    kept = []
    for index in range(bins):
        inside = band == index
        calls = int(inside.sum())
        if not calls:
            continue
        interval = wilson_interval(int(happened[inside].sum()), calls)
        if interval is None:  # pragma: no cover - a band with calls has trials
            raise AssertionError("a band with calls has an interval")
        kept.append(
            ReliabilityBin(
                low=float(edges[index]),
                high=float(edges[index + 1]),
                calls=calls,
                mean_probability=float(found[inside].mean()),
                frequency=interval,
            )
        )
    return tuple(kept)


def follow(directions: ArrayLike, changes: ArrayLike) -> FollowedCalls | None:
    """What following calls returned: long on ``+1``, short on ``-1``, over each span.

    Args:
        directions: ``+1`` for "up", ``-1`` for "down".
        changes: The return of each span, from the bar called to the bar it is about.

    Returns:
        ``None`` without calls.

    Raises:
        ValueError: Arrays of different lengths, a direction other than ±1 or a return that
            is not finite.
    """
    sides = np.asarray(directions, dtype=np.float64).ravel()
    moves = np.asarray(changes, dtype=np.float64).ravel()
    if sides.size != moves.size:
        raise ValueError("directions and changes differ in length")
    if not np.all(np.isin(sides, (-1.0, 1.0))):
        raise ValueError("every direction must be +1 or -1")
    if not np.all(np.isfinite(moves)):
        raise ValueError("every return must be finite")
    if not sides.size:
        return None
    gained = sides * moves
    followed = _paired(gained)
    return FollowedCalls(
        calls=int(sides.size),
        followed=followed,
        held=float(moves.mean()),
        excess=_paired(gained - moves),
        break_even=followed.mean if followed.mean > 0 else None,
    )
