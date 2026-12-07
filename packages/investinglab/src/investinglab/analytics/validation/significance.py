"""How sure a figure is: the uncertainty of a Sharpe ratio and of a hit rate (ADR-0052).

A Sharpe ratio of 1.8 over 60 bars and one over 3,000 are different claims: the first is
compatible with no edge at all. These functions give each figure its uncertainty, as
CryptoWorld's ``significance`` did (the parity tests check they agree):

* **The Sharpe ratio.** Its standard error (Lo, 2002; Mertens, 2002) grows with negative
  skewness and fat tails, the norm in markets: ``Var(SR) = (1 - γ₃·SR + (γ₄ - 1)/4·SR²) /
  (T - 1)`` for the per-period ratio, skewness ``γ₃`` and kurtosis ``γ₄``. From it, its
  confidence interval and the **probabilistic Sharpe ratio** (Bailey & López de Prado): the
  probability that the true ratio beats a benchmark, and the **minimum track record**, the
  observations it would take to claim it.
* **A hit rate** (a classifier's accuracy): its **Wilson** interval, which keeps its
  coverage where Wald's does not; whether it beats a baseline (the interval's lower end
  above it); **McNemar**'s paired test of two classifiers on the same rows; and
  **Benjamini-Hochberg**'s correction for testing many at once.

Everything here is a number with no words: the reports say it (bilingually).
:func:`~investinglab.analytics.risk.sharpe_ratio_standard_error` is the same variance over
``T`` observations, Mertens' form; this one divides by ``T - 1``, Bailey and López de
Prado's, the one their PSR and minimum track record are defined with.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

import numpy as np
from scipy.stats import binom, kurtosis, norm, skew

if TYPE_CHECKING:
    from numpy.typing import ArrayLike

__all__ = [
    "MIN_OBSERVATIONS",
    "EdgeTest",
    "Interval",
    "McNemarTest",
    "MultipleTests",
    "SharpeMoments",
    "benjamini_hochberg",
    "edge_test",
    "mcnemar",
    "min_track_record_length",
    "probabilistic_sharpe_ratio",
    "sharpe_confidence_interval",
    "sharpe_moments",
    "sharpe_standard_error",
    "wilson_interval",
]

MIN_OBSERVATIONS: Final = 4
"""Returns below which a Sharpe ratio has no moments worth estimating."""

_NAN: Final = float("nan")


@dataclass(frozen=True, slots=True)
class SharpeMoments:
    """What the uncertainty of a Sharpe ratio depends on.

    Attributes:
        sharpe: The per-period ratio (mean over sample standard deviation).
        skewness: Of the returns (``0`` when undefined).
        kurtosis: Of the returns, total: ``3`` is normal (``3`` when undefined).
        observations: Returns it is measured over.
    """

    sharpe: float
    skewness: float
    kurtosis: float
    observations: int

    @property
    def variance_numerator(self) -> float:
        """``1 - γ₃·SR + (γ₄ - 1)/4·SR²``: one for normal returns with no Sharpe."""
        sr = self.sharpe
        return 1.0 - self.skewness * sr + (self.kurtosis - 1.0) / 4.0 * sr**2


def sharpe_moments(returns: ArrayLike) -> SharpeMoments | None:
    """The per-period Sharpe ratio of ``returns`` with its skewness and kurtosis.

    ``None`` for fewer than :data:`MIN_OBSERVATIONS` finite returns or constant ones (a
    strategy that never trades): a ratio there would claim a certainty that does not exist.
    """
    values = np.asarray(returns, dtype=np.float64)
    values = values[np.isfinite(values)]
    if values.size < MIN_OBSERVATIONS:
        return None
    deviation = float(values.std(ddof=1))
    if np.ptp(values) == 0 or not deviation > 0:  # constant (its deviation may be 1e-19)
        return None
    skewness = float(skew(values))
    kurt = float(kurtosis(values, fisher=False))
    return SharpeMoments(
        sharpe=float(values.mean() / deviation),
        skewness=skewness if math.isfinite(skewness) else 0.0,
        kurtosis=kurt if math.isfinite(kurt) else 3.0,
        observations=int(values.size),
    )


def _moments(returns: ArrayLike | SharpeMoments) -> SharpeMoments | None:
    """The moments given, or those of the returns given."""
    return returns if isinstance(returns, SharpeMoments) else sharpe_moments(returns)


def sharpe_standard_error(returns: ArrayLike | SharpeMoments) -> float:
    """Standard error of the per-period Sharpe ratio, for its skewness and kurtosis.

    ``returns`` may be their :func:`sharpe_moments`, when they are already computed.
    ``NaN`` where :func:`sharpe_moments` is ``None`` or the moments are degenerate.
    """
    moments = _moments(returns)
    if moments is None:
        return _NAN
    variance = moments.variance_numerator / (moments.observations - 1)
    return math.sqrt(variance) if variance > 0 else _NAN


@dataclass(frozen=True, slots=True)
class Interval:
    """A point estimate with its confidence interval.

    Attributes:
        point: The estimate.
        low: Lower end.
        high: Upper end.
        confidence: Its level (``0.95``).
        observations: What it is measured over.
    """

    point: float
    low: float
    high: float
    confidence: float
    observations: int

    @property
    def excludes_zero(self) -> bool:
        """Whether the whole interval is above zero: the estimate is not noise around none."""
        return self.low > 0


def _two_sided(confidence: float) -> float:
    if not 0 < confidence < 1:
        raise ValueError(f"confidence must be between 0 and 1, got {confidence}")
    return float(norm.ppf(0.5 + confidence / 2.0))


def sharpe_confidence_interval(
    returns: ArrayLike | SharpeMoments, *, periods_per_year: float, confidence: float = 0.95
) -> Interval | None:
    """The annualised Sharpe ratio of ``returns`` and its confidence interval.

    The interval is built per period and annualised at the end (multiplied by
    ``√periods_per_year``): annualising first would mix scales. ``returns`` may be their
    :func:`sharpe_moments`, when they are already computed.

    ``None`` where the ratio cannot be estimated (too few returns, or constant ones).
    """
    z = _two_sided(confidence)
    moments = _moments(returns)
    if moments is None:
        return None
    error = sharpe_standard_error(moments)
    if not math.isfinite(error):
        return None
    scale = math.sqrt(periods_per_year)
    sr = moments.sharpe
    return Interval(
        point=sr * scale,
        low=(sr - z * error) * scale,
        high=(sr + z * error) * scale,
        confidence=confidence,
        observations=moments.observations,
    )


def probabilistic_sharpe_ratio(
    returns: ArrayLike | SharpeMoments, *, periods_per_year: float, benchmark: float = 0.0
) -> float:
    """Probability that the true Sharpe ratio of ``returns`` beats ``benchmark``.

    Bailey & López de Prado's PSR. ``benchmark`` is annualised, like the ratios shown; ``0``
    asks "is there an edge?", a higher one "does it beat what I have?". The deflated Sharpe
    ratio is a PSR whose benchmark absorbs the number of strategies tried. ``returns`` may be
    their :func:`sharpe_moments`, when they are already computed.

    ``NaN`` where the ratio cannot be estimated.
    """
    moments = _moments(returns)
    if moments is None or moments.variance_numerator <= 0:
        return _NAN
    sr0 = benchmark / math.sqrt(periods_per_year)
    statistic = (moments.sharpe - sr0) * math.sqrt(moments.observations - 1)
    return float(norm.cdf(statistic / math.sqrt(moments.variance_numerator)))


def min_track_record_length(
    returns: ArrayLike | SharpeMoments,
    *,
    periods_per_year: float,
    benchmark: float = 0.0,
    confidence: float = 0.95,
) -> float:
    """Returns it would take to claim, at ``confidence``, that the Sharpe beats ``benchmark``.

    Bailey & López de Prado's minimum track record length: "is it reliable?" turned into
    "how much history is missing?". ``inf`` when the ratio does not beat the benchmark (no
    history is enough); ``NaN`` where it cannot be estimated. ``returns`` may be their
    :func:`sharpe_moments`, when they are already computed.
    """
    moments = _moments(returns)
    if moments is None:
        return _NAN
    sr0 = benchmark / math.sqrt(periods_per_year)
    excess = moments.sharpe - sr0
    if excess <= 0:
        return math.inf
    z = float(norm.ppf(confidence))
    return float(math.ceil(1.0 + moments.variance_numerator * z**2 / excess**2))


def wilson_interval(successes: int, trials: int, *, confidence: float = 0.95) -> Interval | None:
    """A proportion with its Wilson score interval.

    Wald's ``p ± z·√(p(1 - p)/n)`` undercovers with a moderate ``n`` or a ``p`` far from one
    half, and can leave [0, 1]; Wilson inverts the score test instead and keeps its coverage.
    ``None`` without trials: there is nothing measured.

    Raises:
        ValueError: More successes than trials, or a negative count.
    """
    if trials <= 0:
        return None
    if not 0 <= successes <= trials:
        raise ValueError(f"successes must be from 0 to {trials}, got {successes}")
    z = _two_sided(confidence)
    p = successes / trials
    denominator = 1.0 + z * z / trials
    centre = (p + z * z / (2 * trials)) / denominator
    half = (z / denominator) * math.sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials))
    return Interval(
        point=p,
        low=0.0 if successes == 0 else max(0.0, centre - half),  # exactly, at the ends
        high=1.0 if successes == trials else min(1.0, centre + half),
        confidence=confidence,
        observations=trials,
    )


@dataclass(frozen=True, slots=True)
class EdgeTest:
    """Whether a hit rate beats its baseline, or is noise.

    Attributes:
        accuracy: The hit rate with its Wilson interval.
        baseline: What it is compared with (the majority class's share, for instance).
    """

    accuracy: Interval
    baseline: float

    @property
    def edge(self) -> float:
        """The hit rate over the baseline."""
        return self.accuracy.point - self.baseline

    @property
    def edge_low(self) -> float:
        """The lower end of the edge."""
        return self.accuracy.low - self.baseline

    @property
    def edge_high(self) -> float:
        """The upper end of the edge."""
        return self.accuracy.high - self.baseline

    @property
    def significant(self) -> bool:
        """Whether even the lower end of the interval beats the baseline."""
        return self.edge_low > 0


def edge_test(
    correct: int, trials: int, *, baseline: float, confidence: float = 0.95
) -> EdgeTest | None:
    """Whether ``correct`` hits out of ``trials`` beat ``baseline``: its interval's lower end.

    With 500 observations near one half, a proportion's standard error is 2.2 %: an edge of
    four points is 1.8 deviations, not significant even one-sided. The baseline is taken as
    known though it comes from the same sample, which narrows the interval a little: the
    generous reading, so that "no edge" under it is a sound conclusion. ``None`` without
    trials.
    """
    accuracy = wilson_interval(correct, trials, confidence=confidence)
    return None if accuracy is None else EdgeTest(accuracy, float(baseline))


@dataclass(frozen=True, slots=True)
class MultipleTests:
    """Which of a family of tests survive the correction for testing them all.

    Attributes:
        p_values: The tests' p-values, in their order.
        significant: Whether each one survives.
        threshold: The largest p-value that survives (``0`` if none does).
        fdr: The false discovery rate controlled.
    """

    p_values: tuple[float, ...]
    significant: tuple[bool, ...]
    threshold: float
    fdr: float

    @property
    def discoveries(self) -> int:
        """Tests that survive."""
        return sum(self.significant)


def benjamini_hochberg(p_values: ArrayLike, *, fdr: float = 0.10) -> MultipleTests:
    """Benjamini-Hochberg's correction: which tests survive at a false discovery rate.

    A screen over twenty assets keeps the ones that say there is a signal: multiple testing
    done by the product. With no true edge and twenty tests at 5 %, about one would pass by
    chance. BH bounds the share of false discoveries among those announced; Bonferroni,
    the chance of any, would ask 0.25 % of each and keep no moderate signal.

    Raises:
        ValueError: A p-value outside [0, 1], or a rate outside (0, 1).
    """
    values = tuple(float(p) for p in np.asarray(p_values, dtype=np.float64).ravel())
    if not 0 < fdr < 1:
        raise ValueError(f"fdr must be between 0 and 1, got {fdr}")
    if any(not 0 <= p <= 1 for p in values):
        raise ValueError("p-values must be between 0 and 1")
    n = len(values)
    order = sorted(range(n), key=lambda i: values[i])
    cutoff = 0
    for rank, index in enumerate(order, start=1):
        if values[index] <= rank / n * fdr:
            cutoff = rank
    survives = [False] * n
    for rank, index in enumerate(order, start=1):
        survives[index] = rank <= cutoff
    return MultipleTests(
        p_values=values,
        significant=tuple(survives),
        threshold=cutoff / n * fdr if cutoff else 0.0,
        fdr=fdr,
    )


@dataclass(frozen=True, slots=True)
class McNemarTest:
    """McNemar's paired test: does B hit more than A on the same rows?

    Attributes:
        observations: Rows both were evaluated on.
        b_only: Rows B gets right and A wrong.
        a_only: Rows A gets right and B wrong.
        p_value: One-sided: the probability of B winning this many discordant rows by chance.
        accuracy_delta: B's hit rate less A's.
    """

    observations: int
    b_only: int
    a_only: int
    p_value: float
    accuracy_delta: float

    @property
    def discordant(self) -> int:
        """Rows the two disagree on: the only ones that tell them apart."""
        return self.b_only + self.a_only

    def better(self, level: float = 0.05) -> bool:
        """Whether B beats A at ``level``."""
        return self.p_value < level


def mcnemar(correct_a: ArrayLike, correct_b: ArrayLike) -> McNemarTest | None:
    """Whether B hits more than A on the same rows (one-sided, exact binomial).

    Comparing the two hit rates' intervals wastes nearly everything: the rows both get right
    or both get wrong say nothing and only add variance. The paired test keeps the
    discordant ones. ``None`` without rows.

    Raises:
        ValueError: The two do not cover the same rows.
    """
    a = np.asarray(correct_a, dtype=bool)
    b = np.asarray(correct_b, dtype=bool)
    if a.shape != b.shape:
        raise ValueError("both must cover the same rows")
    if a.size == 0:
        return None
    b_only = int((b & ~a).sum())
    a_only = int((a & ~b).sum())
    discordant = b_only + a_only
    p_value = 1.0 if discordant == 0 else float(binom.sf(b_only - 1, discordant, 0.5))
    return McNemarTest(
        observations=int(a.size),
        b_only=b_only,
        a_only=a_only,
        p_value=p_value,
        accuracy_delta=float(b.mean() - a.mean()),
    )
