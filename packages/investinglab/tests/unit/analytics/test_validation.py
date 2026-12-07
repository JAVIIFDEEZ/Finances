"""Uncertainty, significance and purged splits on SYNTHETIC inputs (ADR-0052)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from investinglab.analytics.validation import (
    benjamini_hochberg,
    edge_test,
    gap,
    leakage_report,
    mcnemar,
    min_track_record_length,
    probabilistic_sharpe_ratio,
    purged_splits,
    sharpe_confidence_interval,
    sharpe_moments,
    sharpe_standard_error,
    wilson_interval,
)

RNG = np.random.default_rng(7)
GOOD = RNG.normal(0.002, 0.01, 1_000)  # SYNTHETIC: a clear edge
NOISE = RNG.normal(0.0, 0.01, 60)  # SYNTHETIC: none to speak of


def test_a_long_clear_edge_is_significant_and_a_short_one_is_not() -> None:
    strong = sharpe_confidence_interval(GOOD, periods_per_year=252)
    weak = sharpe_confidence_interval(NOISE, periods_per_year=252)

    assert strong is not None
    assert weak is not None
    assert strong.excludes_zero
    assert not weak.excludes_zero
    assert strong.low < strong.point < strong.high
    assert probabilistic_sharpe_ratio(GOOD, periods_per_year=252) > 0.99
    assert min_track_record_length(GOOD, periods_per_year=252) < len(GOOD)


@pytest.mark.parametrize("returns", [GOOD, NOISE, -GOOD], ids=["edge", "noise", "loss"])
def test_moments_computed_once_give_the_same_figures(returns: np.ndarray) -> None:
    moments = sharpe_moments(returns)
    assert moments is not None

    assert sharpe_confidence_interval(moments, periods_per_year=252) == (
        sharpe_confidence_interval(returns, periods_per_year=252)
    )
    assert sharpe_standard_error(moments) == sharpe_standard_error(returns)
    for benchmark in (0.0, 0.5):
        assert probabilistic_sharpe_ratio(
            moments, periods_per_year=252, benchmark=benchmark
        ) == probabilistic_sharpe_ratio(returns, periods_per_year=252, benchmark=benchmark)
        assert min_track_record_length(
            moments, periods_per_year=252, benchmark=benchmark
        ) == min_track_record_length(returns, periods_per_year=252, benchmark=benchmark)


def test_the_psr_and_the_interval_tell_the_same_story() -> None:
    """At a zero benchmark, PSR above 97.5 % is the 95 % interval's lower end above zero."""
    for returns in (GOOD, NOISE, GOOD[:80], -GOOD):
        interval = sharpe_confidence_interval(returns, periods_per_year=365)
        psr = probabilistic_sharpe_ratio(returns, periods_per_year=365)
        assert interval is not None
        assert (psr > 0.975) == interval.excludes_zero


def test_negative_skew_and_fat_tails_widen_the_uncertainty() -> None:
    calm = RNG.normal(0.001, 0.01, 2_000)
    crashes = np.where(RNG.random(2_000) < 0.03, -0.06, 0.0028) + RNG.normal(0.0, 0.004, 2_000)
    scale = calm.std() / crashes.std()  # the same volatility, the same Sharpe roughly
    crashes = crashes * scale

    moments = sharpe_moments(crashes)

    assert moments is not None
    assert moments.skewness < -1
    assert moments.kurtosis > 3
    assert moments.variance_numerator > 1


def test_what_cannot_be_estimated_is_said_never_zero() -> None:
    for returns in ([0.01, 0.02], [0.001] * 30, [np.nan] * 10):
        assert sharpe_moments(returns) is None
        assert math.isnan(sharpe_standard_error(returns))
        assert sharpe_confidence_interval(returns, periods_per_year=252) is None
        assert math.isnan(probabilistic_sharpe_ratio(returns, periods_per_year=252))
        assert math.isnan(min_track_record_length(returns, periods_per_year=252))
    assert min_track_record_length(-GOOD, periods_per_year=252) == math.inf  # no history is enough
    with pytest.raises(ValueError, match="confidence"):
        sharpe_confidence_interval(GOOD, periods_per_year=252, confidence=1.5)


