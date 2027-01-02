"""Whether one strategy's Sharpe ratio beats another's, or the gap is noise (ADR-0080).

Two Sharpe ratios of 1.4 and 0.9 over the same bars do not say that the first strategy is
better: their difference has a standard error of its own, and comparing the two intervals
wastes what the bars share. The returns of two strategies on one market are correlated, and
the paired test uses it: the more they move together, the smaller the gap it can tell apart.

* :func:`sharpe_difference` is Ledoit and Wolf's (2008) test: the delta method on the means
  and uncentred second moments of the two returns, with a covariance robust to
  heteroskedasticity and autocorrelation (HAC). Jobson and Korkie's test, even with Memmel's
  (2003) correction, assumes normal returns independent in time; markets give neither.
* :func:`sharpe_consistency` asks a different question of two records over **different**
  periods: whether the later one (a strategy traded forward) is below the earlier one (its
  backtest) beyond what two samples of their lengths would differ by (ADR-0095). Nothing is
  paired: each ratio brings its own standard error, with its skewness and kurtosis
  (Mertens, 2002), and the two are independent.
* :func:`holm` corrects for testing several pairs at once. Holm's (1979) step-down procedure
  bounds the probability of **any** false claim among them (the familywise error rate):
  "A beats B" is a claim a desk acts on, so a share of false claims (Benjamini and
  Hochberg's rate) is not the guarantee wanted here.

The kernel is Bartlett's with Newey and West's (1994) lag, ``floor(4·(T/100)^(2/9))``, and
the small-sample factor ``T/(T - 4)`` Ledoit and Wolf apply. They prefer a prewhitened
quadratic spectral kernel and, for short samples, a studentised bootstrap; this is the
plain HAC form of the same test, whose size the tests measure on SYNTHETIC returns.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

import numpy as np
from scipy.stats import norm

from investinglab.analytics.validation.significance import sharpe_moments

if TYPE_CHECKING:
    from numpy.typing import ArrayLike

__all__ = [
    "MIN_COMMON",
    "FamilywiseTests",
    "SharpeConsistency",
    "SharpeDifference",
    "holm",
    "newey_west_lags",
    "sharpe_consistency",
    "sharpe_difference",
]

MIN_COMMON: Final = 20
"""Bars both strategies must have a return on before their difference is measured; also the
returns each record needs before :func:`sharpe_consistency` compares them."""

_SMALL_SAMPLE: Final = 4
"""Ledoit and Wolf's degrees of freedom: the covariance is scaled by ``T / (T - 4)``."""
_UNTOLD: Final = 1e-12
"""Below this share of the two ratios' own variances, what is left of it is rounding."""


@dataclass(frozen=True, slots=True)
class SharpeDifference:
    """The first strategy's Sharpe ratio less the second's, with its uncertainty.

    Attributes:
        point: The difference of the two annualised ratios on the bars they share.
        low: Lower end of its interval.
        high: Upper end.
        standard_error: Annualised, robust to heteroskedasticity and autocorrelation.
        p_value: Two-sided: the probability of a gap this wide if the two were equal.
        confidence: The interval's level.
        observations: Bars both have a return on.
        lags: Autocovariances the HAC covariance weighs in.
    """

    point: float
    low: float
    high: float
    standard_error: float
    p_value: float
    confidence: float
    observations: int
    lags: int

    @property
    def excludes_zero(self) -> bool:
        """Whether the interval leaves zero out: one ratio is above the other, not by chance."""
        return self.low > 0 or self.high < 0


@dataclass(frozen=True, slots=True)
class SharpeConsistency:
    """A later record's Sharpe ratio against an earlier one's, over different periods.

    Attributes:
        earlier: The earlier record's annualised ratio (what was promised).
        later: The later record's (what was delivered).
        low: Lower end of the band the later ratio would fall in, at its length, if the
            two records had the same true ratio.
        high: Upper end of that band.
        z: The later ratio less the earlier one, over the standard error of that gap.
        p_below: One-sided: the probability of a later ratio this low, or lower, if the two
            were equal. A small one says the later record is below the earlier beyond noise.
        retention: The later ratio over the earlier one; ``None`` unless the earlier is
            positive (a share of nothing, or of a loss, says nothing).
        confidence: The band's level.
        earlier_observations: Returns the earlier ratio is measured over.
        later_observations: Returns the later one is measured over.
    """

    earlier: float
    later: float
    low: float
    high: float
    z: float
    p_below: float
    retention: float | None
    confidence: float
    earlier_observations: int
    later_observations: int

    def below(self, level: float = 0.05) -> bool:
        """Whether the later record is below the earlier one beyond noise, at ``level``."""
        return self.p_below < level


