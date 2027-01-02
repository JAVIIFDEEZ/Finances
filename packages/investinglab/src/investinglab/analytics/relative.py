"""What a strategy did against simply holding its market: the relative tear sheet.

A backtest's own figures (return, Sharpe, drawdown) do not say whether the strategy added
anything to owning the instrument. Against a benchmark, bar by bar:

* :func:`relative_performance` regresses the strategy's returns on the benchmark's,
  ``r = a + b·m + e``. The alpha's error is Newey and West's (Bartlett's kernel with their
  1994 lag), because a strategy that holds positions for several bars has autocorrelated
  residuals, and its t follows Student's with ``n - 2`` degrees of freedom. It adds the
  tracking error and information ratio of the active returns ``r - m``, the correlation and
  the up- and down-market capture.
* :func:`calendar_returns` compounds both, year by year, and says which years are partial.

Every figure is arithmetic and per bar, annualised by multiplying by the bars in a year (the
volatilities, by its square root). Nothing is filled in: a bar missing from either series is
left out of both.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

import numpy as np
import pandas as pd
from scipy.stats import t as student_t

from investinglab.analytics.validation.comparison import newey_west_lags

__all__ = [
    "MIN_RELATIVE",
    "RelativePerformance",
    "calendar_returns",
    "relative_performance",
]

MIN_RELATIVE: Final = 20
"""Fewest bars in common for a regression worth reporting (and a HAC error worth trusting)."""

_DECEMBER: Final = 12
_REGRESSORS: Final = 2


@dataclass(frozen=True, slots=True)
class RelativePerformance:
    """A strategy's returns against a benchmark's, bar by bar.

    Attributes:
        bars: Bars both were observed on.
        alpha: Annualised intercept of the regression: the return not explained by the
            benchmark.
        alpha_t: Its t statistic, with Newey and West's error.
        alpha_p: Its two-sided p-value (Student's t with ``bars - 2`` degrees of freedom).
        beta: Slope of the regression: how much of the benchmark's move it carries.
        correlation: Of the two return series.
        r_squared: Share of the strategy's variance the benchmark explains.
        active_return: Annualised mean of the active returns (strategy less benchmark).
        tracking_error: Annualised standard deviation of the active returns.
        information_ratio: Active return over tracking error; ``None`` without tracking error.
        up_capture: Its mean return over the benchmark's, on the bars the benchmark rose;
            ``None`` if it never rose.
        down_capture: The same on the bars the benchmark fell; ``None`` if it never fell.
        lags: Bartlett lags of the alpha's error.
    """

    bars: int
    alpha: float
    alpha_t: float | None
    alpha_p: float | None
    beta: float | None
    correlation: float | None
    r_squared: float | None
    active_return: float
    tracking_error: float
    information_ratio: float | None
    up_capture: float | None
    down_capture: float | None
    lags: int


def _paired(returns: pd.Series, benchmark: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    joined = pd.concat([returns, benchmark], axis=1, join="inner").dropna()
    values = joined.to_numpy(dtype=np.float64)
    if not np.all(np.isfinite(values)):
        raise ValueError("returns must be finite")
    return values[:, 0], values[:, 1]


def _alpha_error(design: np.ndarray, residuals: np.ndarray, lags: int) -> float:
    """Newey and West's standard error of the intercept, with the ``n/(n - k)`` correction."""
    size = design.shape[0]
    scores = design * residuals[:, None]
    meat = scores.T @ scores
    for lag in range(1, lags + 1):
        weight = 1.0 - lag / (lags + 1.0)
        gamma = scores[lag:].T @ scores[:-lag]
        meat += weight * (gamma + gamma.T)
    bread = np.linalg.inv(design.T @ design)
    covariance = bread @ meat @ bread * size / (size - _REGRESSORS)
    return math.sqrt(max(float(covariance[0, 0]), 0.0))


def _capture(returns: np.ndarray, benchmark: np.ndarray, bars: np.ndarray) -> float | None:
    if not bars.any():
        return None
    moved = float(benchmark[bars].mean())
    return float(returns[bars].mean()) / moved


def relative_performance(
    returns: pd.Series, benchmark: pd.Series, *, periods_per_year: float
) -> RelativePerformance | None:
    """Regress a strategy's returns on a benchmark's and measure the active returns.

    Args:
        returns: The strategy's return at each bar.
        benchmark: The benchmark's, on the same index (bars missing from either are left out
            of both).
        periods_per_year: Bars in a year, to annualise.

    Returns:
        The comparison, or ``None`` with fewer than :data:`MIN_RELATIVE` bars in common.

    Raises:
        ValueError: A return that is not finite, or ``periods_per_year`` not positive.
    """
    if not (math.isfinite(periods_per_year) and periods_per_year > 0):
        raise ValueError(f"periods_per_year must be positive, got {periods_per_year}")
    own, market = _paired(returns, benchmark)
    size = own.size
    if size < MIN_RELATIVE:
        return None
    active = own - market
    tracking = float(active.std(ddof=1)) * math.sqrt(periods_per_year)
    active_mean = float(active.mean()) * periods_per_year
    lags = newey_west_lags(size)
    market_varies = bool(np.ptp(market) > 0.0)
    own_varies = bool(np.ptp(own) > 0.0)
    if market_varies:
        design = np.column_stack((np.ones(size), market))
        coefficients, *_ = np.linalg.lstsq(design, own, rcond=None)
        intercept, slope = float(coefficients[0]), float(coefficients[1])
        error = _alpha_error(design, own - design @ coefficients, lags)
        statistic = intercept / error if error > 0.0 else None
        beta: float | None = slope
    else:  # nothing to regress on: the alpha is the mean, untested
        intercept, statistic, beta = float(own.mean()), None, None
    correlation = float(np.corrcoef(own, market)[0, 1]) if market_varies and own_varies else None
    return RelativePerformance(
        bars=size,
        alpha=intercept * periods_per_year,
        alpha_t=statistic,
        alpha_p=None
        if statistic is None
        else float(2.0 * student_t.sf(abs(statistic), size - _REGRESSORS)),
        beta=beta,
        correlation=correlation,
        r_squared=None if correlation is None else correlation**2,
        active_return=active_mean,
        tracking_error=tracking,
        information_ratio=active_mean / tracking if tracking > 0.0 else None,
        up_capture=_capture(own, market, market > 0.0),
        down_capture=_capture(own, market, market < 0.0),
        lags=lags,
    )


def calendar_returns(returns: pd.Series, benchmark: pd.Series) -> pd.DataFrame:
    """Compound a strategy's returns and a benchmark's within each calendar year.

    Args:
        returns: The strategy's return at each bar, on a time index.
        benchmark: The benchmark's (bars missing from either are left out of both).

    Returns:
        One row per year, oldest first, with columns ``year``, ``strategy``, ``benchmark``,
        ``difference`` (strategy less benchmark), ``bars`` and ``partial`` (``True`` unless
        the year has bars in both January and December).

    Raises:
        ValueError: A return that is not finite.
        TypeError: An index that is not of times.
    """
    joined = pd.concat([returns, benchmark], axis=1, join="inner").dropna()
    if not isinstance(joined.index, pd.DatetimeIndex):
        raise TypeError("returns need a time index")
    values = joined.to_numpy(dtype=np.float64)
    if not np.all(np.isfinite(values)):
        raise ValueError("returns must be finite")
    index = joined.index
    years = index.year.to_numpy()
    months = index.month.to_numpy()
    rows = []
    for year in np.unique(years):
        inside = years == year
        own, market = (float(np.prod(1.0 + values[inside, column]) - 1.0) for column in (0, 1))
        seen = months[inside]
        rows.append(
            {
                "year": int(year),
                "strategy": own,
                "benchmark": market,
                "difference": own - market,
                "bars": int(inside.sum()),
                "partial": not (int(seen.min()) == 1 and int(seen.max()) == _DECEMBER),
            }
        )
    columns = ["year", "strategy", "benchmark", "difference", "bars", "partial"]
    return pd.DataFrame(rows, columns=columns)
