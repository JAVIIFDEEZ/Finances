"""A forward record's Sharpe ratio against its backtest's (ADR-0095), on SYNTHETIC returns."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy.stats import kurtosis, norm, skew

from investinglab.analytics.validation import MIN_COMMON, sharpe_consistency

YEAR = 252.0


def _returns(rng: np.random.Generator, size: int, mean: float = 0.0005) -> np.ndarray:
    """SYNTHETIC daily returns, normal and independent."""
    return rng.normal(mean, 0.01, size)


def _error(values: np.ndarray) -> float:
    """The per-period Sharpe ratio's standard error, written out term by term."""
    sharpe = values.mean() / values.std(ddof=1)
    gamma3, gamma4 = skew(values), kurtosis(values, fisher=False)
    return math.sqrt((1 - gamma3 * sharpe + (gamma4 - 1) / 4 * sharpe**2) / (values.size - 1))


def test_the_gap_is_measured_against_both_errors() -> None:
    rng = np.random.default_rng(1)
    backtest, forward = _returns(rng, 750, mean=0.001), _returns(rng, 120, mean=-0.0002)

    found = sharpe_consistency(backtest, forward, periods_per_year=YEAR)

    assert found is not None
    before = backtest.mean() / backtest.std(ddof=1)
    after = forward.mean() / forward.std(ddof=1)
    error = math.hypot(_error(backtest), _error(forward))
    assert found.earlier == pytest.approx(before * math.sqrt(YEAR))
    assert found.later == pytest.approx(after * math.sqrt(YEAR))
    assert found.z == pytest.approx((after - before) / error)
    assert found.p_below == pytest.approx(norm.cdf(found.z))
    z = norm.ppf(0.975)
    assert found.low == pytest.approx((before - z * error) * math.sqrt(YEAR))
    assert found.high == pytest.approx((before + z * error) * math.sqrt(YEAR))
    assert (found.earlier_observations, found.later_observations) == (750, 120)
    assert found.retention == pytest.approx(after / before)


def test_a_record_that_kept_its_backtest_s_ratio_is_called_below_about_as_often_as_the_level() -> (
    None
):
    rng = np.random.default_rng(7)
    below = 0
    draws = 600
    for _ in range(draws):
        found = sharpe_consistency(_returns(rng, 500), _returns(rng, 120), periods_per_year=YEAR)
        assert found is not None
        below += found.below()
    assert 0.02 < below / draws < 0.09


def test_a_record_far_below_its_backtest_over_enough_days_is_found() -> None:
    rng = np.random.default_rng(3)

    found = sharpe_consistency(
        _returns(rng, 1000, mean=0.0015), _returns(rng, 500, mean=-0.0005), periods_per_year=YEAR
    )

    assert found is not None
    assert found.below()
    assert found.later < found.low


def test_a_short_forward_record_is_not_told_apart_from_noise() -> None:
    rng = np.random.default_rng(5)

    found = sharpe_consistency(
        _returns(rng, 1000, mean=0.0008), _returns(rng, 25, mean=-0.0002), periods_per_year=YEAR
    )

    assert found is not None
    assert not found.below()  # a month says little
    assert found.high - found.low > 4  # ...and its band says so


def test_a_share_of_a_loss_says_nothing() -> None:
    rng = np.random.default_rng(11)

    found = sharpe_consistency(
        _returns(rng, 500, mean=-0.001), _returns(rng, 100), periods_per_year=YEAR
    )

    assert found is not None
    assert found.earlier < 0
    assert found.retention is None


def test_what_cannot_be_measured_is_none() -> None:
    rng = np.random.default_rng(13)
    assert MIN_COMMON == 20
    assert sharpe_consistency(_returns(rng, 500), _returns(rng, 19), periods_per_year=YEAR) is None
    assert sharpe_consistency(_returns(rng, 19), _returns(rng, 500), periods_per_year=YEAR) is None
    assert sharpe_consistency(np.zeros(500), _returns(rng, 100), periods_per_year=YEAR) is None
    assert sharpe_consistency(_returns(rng, 500), [np.nan] * 100, periods_per_year=YEAR) is None


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"periods_per_year": 0.0}, "periods_per_year"),
        ({"periods_per_year": math.inf}, "periods_per_year"),
        ({"periods_per_year": YEAR, "confidence": 1.0}, "confidence"),
    ],
)
def test_an_ill_posed_comparison_is_refused(kwargs: dict[str, float], match: str) -> None:
    rng = np.random.default_rng(17)
    with pytest.raises(ValueError, match=match):
        sharpe_consistency(_returns(rng, 100), _returns(rng, 100), **kwargs)