def sharpe_consistency(
    earlier: ArrayLike,
    later: ArrayLike,
    *,
    periods_per_year: float,
    confidence: float = 0.95,
) -> SharpeConsistency | None:
    """Whether ``later``'s Sharpe ratio is consistent with ``earlier``'s (ADR-0095).

    The two are returns of the same strategy over periods that do not overlap: its backtest
    before it was fixed and its record since. Each per-period ratio has the standard error
    of :func:`~investinglab.analytics.validation.significance.sharpe_standard_error`, for its
    skewness and kurtosis; being independent samples, the gap's variance is the sum of
    theirs. The band is where the later ratio would fall, at the lengths measured, if the
    strategy had kept its earlier ratio.

    Args:
        earlier: Returns of the earlier record, in order.
        later: Returns of the later one.
        periods_per_year: Returns in a year on their market.
        confidence: Level of the band.

    Returns:
        The comparison; ``None`` when either ratio cannot be measured (fewer than
        :data:`MIN_COMMON` returns, or returns that never move) or the gap leaves no
        uncertainty.

    Raises:
        ValueError: A non-positive year or a confidence outside (0, 1).
    """
    if not (periods_per_year > 0 and math.isfinite(periods_per_year)):
        raise ValueError(f"periods_per_year must be positive, got {periods_per_year}")
    z_band = _two_sided(confidence)
    before, after = sharpe_moments(earlier), sharpe_moments(later)
    if before is None or after is None:
        return None
    if min(before.observations, after.observations) < MIN_COMMON:
        return None
    variance = before.variance_numerator / (before.observations - 1) + after.variance_numerator / (
        after.observations - 1
    )
    if not variance > 0:
        return None
    error = math.sqrt(variance)
    scale = math.sqrt(periods_per_year)
    z = (after.sharpe - before.sharpe) / error
    return SharpeConsistency(
        earlier=before.sharpe * scale,
        later=after.sharpe * scale,
        low=(before.sharpe - z_band * error) * scale,
        high=(before.sharpe + z_band * error) * scale,
        z=z,
        p_below=float(norm.cdf(z)),
        retention=after.sharpe / before.sharpe if before.sharpe > 0 else None,
        confidence=confidence,
        earlier_observations=before.observations,
        later_observations=after.observations,
    )


def newey_west_lags(observations: int) -> int:
    """Newey and West's (1994) lag for Bartlett's kernel: ``floor(4·(T/100)^(2/9))``."""
    if observations < 1:
        raise ValueError(f"observations must be positive, got {observations}")
    return math.floor(4.0 * math.pow(observations / 100.0, 2.0 / 9.0))


def _hac(centred: np.ndarray, lags: int) -> np.ndarray:
    """The long-run covariance of the rows of ``centred`` with Bartlett's weights."""
    size = centred.shape[0]
    covariance = centred.T @ centred / size
    for lag in range(1, lags + 1):
        weight = 1.0 - lag / (lags + 1.0)
        gamma = centred[lag:].T @ centred[:-lag] / size
        covariance += weight * (gamma + gamma.T)
    return np.asarray(covariance * size / (size - _SMALL_SAMPLE), dtype=np.float64)


def _two_sided(confidence: float) -> float:
    if not 0 < confidence < 1:
        raise ValueError(f"confidence must be between 0 and 1, got {confidence}")
    return float(norm.ppf(0.5 + confidence / 2.0))


