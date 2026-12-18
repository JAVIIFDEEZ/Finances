"""Ledoit and Wolf's paired Sharpe test and Holm's correction, on SYNTHETIC returns."""

from __future__ import annotations

import math

import numpy as np
import pytest

from investinglab.analytics.validation import (
    MIN_COMMON,
    holm,
    newey_west_lags,
    sharpe_difference,
    sharpe_moments,
)

YEAR = 252.0


def _pair(
    rng: np.random.Generator,
    size: int,
    *,
    means: tuple[float, float] = (0.0004, 0.0004),
    deviations: tuple[float, float] = (0.01, 0.01),
    correlation: float = 0.6,
    persistence: float = 0.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Two SYNTHETIC normal return series, correlated, each AR(1) with ``persistence``."""
    shocks = rng.multivariate_normal(
        [0.0, 0.0], [[1.0, correlation], [correlation, 1.0]], size=size
    )
    if persistence:
        for t in range(1, size):
            shocks[t] += persistence * shocks[t - 1]
        shocks *= math.sqrt(1.0 - persistence**2)  # the same variance as without memory
    first = means[0] + deviations[0] * shocks[:, 0]
    second = means[1] + deviations[1] * shocks[:, 1]
    return first, second


@pytest.mark.parametrize(
    ("observations", "lags"), [(1, 1), (100, 4), (250, 4), (500, 5), (1000, 6)]
)
def test_the_lag_follows_newey_and_west(observations: int, lags: int) -> None:
    assert newey_west_lags(observations) == lags


def test_a_lag_needs_observations() -> None:
    with pytest.raises(ValueError, match="positive"):
        newey_west_lags(0)


def test_the_difference_is_that_of_the_ratios_shown() -> None:
    a, b = _pair(np.random.default_rng(1), 500, means=(0.001, 0.0002))

    found = sharpe_difference(a, b, periods_per_year=YEAR)

    first, second = sharpe_moments(a), sharpe_moments(b)
    assert found is not None
    assert first is not None
    assert second is not None
    assert found.point == pytest.approx((first.sharpe - second.sharpe) * math.sqrt(YEAR))
    assert found.low < found.point < found.high
    assert found.high - found.point == pytest.approx(1.959964 * found.standard_error)
    assert (found.observations, found.lags, found.confidence) == (500, 5, 0.95)


def test_swapping_the_two_turns_the_sign_and_nothing_else() -> None:
    a, b = _pair(np.random.default_rng(2), 400, means=(0.0008, 0.0001), persistence=0.2)

    ab = sharpe_difference(a, b, periods_per_year=YEAR)
    ba = sharpe_difference(b, a, periods_per_year=YEAR)

    assert ab is not None
    assert ba is not None
    assert ba.point == pytest.approx(-ab.point)
    assert ba.standard_error == pytest.approx(ab.standard_error)
    assert ba.p_value == pytest.approx(ab.p_value)
    assert (ba.low, ba.high) == pytest.approx((-ab.high, -ab.low))


def test_without_memory_its_error_is_jobson_and_korkie_s_with_memmel_s_correction() -> None:
    """For normal returns independent in time, the two tests agree in large samples."""
    size, rho = 20_000, 0.5
    a, b = _pair(np.random.default_rng(3), size, means=(0.0006, 0.0002), correlation=rho)

    found = sharpe_difference(a, b, periods_per_year=YEAR, lags=0)

    sa, sb = a.mean() / a.std(), b.mean() / b.std()
    rho_hat = float(np.corrcoef(a, b)[0, 1])
    memmel = (2 - 2 * rho_hat + 0.5 * (sa**2 + sb**2 - 2 * sa * sb * rho_hat**2)) / size
    assert found is not None
    assert found.standard_error == pytest.approx(math.sqrt(memmel * YEAR), rel=0.03)


def test_the_robust_covariance_is_bartlett_s_with_ledoit_and_wolf_s_factor() -> None:
    a, b = _pair(np.random.default_rng(4), 60, persistence=0.3)
    lags = 3

    found = sharpe_difference(a, b, periods_per_year=YEAR, lags=lags)

    size = a.size
    ma, mb, ga, gb = a.mean(), b.mean(), (a**2).mean(), (b**2).mean()
    va, vb = ga - ma**2, gb - mb**2
    gradient = np.array([ga / va**1.5, -gb / vb**1.5, -ma / (2 * va**1.5), mb / (2 * vb**1.5)])
    y = np.column_stack([a - ma, b - mb, a**2 - ga, b**2 - gb])
    psi = np.zeros((4, 4))
    for j in range(-lags, lags + 1):  # every autocovariance, one at a time
        weight = 1 - abs(j) / (lags + 1)
        for t in range(size):
            if 0 <= t - j < size:
                psi += weight * np.outer(y[t], y[t - j]) / size
    psi *= size / (size - 4)
    error = math.sqrt(gradient @ psi @ gradient / size) * math.sqrt(YEAR * (size - 1) / size)
    assert found is not None
    assert found.standard_error == pytest.approx(error)


def test_equal_ratios_are_told_apart_about_as_often_as_the_level_allows() -> None:
    """Its size: with the same true Sharpe ratio, it rejects near 5 % of the time."""
    rng = np.random.default_rng(5)
    runs = 300
    rejected = 0
    for _ in range(runs):
        a, b = _pair(rng, 500)
        found = sharpe_difference(a, b, periods_per_year=YEAR)
        assert found is not None
        rejected += found.p_value < 0.05
    assert 0.02 <= rejected / runs <= 0.09


def test_returns_with_memory_need_the_robust_covariance() -> None:
    """With persistent returns, ignoring the autocovariances rejects equal ratios too often."""
    rng = np.random.default_rng(6)
    runs = 300
    robust = naive = 0
    for _ in range(runs):
        a, b = _pair(rng, 1000, correlation=0.3, persistence=0.3)
        hac = sharpe_difference(a, b, periods_per_year=YEAR)
        iid = sharpe_difference(a, b, periods_per_year=YEAR, lags=0)
        assert hac is not None
        assert iid is not None
        robust += hac.p_value < 0.05
        naive += iid.p_value < 0.05
    assert robust / runs <= 0.10
    assert naive > robust


def test_its_interval_covers_the_true_difference_at_its_level() -> None:
    rng = np.random.default_rng(7)
    means, deviations = (0.0008, 0.0003), (0.012, 0.008)
    true = (means[0] / deviations[0] - means[1] / deviations[1]) * math.sqrt(YEAR)
    runs = 300
    covered = 0
    for _ in range(runs):
        a, b = _pair(rng, 750, means=means, deviations=deviations, correlation=0.4)
        found = sharpe_difference(a, b, periods_per_year=YEAR)
        assert found is not None
        covered += found.low <= true <= found.high
    assert 0.90 <= covered / runs <= 0.98


def test_a_wide_gap_over_enough_bars_is_found() -> None:
    """Its power: 2.5 against nothing, over four years of independent days."""
    rng = np.random.default_rng(8)
    edge = 2.5 / math.sqrt(YEAR) * 0.01
    runs = 100
    found = 0
    for _ in range(runs):
        a, b = _pair(rng, 1000, means=(edge, 0.0), correlation=0.0)
        test = sharpe_difference(a, b, periods_per_year=YEAR)
        assert test is not None
        found += test.excludes_zero and test.point > 0
    assert found / runs >= 0.8


def test_only_the_bars_both_have_count() -> None:
    a, b = _pair(np.random.default_rng(9), 200)
    a[:5] = np.nan
    b[-3:] = np.inf

    found = sharpe_difference(a, b, periods_per_year=YEAR)
    kept = sharpe_difference(a[5:-3], b[5:-3], periods_per_year=YEAR)

    assert found is not None
    assert found == kept
    assert found.observations == 192


def test_what_cannot_be_measured_is_none() -> None:
    a, b = _pair(np.random.default_rng(10), 200)

    assert (
        sharpe_difference(a[: MIN_COMMON - 1], b[: MIN_COMMON - 1], periods_per_year=YEAR) is None
    )
    assert sharpe_difference(a, np.zeros_like(a), periods_per_year=YEAR) is None  # never moved
    assert sharpe_difference(a, a, periods_per_year=YEAR) is None  # one strategy twice
    flat = np.full_like(a, 1e9)
    flat[0] += 1e-6  # it moved, by less than its variance can hold
    assert sharpe_difference(flat, b, periods_per_year=YEAR) is None
    assert sharpe_difference(a[:MIN_COMMON], b[:MIN_COMMON], periods_per_year=YEAR) is not None


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"periods_per_year": 0.0}, "periods_per_year"),
        ({"periods_per_year": YEAR, "confidence": 1.0}, "confidence"),
        ({"periods_per_year": YEAR, "lags": -1}, "lags"),
    ],
)
def test_an_ill_posed_test_is_refused(kwargs: dict[str, float], match: str) -> None:
    a, b = _pair(np.random.default_rng(11), 100)
    with pytest.raises(ValueError, match=match):
        sharpe_difference(a, b, **kwargs)  # type: ignore[arg-type]


def test_two_series_over_different_bars_are_refused() -> None:
    with pytest.raises(ValueError, match="same bars"):
        sharpe_difference(np.ones(30), np.ones(31), periods_per_year=YEAR)


def test_holm_holds_the_smallest_p_value_to_the_level_over_the_family() -> None:
    tests = holm([0.01, 0.04, 0.03, 0.005], level=0.05)

    assert tests.adjusted == pytest.approx((0.03, 0.06, 0.06, 0.02))
    assert tests.significant == (True, False, False, True)
    assert tests.p_values == (0.01, 0.04, 0.03, 0.005)
    assert tests.level == 0.05


def test_holm_keeps_at_least_what_bonferroni_keeps() -> None:
    p_values = [0.001, 0.012, 0.013, 0.2, 0.9]
    bonferroni = [p * len(p_values) <= 0.05 for p in p_values]

    tests = holm(p_values, level=0.05)

    assert all(t or not b for t, b in zip(tests.significant, bonferroni, strict=True))
    assert tests.significant == (True, True, True, False, False)  # Bonferroni keeps one
    assert max(tests.adjusted) <= 1.0


def test_holm_of_nothing_is_nothing() -> None:
    tests = holm([])
    assert (tests.p_values, tests.adjusted, tests.significant) == ((), (), ())


@pytest.mark.parametrize(("p_values", "level"), [([1.2], 0.05), ([0.5], 0.0), ([0.5], 1.0)])
def test_holm_refuses_what_is_not_a_probability(p_values: list[float], level: float) -> None:
    with pytest.raises(ValueError, match="between 0 and 1"):
        holm(p_values, level=level)
