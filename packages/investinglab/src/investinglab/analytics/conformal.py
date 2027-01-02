"""Saying "I don't know" at a controlled error rate: conformal prediction sets (ADR-0067).

CryptoWorld's ``conformal``. A direction classifier used to stay silent inside a fixed band
(a probability between 0.45 and 0.55): a number chosen by hand, which decided how often the
tool spoke and so how often it was wrong when it did. Conformal prediction ties that decision
to a rate one can ask for: the error tolerated, ``alpha``. The threshold is **computed** so
that, in the long run, the true label is in the set returned ``1 - alpha`` of the time.

* :func:`nonconformity`: how much probability the model did **not** give the label that came
  true. Zero is a perfect call, one a total miss.
* :func:`calibrate`: the threshold, the finite-sample quantile of those scores.
* :func:`prediction_set`: the labels whose score is within the threshold. One label is a
  decision; both mean the model cannot tell them apart, and says so; **none** means the case
  is unlike anything the model saw when it was calibrated. An empty set is information.
* :func:`coverage`: how often the true label was in the set, after the calibration, and how
  large the sets were. High coverage with sets of two is achieved by knowing nothing.
* :func:`adaptive_coverage`: adaptive conformal inference (Gibbs and Candès, 2021). The
  classic guarantee holds in finite samples only if the observations are exchangeable, which
  a price series is not. Updating the level after each outcome,
  ``alpha_{t+1} = alpha_t + gamma * (alpha - error_t)``, the error rate converges to ``alpha``
  in the long run, without assumptions on the distribution or its stationarity. It is the
  weaker guarantee, and the one that holds here.

The labels are ``1`` (up) and ``0`` (down), the probability that of up. Sets are decided in
the space of the scores (``1 - p <= q``), never as ``p >= 1 - q``: the subtraction loses exact
ties, and with quantized probabilities that cost CryptoWorld fifteen points of coverage.

What Finances does differently:

* **The adaptive level keeps its guarantee.** When it asks for a quantile beyond the sample,
  the set holds both labels, as the threshold of a calibration does, and the level has no
  floor. CryptoWorld takes the largest calibration score instead and keeps the level above
  ``1e-4``: a model doing worse than anything in its calibration then keeps missing, the
  floor swallows part of each miss, and the error no longer converges to ``alpha``.
* **The figures are not rounded**, and the inputs are validated: a probability outside
  [0, 1], a label other than 0 or 1, a score that is not finite or arrays of different
  lengths are a ``ValueError``, not truncated or skipped.
* **Without enough calibration there is no threshold** (``None``): a threshold that cannot
  be measured is not one.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Final

import numpy as np

if TYPE_CHECKING:
    from numpy.typing import ArrayLike, NDArray

__all__ = [
    "DEFAULT_ALPHA",
    "DEFAULT_GAMMA",
    "MIN_CALIBRATION",
    "AdaptiveCoverage",
    "Answer",
    "Coverage",
    "PredictionSet",
    "Threshold",
    "adaptive_coverage",
    "calibrate",
    "coverage",
    "nonconformity",
    "prediction_set",
]

DEFAULT_ALPHA: Final = 0.10
"""Error rate tolerated: the true label left out of the set once in ten times."""
DEFAULT_GAMMA: Final = 0.01
"""Learning rate of the adaptive level: deaf to one miss, it follows a new regime in tens."""
MIN_CALIBRATION: Final = 30
"""Fewest calibration scores: with fewer, a handful of points would decide the quantile."""
_LEVEL_CEILING: Final = 1.0 - 1e-4
"""Highest adaptive level: at one or above it would ask for no label at all."""


class Answer(StrEnum):
    """What a prediction set says."""

    DECIDED = "decided"
    """One label is within the threshold: a direction."""
    BOTH = "both"
    """Both are: the model cannot tell them apart."""
    EMPTY = "empty"
    """Neither is: the case is unlike those the model was calibrated on."""


@dataclass(frozen=True, slots=True)
class Threshold:
    """The conformal threshold of a calibration.

    Attributes:
        alpha: Error rate it was asked for.
        calibration: Scores it was calibrated on.
        q_hat: The threshold, in the scale of the scores.
        degenerate: The quantile asked for fell outside the sample (fewer than
            ``1 / alpha - 1`` scores): every set holds both labels, the only honest answer.
    """

    alpha: float
    calibration: int
    q_hat: float
    degenerate: bool

    @property
    def min_probability(self) -> float:
        """Probability a label needs to enter the set: the figure comparable to a band."""
        return 1.0 - self.q_hat


@dataclass(frozen=True, slots=True)
class PredictionSet:
    """The labels within the threshold for one probability.

    Attributes:
        up: Whether *up* is in the set.
        down: Whether *down* is in the set.
    """

    up: bool
    down: bool

    @property
    def answer(self) -> Answer:
        """A decision, both labels or none."""
        if self.up and self.down:
            return Answer.BOTH
        if self.up or self.down:
            return Answer.DECIDED
        return Answer.EMPTY

    @property
    def direction(self) -> int | None:
        """``1`` (up) or ``-1`` (down) if decided; ``None`` otherwise."""
        if self.answer is not Answer.DECIDED:
            return None
        return 1 if self.up else -1

    @property
    def size(self) -> int:
        """Labels in the set: 0, 1 or 2."""
        return int(self.up) + int(self.down)


@dataclass(frozen=True, slots=True)
class Coverage:
    """How the sets of a threshold did on observations after its calibration.

    Attributes:
        observations: Observations measured.
        covered: Share whose true label was in the set.
        both: Share of sets with both labels.
        empty: Share of empty sets.
        mean_size: Mean number of labels per set: the measure of usefulness.
    """

    observations: int
    covered: float
    both: float
    empty: float
    mean_size: float


@dataclass(frozen=True, slots=True)
class AdaptiveCoverage:
    """Adaptive conformal inference over a series of outcomes.

    Attributes:
        alpha: Error rate it aims at in the long run.
        gamma: Learning rate of the level.
        levels: Level used at each observation, before its outcome updated it.
        covered: Whether each true label was in its set.
        sizes: Labels in each set.
        final_level: Level after the last outcome.
    """

    alpha: float
    gamma: float
    levels: NDArray[np.float64]
    covered: NDArray[np.bool_]
    sizes: NDArray[np.int64]
    final_level: float

    @property
    def observations(self) -> int:
        """Observations run through."""
        return int(self.covered.size)

    @property
    def error(self) -> float:
        """Share of observations whose true label was left out."""
        return float(1.0 - self.covered.mean())

    @property
    def mean_size(self) -> float:
        """Mean number of labels per set."""
        return float(self.sizes.mean())

    @property
    def drift(self) -> float:
        """Last level used minus the first: very negative, the market became harder."""
        return float(self.levels[-1] - self.levels[0])


def nonconformity(probabilities: ArrayLike, labels: ArrayLike) -> NDArray[np.float64]:
    """How much probability the model did not give to the label that came true.

    Args:
        probabilities: Probability of *up* of each observation.
        labels: What came true: ``1`` (up) or ``0`` (down).

    Returns:
        ``1 - p(true label)`` of each observation, in [0, 1].

    Raises:
        ValueError: As :func:`coverage`.
    """
    p, y = _observations(probabilities, labels)
    scores: NDArray[np.float64] = 1.0 - np.where(y == 1, p, 1.0 - p)
    return scores


def calibrate(scores: ArrayLike, alpha: float = DEFAULT_ALPHA) -> Threshold | None:
    """The conformal threshold of some calibration scores.

    The quantile is the ``ceil((n + 1)(1 - alpha))``-th smallest score, not the
    ``ceil(n (1 - alpha))``-th: the finite-sample correction, which with a small ``n`` is what
    separates the nominal coverage from one systematically below it.

    Args:
        scores: Nonconformity scores of the calibration observations.
        alpha: Error rate tolerated, in (0, 1).

    Returns:
        The threshold, or ``None`` with fewer than :data:`MIN_CALIBRATION` scores.

    Raises:
        ValueError: An ``alpha`` outside (0, 1) or a score that is not finite.
    """
    _alpha(alpha)
    values = np.sort(_scores(scores))
    n = int(values.size)
    if n < MIN_CALIBRATION:
        return None
    k = math.ceil((n + 1) * (1.0 - alpha))
    if k > n:
        return Threshold(alpha=alpha, calibration=n, q_hat=1.0, degenerate=True)
    return Threshold(alpha=alpha, calibration=n, q_hat=float(values[k - 1]), degenerate=False)


def prediction_set(probability: float, q_hat: float) -> PredictionSet:
    """The labels whose nonconformity is within the threshold.

    Args:
        probability: Probability of *up*.
        q_hat: The threshold (:attr:`Threshold.q_hat`).

    Returns:
        The set: *up* enters if ``1 - p <= q_hat``, *down* if ``p <= q_hat``.

    Raises:
        ValueError: A probability outside [0, 1].
    """
    p = _probability(probability)
    return PredictionSet(up=(1.0 - p) <= q_hat, down=p <= q_hat)


def coverage(probabilities: ArrayLike, labels: ArrayLike, q_hat: float) -> Coverage | None:
    """How often the true label was in the set, and how large the sets were.

    Coverage well below ``1 - alpha`` on observations after the calibration says that they
    are no longer exchangeable with it: the regime changed. It is what the adaptive version
    is for.

    Args:
        probabilities: Probability of *up* of each observation.
        labels: What came true: ``1`` (up) or ``0`` (down).
        q_hat: The threshold.

    Returns:
        The coverage, or ``None`` without observations.

    Raises:
        ValueError: Arrays of different lengths, a probability outside [0, 1] or a label
            other than 0 or 1.
    """
    p, y = _observations(probabilities, labels)
    if p.size == 0:
        return None
    up = (1.0 - p) <= q_hat
    down = p <= q_hat
    covered = np.where(y == 1, up, down)
    return Coverage(
        observations=int(p.size),
        covered=float(covered.mean()),
        both=float((up & down).mean()),
        empty=float((~up & ~down).mean()),
        mean_size=float((up.astype(np.int64) + down.astype(np.int64)).mean()),
    )


def adaptive_coverage(
    probabilities: ArrayLike,
    labels: ArrayLike,
    calibration_scores: ArrayLike,
    *,
    alpha: float = DEFAULT_ALPHA,
    gamma: float = DEFAULT_GAMMA,
) -> AdaptiveCoverage | None:
    """Run a series of outcomes through a calibration whose level adapts after each one.

    The calibration stays fixed and the level moves: a miss lowers it (larger sets), a hit
    raises it. A level below ``1 / (n + 1)`` asks for a quantile beyond the sample, and the
    set then holds both labels, as :func:`calibrate` says of such a level: it is what keeps
    the error rate converging to ``alpha`` when the model does worse than anything in its
    calibration. So the level has no floor (below zero the set holds both labels as well):
    Gibbs and Candès bound the error by ``alpha + (1 + gamma) / (gamma T)`` over ``T``
    observations only if a miss lowers the level by its whole step. It is kept below one.

    Args:
        probabilities: Probability of *up* of each observation, in order.
        labels: What came true of each: ``1`` (up) or ``0`` (down).
        calibration_scores: Nonconformity scores of the calibration.
        alpha: Error rate aimed at in the long run, in (0, 1).
        gamma: Learning rate of the level, positive.

    Returns:
        The run, or ``None`` without observations or with fewer than
        :data:`MIN_CALIBRATION` calibration scores.

    Raises:
        ValueError: As :func:`coverage` and :func:`calibrate`, or a ``gamma`` that is not
            positive.
    """
    _alpha(alpha)
    if not gamma > 0.0:
        msg = f"the learning rate must be positive, not {gamma}"
        raise ValueError(msg)
    p, y = _observations(probabilities, labels)
    scores = np.sort(_scores(calibration_scores))
    n = int(scores.size)
    if p.size == 0 or n < MIN_CALIBRATION:
        return None
    level = alpha
    levels = np.empty(p.size)
    covered = np.empty(p.size, dtype=bool)
    sizes = np.empty(p.size, dtype=np.int64)
    for i in range(p.size):
        k = math.ceil((n + 1) * (1.0 - level))
        q = 1.0 if k > n else float(scores[k - 1])
        up, down = (1.0 - p[i]) <= q, p[i] <= q
        covered[i] = up if y[i] == 1 else down
        sizes[i] = int(up) + int(down)
        levels[i] = level
        level = min(level + gamma * (alpha - (0.0 if covered[i] else 1.0)), _LEVEL_CEILING)
    return AdaptiveCoverage(
        alpha=alpha,
        gamma=gamma,
        levels=levels,
        covered=covered,
        sizes=sizes,
        final_level=level,
    )


def _alpha(alpha: float) -> None:
    if not 0.0 < alpha < 1.0:
        msg = f"the error rate must be in (0, 1), not {alpha}"
        raise ValueError(msg)


def _probability(probability: float) -> float:
    p = float(probability)
    if not 0.0 <= p <= 1.0:
        msg = f"a probability must be in [0, 1], not {probability}"
        raise ValueError(msg)
    return p


def _scores(scores: ArrayLike) -> NDArray[np.float64]:
    values = np.asarray(scores, dtype=np.float64).ravel()
    if not np.isfinite(values).all():
        msg = "every calibration score must be finite"
        raise ValueError(msg)
    return values


def _observations(
    probabilities: ArrayLike, labels: ArrayLike
) -> tuple[NDArray[np.float64], NDArray[np.int64]]:
    p = np.asarray(probabilities, dtype=np.float64).ravel()
    raw = np.asarray(labels, dtype=np.float64).ravel()
    if p.size != raw.size:
        msg = f"one label per probability: {p.size} probabilities and {raw.size} labels"
        raise ValueError(msg)
    if not ((p >= 0.0) & (p <= 1.0)).all():
        msg = "every probability must be in [0, 1]"
        raise ValueError(msg)
    if not np.isin(raw, (0.0, 1.0)).all():
        msg = "every label must be 1 (up) or 0 (down)"
        raise ValueError(msg)
    return p, raw.astype(np.int64)