def sharpe_difference(
    first: ArrayLike,
    second: ArrayLike,
    *,
    periods_per_year: float,
    confidence: float = 0.95,
    lags: int | None = None,
) -> SharpeDifference | None:
    """Ledoit and Wolf's test of ``first``'s Sharpe ratio less ``second``'s, paired bar by bar.

    The two series are returns over the same bars, in order: only the bars where both are
    finite count. The difference is that of the two ratios as the rest of the platform
    measures them (sample deviation, annualised with ``√periods_per_year``), so it matches
    the ratios shown beside it; scaling both sides leaves the test unchanged.

    Args:
        first: Returns of the first strategy, bar by bar.
        second: Returns of the second, over the same bars.
        periods_per_year: Bars in a year on their market.
        confidence: Level of the interval.
        lags: Autocovariances weighed in (Newey and West's rule by default; ``0`` assumes
            returns independent in time).

    Returns:
        The difference with its interval and p-value; ``None`` with fewer than
        :data:`MIN_COMMON` shared bars, a strategy whose returns never move, or a covariance
        that leaves no uncertainty to measure (two identical strategies).

    Raises:
        ValueError: Series of different lengths, a non-positive year, a confidence outside
            (0, 1) or negative lags.
    """
    a = np.asarray(first, dtype=np.float64).ravel()
    b = np.asarray(second, dtype=np.float64).ravel()
    if a.shape != b.shape:
        raise ValueError("both must cover the same bars")
    if not periods_per_year > 0:
        raise ValueError(f"periods_per_year must be positive, got {periods_per_year}")
    if lags is not None and lags < 0:
        raise ValueError(f"lags must not be negative, got {lags}")
    z = _two_sided(confidence)
    both = np.isfinite(a) & np.isfinite(b)
    a, b = a[both], b[both]
    size = int(a.size)
    if size < MIN_COMMON or np.ptp(a) == 0 or np.ptp(b) == 0:
        return None
    mean_a, mean_b = float(a.mean()), float(b.mean())
    square_a, square_b = float((a**2).mean()), float((b**2).mean())
    var_a, var_b = square_a - mean_a**2, square_b - mean_b**2
    if not (var_a > 0 and var_b > 0):
        return None
    gradient = np.array(
        [
            square_a / var_a**1.5,
            -square_b / var_b**1.5,
            -mean_a / (2.0 * var_a**1.5),
            mean_b / (2.0 * var_b**1.5),
        ]
    )
    centred = np.column_stack([a - mean_a, b - mean_b, a**2 - square_a, b**2 - square_b])
    used = newey_west_lags(size) if lags is None else min(lags, size - 1)
    psi = _hac(centred, used)
    variance = float(gradient @ psi @ gradient) / size
    alone = ([0, 2], [1, 3])
    each = sum(float(gradient[i] @ psi[np.ix_(i, i)] @ gradient[i]) for i in alone) / size
    # Two that move as one leave no uncertainty but rounding: nothing to tell apart.
    if not math.isfinite(variance) or not variance > _UNTOLD * each:
        return None
    # Population deviation in the test, sample deviation in what is shown: one factor.
    scale = math.sqrt(periods_per_year) * math.sqrt((size - 1) / size)
    point = (mean_a / math.sqrt(var_a) - mean_b / math.sqrt(var_b)) * scale
    error = math.sqrt(variance) * scale
    return SharpeDifference(
        point=point,
        low=point - z * error,
        high=point + z * error,
        standard_error=error,
        p_value=float(2.0 * norm.sf(abs(point) / error)),
        confidence=confidence,
        observations=size,
        lags=used,
    )


@dataclass(frozen=True, slots=True)
class FamilywiseTests:
    """Which of a family of tests survive Holm's correction.

    Attributes:
        p_values: The tests' p-values, in their order.
        adjusted: Each one adjusted for the family: it survives when this is at most
            ``level``.
        significant: Whether each one survives.
        level: The probability of any false claim among them that is allowed.
    """

    p_values: tuple[float, ...]
    adjusted: tuple[float, ...]
    significant: tuple[bool, ...]
    level: float


def holm(p_values: ArrayLike, *, level: float = 0.05) -> FamilywiseTests:
    """Holm's step-down correction: which tests survive at a familywise error rate.

    The smallest p-value is held to ``level / m``, the next to ``level / (m - 1)`` and so on,
    stopping at the first that fails: never less than Bonferroni keeps, and the same
    guarantee. The adjusted p-value of each is the smallest level at which it would survive.

    Raises:
        ValueError: A p-value outside [0, 1], or a level outside (0, 1).
    """
    values = tuple(float(p) for p in np.asarray(p_values, dtype=np.float64).ravel())
    if not 0 < level < 1:
        raise ValueError(f"level must be between 0 and 1, got {level}")
    if any(not 0 <= p <= 1 for p in values):
        raise ValueError("p-values must be between 0 and 1")
    count = len(values)
    adjusted = [0.0] * count
    running = 0.0
    for rank, index in enumerate(sorted(range(count), key=lambda i: values[i])):
        running = max(running, min(1.0, (count - rank) * values[index]))
        adjusted[index] = running
    return FamilywiseTests(
        p_values=values,
        adjusted=tuple(adjusted),
        significant=tuple(p <= level for p in adjusted),
        level=level,
    )
