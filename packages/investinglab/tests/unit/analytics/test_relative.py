"""A strategy against its benchmark: regression, HAC alpha, active returns and years.

Every series here is SYNTHETIC: drawn with a seed or written by hand.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from scipy.stats import t as student_t

from investinglab.analytics.relative import (
    MIN_RELATIVE,
    calendar_returns,
    relative_performance,
)
from investinglab.analytics.validation.comparison import newey_west_lags

YEAR = 252.0


def _days(size: int, start: str = "2025-01-02") -> pd.DatetimeIndex:
    return pd.bdate_range(start, periods=size, tz="UTC")


def _pair(size: int = 500, seed: int = 7) -> tuple[pd.Series, pd.Series]:
    """A SYNTHETIC strategy that carries 0.8 of its market plus 2 bp a bar and some noise."""
    rng = np.random.default_rng(seed)
    index = _days(size)
    market = rng.normal(0.0005, 0.01, size)
    noise = rng.normal(0.0, 0.002, size)
    own = 0.0002 + 0.8 * market + np.convolve(noise, [1.0, 0.6], mode="same")  # autocorrelated
    return pd.Series(own, index=index), pd.Series(market, index=index)


def _reference_t(own: np.ndarray, market: np.ndarray, lags: int) -> float:
    """The intercept's t, written out term by term (Newey and West, Bartlett's kernel)."""
    size = own.size
    x = np.column_stack((np.ones(size), market))
    coefficients = np.linalg.solve(x.T @ x, x.T @ own)
    residuals = own - x @ coefficients
    meat = np.zeros((2, 2))
    for lag in range(lags + 1):
        weight = 1.0 if lag == 0 else 1.0 - lag / (lags + 1.0)
        for row in range(lag, size):
            outer = np.outer(x[row] * residuals[row], x[row - lag] * residuals[row - lag])
            meat += weight * (outer if lag == 0 else outer + outer.T)
    bread = np.linalg.inv(x.T @ x)
    variance = (bread @ meat @ bread)[0, 0] * size / (size - 2)
    return float(coefficients[0] / math.sqrt(variance))


def test_the_regression_finds_the_beta_and_the_alpha_with_its_hac_error() -> None:
    own, market = _pair()

    found = relative_performance(own, market, periods_per_year=YEAR)

    assert found is not None
    slope, intercept = np.polyfit(market.to_numpy(), own.to_numpy(), 1)
    assert found.bars == 500
    assert found.beta == pytest.approx(slope)
    assert found.alpha == pytest.approx(intercept * YEAR)
    assert found.lags == newey_west_lags(500) == 5
    assert found.alpha_t is not None
    assert found.alpha_t == pytest.approx(_reference_t(own.to_numpy(), market.to_numpy(), 5))
    assert found.alpha_p == pytest.approx(2 * student_t.sf(abs(found.alpha_t), 498))
    # the residuals are autocorrelated: counting them as independent overstates the alpha's t
    without_lags = _reference_t(own.to_numpy(), market.to_numpy(), 0)
    assert 0 < found.alpha_t < without_lags
    correlation = float(np.corrcoef(own, market)[0, 1])
    assert found.correlation == pytest.approx(correlation)
    assert found.r_squared == pytest.approx(correlation**2)


def test_the_active_returns_give_the_tracking_error_and_the_information_ratio() -> None:
    own, market = _pair()

    found = relative_performance(own, market, periods_per_year=YEAR)

    assert found is not None
    active = (own - market).to_numpy()
    assert found.active_return == pytest.approx(active.mean() * YEAR)
    assert found.tracking_error == pytest.approx(active.std(ddof=1) * math.sqrt(YEAR))
    assert found.information_ratio == pytest.approx(found.active_return / found.tracking_error)


def test_capture_is_what_it_kept_of_the_rises_and_of_the_falls() -> None:
    index = _days(40)
    market = pd.Series([0.01, -0.01] * 20, index=index)
    own = market.where(market < 0, market * 2.0).where(market > 0, market * 0.5)

    found = relative_performance(own, market, periods_per_year=YEAR)

    assert found is not None
    assert found.up_capture == pytest.approx(2.0)
    assert found.down_capture == pytest.approx(0.5)


def test_a_market_that_only_rose_has_no_down_capture() -> None:
    index = _days(30)
    market = pd.Series(np.linspace(0.001, 0.003, 30), index=index)

    found = relative_performance(market * 1.5, market, periods_per_year=YEAR)

    assert found is not None
    assert found.up_capture == pytest.approx(1.5)
    assert found.down_capture is None


def test_a_strategy_that_is_its_market_plus_a_constant_has_no_tracking_error() -> None:
    _, market = _pair()

    found = relative_performance(market + 0.0001, market, periods_per_year=YEAR)

    assert found is not None
    assert found.tracking_error == pytest.approx(0.0, abs=1e-12)
    assert found.active_return == pytest.approx(0.0001 * YEAR)
    assert found.beta == pytest.approx(1.0)
    assert found.alpha == pytest.approx(0.0001 * YEAR)


def test_an_exact_fit_has_no_error_to_test_its_alpha_with() -> None:
    _, market = _pair()

    found = relative_performance(0.0003 + 0.5 * market, market, periods_per_year=YEAR)

    assert found is not None
    assert found.beta == pytest.approx(0.5)
    assert found.r_squared == pytest.approx(1.0)
    # what is left of the residuals is rounding: either no test or no doubt at all
    assert found.alpha_t is None or abs(found.alpha_t) > 1e6


def test_a_flat_benchmark_gives_no_regression_and_an_untested_alpha() -> None:
    own, market = _pair()
    flat = market * 0.0

    found = relative_performance(own, flat, periods_per_year=YEAR)

    assert found is not None
    assert (found.beta, found.alpha_t, found.alpha_p) == (None, None, None)
    assert (found.correlation, found.r_squared) == (None, None)
    assert found.alpha == pytest.approx(own.mean() * YEAR)
    assert (found.up_capture, found.down_capture) == (None, None)


def test_a_strategy_that_never_moves_has_no_correlation() -> None:
    _, market = _pair()

    found = relative_performance(market * 0.0, market, periods_per_year=YEAR)

    assert found is not None
    assert found.beta == pytest.approx(0.0, abs=1e-12)
    assert (found.correlation, found.r_squared) == (None, None)
    assert found.up_capture == pytest.approx(0.0)


def test_bars_missing_from_either_series_are_left_out_of_both() -> None:
    own, market = _pair()
    holed = own.copy()
    holed.iloc[10] = np.nan

    found = relative_performance(holed, market.iloc[:-5], periods_per_year=YEAR)
    expected = relative_performance(
        own.drop(own.index[10]).iloc[:-5],
        market.drop(market.index[10]).iloc[:-5],
        periods_per_year=YEAR,
    )

    assert found is not None
    assert expected is not None
    assert found.bars == 494
    assert found == expected


def test_too_few_bars_in_common_are_not_a_comparison() -> None:
    own, market = _pair(MIN_RELATIVE)

    assert relative_performance(own, market, periods_per_year=YEAR) is not None
    assert relative_performance(own.iloc[1:], market, periods_per_year=YEAR) is None


@pytest.mark.parametrize("periods", [0.0, -1.0, math.nan, math.inf])
def test_the_bars_in_a_year_must_be_a_positive_number(periods: float) -> None:
    own, market = _pair()

    with pytest.raises(ValueError, match="periods_per_year"):
        relative_performance(own, market, periods_per_year=periods)


def test_a_return_that_is_not_finite_is_refused() -> None:
    own, market = _pair()
    own.iloc[3] = math.inf

    with pytest.raises(ValueError, match="finite"):
        relative_performance(own, market, periods_per_year=YEAR)
    with pytest.raises(ValueError, match="finite"):
        calendar_returns(own, market)


def test_each_year_is_compounded_and_the_partial_ones_are_said() -> None:
    index = pd.bdate_range("2024-06-03", "2026-03-31", tz="UTC")
    own = pd.Series(0.001, index=index)
    market = pd.Series(-0.0005, index=index)

    found = calendar_returns(own, market)

    assert found["year"].tolist() == [2024, 2025, 2026]
    assert found["partial"].tolist() == [True, False, True]
    bars = [int((index.year == year).sum()) for year in (2024, 2025, 2026)]
    assert found["bars"].tolist() == bars
    assert found["strategy"].tolist() == pytest.approx([1.001**n - 1 for n in bars])
    assert found["benchmark"].tolist() == pytest.approx([0.9995**n - 1 for n in bars])
    assert found["difference"].tolist() == pytest.approx(
        (found["strategy"] - found["benchmark"]).tolist()
    )


def test_without_bars_there_are_no_years_and_without_times_no_calendar() -> None:
    empty = pd.Series([], index=pd.DatetimeIndex([], tz="UTC"), dtype="float64")

    assert calendar_returns(empty, empty).empty
    with pytest.raises(TypeError, match="time index"):
        calendar_returns(pd.Series([0.01, 0.02]), pd.Series([0.0, 0.01]))
