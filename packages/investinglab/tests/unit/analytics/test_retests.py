"""Retests of a result on SYNTHETIC numbers: trades missed, profit by period, regimes, noise."""

from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from investinglab.analytics.validation import (
    Regime,
    noise_amplitude,
    noisy_bars,
    regime_performance,
    skipped_trades,
    temporal_stability,
    volatility_regimes,
)

FINITE = st.floats(min_value=-0.5, max_value=0.5, allow_nan=False)


def _closes(calm: int, wild: int, *, seed: int = 3) -> np.ndarray:
    """SYNTHETIC closes: a calm stretch, then a turbulent one."""
    rng = np.random.default_rng(seed)
    steps = np.concatenate((rng.normal(0, 0.002, calm), rng.normal(0, 0.05, wild)))
    return 100.0 * np.exp(np.cumsum(steps))


# ── Skipped trades ───────────────────────────────────────────────────────


def test_too_few_trades_cannot_be_skipped() -> None:
    assert skipped_trades([0.1, -0.05, 0.02, 0.03]) is None


def test_each_run_keeps_nine_tenths_of_the_trades() -> None:
    returns = [0.05, -0.02, 0.03, -0.01, 0.04, 0.02, -0.03, 0.01, 0.06, -0.02, 0.02, 0.01]

    found = skipped_trades(returns, runs=50, seed=1)

    assert found is not None
    assert (found.trades, found.kept, len(found.totals)) == (12, 11, 50)
    assert found.total == pytest.approx(sum(returns))
    assert all(total <= found.total + 0.03 + 1e-12 for total in found.totals)
    assert found.profitable == 1.0
    assert found.passed()
    assert found.p5 <= found.median


def test_skipping_nothing_keeps_the_total() -> None:
    found = skipped_trades([0.1, -0.2, 0.05, 0.05, -0.01], skip=0.0, runs=5)

    assert found is not None
    assert found.totals == pytest.approx([-0.01] * 5)
    assert found.profitable == 0.0
    assert not found.passed()


def test_the_same_seed_misses_the_same_trades() -> None:
    returns = np.linspace(-0.05, 0.08, 20)

    first = skipped_trades(returns, skip=0.3, seed=9)
    again = skipped_trades(returns, skip=0.3, seed=9)
    other = skipped_trades(returns, skip=0.3, seed=10)

    assert first is not None
    assert again is not None
    assert other is not None
    assert first.totals == again.totals
    assert first.totals != other.totals


@given(st.lists(FINITE, min_size=5, max_size=40), st.floats(min_value=0.0, max_value=0.9))
def test_a_total_lies_between_its_worst_and_best_trades(returns: list[float], skip: float) -> None:
    found = skipped_trades(returns, skip=skip, runs=10)

    assert found is not None
    ordered = sorted(returns)
    assert all(
        sum(ordered[: found.kept]) - 1e-9 <= total <= sum(ordered[-found.kept :]) + 1e-9
        for total in found.totals
    )