def test_wilson_stays_inside_zero_and_one_and_needs_trials() -> None:
    none = wilson_interval(0, 10)
    every = wilson_interval(10, 10)

    assert none is not None
    assert every is not None
    assert none.low == 0.0
    assert none.high > 0
    assert every.high == 1.0
    assert every.low < 1
    assert wilson_interval(0, 0) is None
    with pytest.raises(ValueError, match="successes must be from 0 to 10"):
        wilson_interval(11, 10)


def test_an_edge_is_its_intervals_lower_end_above_the_baseline() -> None:
    four_points = edge_test(270, 500, baseline=0.5)  # 54 % over 50 %: 1.8 deviations
    clear = edge_test(600, 1_000, baseline=0.5)

    assert four_points is not None
    assert clear is not None
    assert four_points.edge == pytest.approx(0.04)
    assert not four_points.significant
    assert clear.significant
    assert clear.edge_low < clear.edge < clear.edge_high
    assert edge_test(0, 0, baseline=0.5) is None


def test_benjamini_hochberg_keeps_the_smallest_and_says_how_many() -> None:
    found = benjamini_hochberg([0.2, 0.001, 0.04, 0.008], fdr=0.1)

    assert found.significant == (False, True, True, True)
    assert found.discoveries == 3
    assert found.threshold == pytest.approx(3 / 4 * 0.1)
    assert benjamini_hochberg([], fdr=0.1).discoveries == 0
    with pytest.raises(ValueError, match="p-values must be between 0 and 1"):
        benjamini_hochberg([1.2])
    with pytest.raises(ValueError, match="fdr"):
        benjamini_hochberg([0.1], fdr=0.0)


def test_mcnemar_reads_only_the_rows_they_disagree_on() -> None:
    a = np.array([True] * 50 + [False] * 50)
    b = a.copy()
    b[50:70] = True  # B also gets twenty of A's misses right

    found = mcnemar(a, b)
    same = mcnemar(a, a)

    assert found is not None
    assert (found.b_only, found.a_only, found.discordant) == (20, 0, 20)
    assert found.better()
    assert found.accuracy_delta == pytest.approx(0.2)
    assert same is not None
    assert same.p_value == 1.0
    assert not same.better()
    assert mcnemar([], []) is None
    with pytest.raises(ValueError, match="same rows"):
        mcnemar([True], [True, False])


def test_purged_splits_leave_the_gap_between_training_and_test() -> None:
    splits = purged_splits(600, 5, horizon=5, embargo=0.01)

    assert len(splits) == 5
    for split in splits:
        assert split.train[-1] + 1 + gap(600, horizon=5, embargo=0.01) == split.test[0]
    assert splits[-1].test[-1] == 599  # the last takes the remainder
    plain = purged_splits(600, 5, horizon=0, embargo=0.0)
    assert all(s.train[-1] + 1 == s.test[0] for s in plain)  # plain time-series splits


def test_a_split_left_without_training_is_dropped_and_reported() -> None:
    report = leakage_report(300, 3, horizon=60, embargo=0.05)

    assert report.splits == 3
    assert report.usable == len(purged_splits(300, 3, horizon=60, embargo=0.05))
    assert report.usable < 3
    assert report.gap == 60 + 15
    assert report.removed > 0


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ((100, 1, 5, 0.01), "at least 2"),
        ((100, 3, -1, 0.01), "horizon"),
        ((100, 3, 5, 1.5), "embargo"),
        ((3, 5, 1, 0.0), "too few"),
    ],
)
def test_impossible_splits_are_refused(args: tuple[int, int, int, float], message: str) -> None:
    n, k, horizon, embargo = args
    with pytest.raises(ValueError, match=message):
        purged_splits(n, k, horizon=horizon, embargo=embargo)