@pytest.mark.parametrize(
    ("returns", "settings", "message"),
    [
        ([0.1, float("nan"), 0.0, 0.0, 0.0], {}, "finite"),
        ([[0.1, 0.2]], {}, "one-dimensional"),
        ([0.1] * 5, {"skip": 0.95}, "skip"),
        ([0.1] * 5, {"skip": -0.1}, "skip"),
        ([0.1] * 5, {"runs": 0}, "at least one run"),
    ],
)
def test_skipped_trades_refuse_what_they_cannot_draw(
    returns: list[float], settings: dict[str, float], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        skipped_trades(returns, **settings)  # type: ignore[arg-type]


# ── Temporal stability ───────────────────────────────────────────────────


def test_too_few_bars_have_no_periods() -> None:
    assert temporal_stability([0.01] * 29) is None
    assert temporal_stability([0.01] * 11, buckets=4) is None


def test_a_profit_spread_over_the_history_is_stable() -> None:
    found = temporal_stability(np.full(100, 0.001))

    assert found is not None
    assert found.profits == pytest.approx([1.001**10 - 1] * 10)
    assert found.positive == 10
    assert found.positive_share == 1.0
    assert found.concentration == pytest.approx(0.1)
    assert found.stable


def test_a_profit_made_in_one_period_is_a_run_not_an_edge() -> None:
    returns = np.full(100, -0.0001)
    returns[55] = 0.5

    found = temporal_stability(returns)

    assert found is not None
    assert (found.best, found.positive) == (5, 1)
    assert found.concentration == pytest.approx(1.0)
    assert not found.stable


def test_without_a_profit_there_is_no_concentration() -> None:
    returns = np.full(40, -0.001)
    returns[7] = -0.05

    found = temporal_stability(returns, buckets=4)

    assert found is not None
    assert found.concentration is None
    assert found.worst == 0
    assert not found.stable


@given(st.lists(FINITE, min_size=30, max_size=120))
def test_the_periods_compound_to_the_whole(returns: list[float]) -> None:
    found = temporal_stability(returns)

    assert found is not None
    assert np.prod([1 + p for p in found.profits]) == pytest.approx(
        np.prod([1 + r for r in returns]), rel=1e-9
    )


def test_temporal_stability_needs_two_periods() -> None:
    with pytest.raises(ValueError, match="at least two periods"):
        temporal_stability([0.01] * 30, buckets=1)


# ── Noise ────────────────────────────────────────────────────────────────


def test_the_noise_is_a_share_of_the_mean_range() -> None:
    close = np.array([100.0, 101.0, 102.0])

    assert noise_amplitude(close + 2, close - 2, close) == pytest.approx(1.0)
    assert noise_amplitude(close, close, close, 0.5) == pytest.approx(0.5)  # moves stand in
    assert noise_amplitude(close[:1], close[:1], close[:1]) is None
    assert noise_amplitude(np.full(3, 5.0), np.full(3, 5.0), np.full(3, 5.0)) is None
    with pytest.raises(ValueError, match="positive"):
        noise_amplitude(close, close, close, 0.0)


def test_noisy_bars_stay_coherent() -> None:
    close = np.linspace(1.0, 3.0, 200)
    bars = {"open": close * 0.99, "high": close * 1.02, "low": close * 0.97, "close": close}

    noisy = noisy_bars(bars, 2.0, np.random.default_rng(5))

    assert noisy["high"] == pytest.approx(np.maximum.reduce(list(noisy.values())))
    assert noisy["low"] == pytest.approx(np.minimum.reduce(list(noisy.values())))
    assert (noisy["low"] >= 1e-9).all()
    assert not np.allclose(noisy["close"], close)


def test_a_noisy_history_takes_two_draws_a_bar() -> None:
    close = np.full(10, 100.0)
    bars = {"open": close, "high": close + 1, "low": close - 1, "close": close}
    rng, twin = np.random.default_rng(8), np.random.default_rng(8)

    noisy = noisy_bars(bars, 0.5, rng)
    shocks = twin.normal(0.0, 0.5, 10)
    twin.normal(0.0, 0.5, 10)

    assert noisy["close"] == pytest.approx(close + shocks)
    assert rng.random() == twin.random()


# ── Volatility regimes ───────────────────────────────────────────────────


def test_too_few_bars_have_no_regimes() -> None:
    assert volatility_regimes(_closes(10, 14)) is None


def test_calm_and_turbulent_stretches_are_told_apart() -> None:
    found = volatility_regimes(_closes(150, 150))

    assert found is not None
    assert found.labels[:21] == (None,) * 21  # the first volatility needs 20 real returns
    assert np.isnan(found.volatility[:21]).all()
    assert found.labels[60] is Regime.CALM
    assert found.labels[-1] is Regime.TURBULENT
    assert found.current is Regime.TURBULENT
    assert found.calm_below < found.turbulent_above
    counts = [found.count(regime) for regime in Regime]
    assert sum(counts) == 300 - 21
    assert found.switches >= 2


def test_hysteresis_keeps_a_regime_from_flickering() -> None:
    closes = 100.0 * np.exp(np.cumsum(np.random.default_rng(4).normal(0, 0.01, 400)))

    sticky = volatility_regimes(closes)
    jumpy = volatility_regimes(closes, hysteresis=0.0)

    assert sticky is not None
    assert jumpy is not None
    assert sticky.switches < jumpy.switches


@pytest.mark.parametrize(
    ("closes", "settings", "message"),
    [
        (np.full(30, -1.0), {}, "positive"),
        (np.full(30, 1.0), {"window": 1}, "window"),
        (np.full(30, 1.0), {"calm": 0.8, "turbulent": 0.2}, "Quantiles"),
        (np.full(30, 1.0), {"hysteresis": 1.0}, "hysteresis"),
    ],
)
def test_regimes_refuse_settings_out_of_range(
    closes: np.ndarray, settings: dict[str, float], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        volatility_regimes(closes, **settings)  # type: ignore[arg-type]


# ── Result by regime ─────────────────────────────────────────────────────


def test_the_result_is_split_by_regime() -> None:
    returns = [0.0, 0.01, 0.03, -0.02, 0.0, 0.0, 0.05]
    labels = [None, "calm", "calm", "calm", "normal", "normal", Regime.TURBULENT]

    calm, normal, turbulent = regime_performance(returns, labels) or ()

    assert (calm.bars, normal.bars, turbulent.bars) == (3, 2, 1)
    assert calm.share == pytest.approx(0.5)
    assert calm.mean == pytest.approx(0.02 / 3)
    assert calm.total == pytest.approx(1.01 * 1.03 * 0.98 - 1)
    assert calm.sharpe == pytest.approx(
        np.mean([0.01, 0.03, -0.02]) / np.std([0.01, 0.03, -0.02], ddof=1)
    )
    assert normal.mean == 0.0
    assert normal.sharpe is None  # no dispersion: no ratio, not a zero
    assert turbulent.mean is None  # one bar: too few
    assert turbulent.total is None


def test_without_regimes_there_is_no_split() -> None:
    assert regime_performance([0.01, 0.02], [None, None]) is None
    with pytest.raises(ValueError, match="one per bar"):
        regime_performance([0.01, 0.02], ["calm"])
    with pytest.raises(ValueError, match="stormy"):
        regime_performance([0.01], ["stormy"])
