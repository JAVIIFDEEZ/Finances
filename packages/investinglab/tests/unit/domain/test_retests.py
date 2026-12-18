"""The retest cascade of a strategy on SYNTHETIC series (ADR-0063)."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.backtest import CostModel, SizingMode, SizingModel
from investinglab.analytics.search import Block, Leg, Operator, Slope, StrategySpec
from investinglab.analytics.validation import Regime, SkippedTrades, TemporalStability
from investinglab.domain import (
    DomainError,
    NoiseTest,
    ParameterSensitivity,
    PriceAdjustment,
    PriceSeries,
    Retest,
    RetestCascade,
    StartingBarTest,
    backtest_strategy,
    market_costs,
    noise_test,
    parameter_sensitivity,
    retest_cascade,
    starting_bar_test,
)
from investinglab.domain import retests as retests_module
from support.factories import gbm_prices, make_series

if TYPE_CHECKING:
    from collections.abc import Sequence

SMA_3 = Leg("SMA", {"window": 3})
MOMENTUM = StrategySpec(
    entry=Block((Slope(SMA_3, Operator.RISING, 1),)),
    exit=Block((Slope(SMA_3, Operator.FALLING, 1),)),
)
NEVER = StrategySpec(  # on a rising series a moving average never falls
    entry=Block((Slope(SMA_3, Operator.FALLING, 1),)),
    exit=Block((Slope(SMA_3, Operator.RISING, 1),)),
)
COSTS = CostModel(commission_bps=10.0, slippage_bps=5.0)


def _series(n: int = 160, *, seed: int = 11, volume: bool = True) -> PriceSeries:
    """SYNTHETIC bars with a range, opening at the previous close, and a volume."""
    close = gbm_prices(n, sigma=0.4, seed=seed)
    opens = np.concatenate(([close[0]], close[:-1]))
    base = make_series(close)
    frame = pd.DataFrame(
        {
            "open": opens,
            "high": np.maximum(opens, close) * 1.01,
            "low": np.minimum(opens, close) * 0.99,
            "close": close,
        },
        index=base.bars.index,
    )
    if volume:
        frame["volume"] = np.linspace(1_000.0, 2_000.0, n)
    return base.with_bars(frame)


def _rising(n: int = 120) -> PriceSeries:
    return make_series(np.linspace(100.0, 200.0, n), ohlc=True)


def _sharpe(series: PriceSeries, strategy: StrategySpec, **market: object) -> float | None:
    found = backtest_strategy(series, strategy, costs=COSTS, **market).significance().sharpe  # type: ignore[arg-type]
    return None if found is None else found.point


# ── Noise ────────────────────────────────────────────────────────────────


def test_the_noise_test_backtests_histories_with_noise() -> None:
    series = _series()

    found = noise_test(series, MOMENTUM, costs=COSTS, seed=3)
    again = noise_test(series, MOMENTUM, costs=COSTS, seed=3)
    other = noise_test(series, MOMENTUM, costs=COSTS, seed=4, runs=3)

    assert found is not None
    assert again is not None
    assert other is not None
    assert found.observed == pytest.approx(_sharpe(series, MOMENTUM))
    assert len(found.sharpes) == 10
    assert found.sharpes == again.sharpes
    assert len(other.sharpes) == 3
    assert found.sharpes[:3] != other.sharpes
    assert found.amplitude > 0
    assert found.fraction == 0.25
    assert 0 <= found.positive <= 1
    assert found.passed() is (found.positive >= 0.6)


def test_the_noise_keeps_the_dates_the_volume_and_the_adjustment() -> None:
    series = _series()
    adjusted = series.with_bars(series.bars.assign(adj_close=series.bars["close"] * 0.5))
    seen: list[PriceSeries] = []
    real = backtest_strategy

    def spy(prices: PriceSeries, strategy: StrategySpec, **market: object) -> object:
        seen.append(prices)
        return real(prices, strategy, **market)  # type: ignore[arg-type]

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(retests_module, "backtest_strategy", spy)
        noise_test(adjusted, MOMENTUM, runs=1)

    noisy = seen[-1]
    assert noisy.bars.index.equals(series.bars.index)
    assert noisy.bars["volume"].equals(series.bars["volume"])
    assert noisy.adjustment is PriceAdjustment.SPLITS_AND_DIVIDENDS
    assert "adj_close" not in noisy.bars.columns
    assert noisy.bars["close"].mean() == pytest.approx(series.bars["close"].mean() * 0.5, rel=0.1)


def test_the_noise_test_needs_bars_that_move_and_a_strategy_that_trades() -> None:
    assert noise_test(_series(29), MOMENTUM) is None
    assert noise_test(make_series(np.full(40, 100.0), ohlc=False), MOMENTUM) is None
    assert noise_test(_rising(), NEVER) is None
    without_volume = noise_test(_series(volume=False), MOMENTUM, runs=1)
    assert without_volume is not None
    with pytest.raises(DomainError, match="at least one run"):
        noise_test(_series(), MOMENTUM, runs=0)
    with pytest.raises(DomainError, match="positive"):
        noise_test(_series(), MOMENTUM, fraction=0.0)


# ── Starting bar ─────────────────────────────────────────────────────────


def test_the_history_starts_later() -> None:
    series = _series(100)

    found = starting_bar_test(series, MOMENTUM, costs=COSTS)

    assert found is not None
    assert found.offsets == (0, 5, 11, 23, 37)
    later = series.with_bars(series.bars.iloc[23:])
    assert found.sharpes[3] == pytest.approx(_sharpe(later, MOMENTUM))
    assert found.passed() is (found.positive >= 0.6)


def test_a_start_that_leaves_too_few_bars_is_skipped() -> None:
    found = starting_bar_test(_series(80), MOMENTUM)

    assert found is not None
    assert found.offsets == (0, 5, 11)
    assert starting_bar_test(_series(59), MOMENTUM) is None
    assert starting_bar_test(_rising(), NEVER) is None
    with pytest.raises(DomainError, match="must not be negative"):
        starting_bar_test(_series(), MOMENTUM, offsets=(0, -1))


def test_a_later_start_keeps_the_warm_up_and_the_market_of_its_bars() -> None:
    series = _series(200)
    start = series.bars.index[40]
    costs = market_costs(series)
    funding = pd.Series(0.0, index=series.bars.index)
    borrow = pd.Series(0.0, index=series.bars.index)

    found = starting_bar_test(
        series, MOMENTUM, costs=costs, funding=funding, borrow=borrow, trade_from=start
    )

    assert found is not None
    assert found.offsets == (0, 5, 11, 23, 37)
    cut = series.with_bars(series.bars.iloc[11:])
    expected = (
        backtest_strategy(
            cut,
            MOMENTUM,
            costs=costs.on(cut.bars.index),
            trade_from=series.bars.index[51],
        )
        .significance()
        .sharpe
    )
    assert expected is not None
    assert found.sharpes[2] == pytest.approx(expected.point)
    assert starting_bar_test(series, MOMENTUM, trade_from=series.bars.index[120]) is not None
    short = starting_bar_test(series, MOMENTUM, trade_from=series.bars.index[130])
    assert short is not None
    assert short.offsets == (0, 5)  # 70 bars traded: 65 left after five, 59 after eleven


# ── Parameter sensitivity ────────────────────────────────────────────────


def test_the_neighbours_are_backtested() -> None:
    found = parameter_sensitivity(_series(), MOMENTUM, costs=COSTS, neighbours=4, seed=2)

    assert found is not None
    assert found.observed == pytest.approx(_sharpe(_series(), MOMENTUM))
    assert len(found.sharpes) == 4
    assert found.rejected == 0
    assert found.passed() is (found.positive >= 0.5)


def test_a_neighbour_the_backtest_refuses_is_not_tested(monkeypatch: pytest.MonkeyPatch) -> None:
    risky = replace(MOMENTUM, sizing=SizingModel(mode=SizingMode.RISK, risk_pct=0.02))
    drawn: list[StrategySpec] = [MOMENTUM, risky, MOMENTUM]
    monkeypatch.setattr(retests_module, "neighbour", lambda _spec, _rng: drawn.pop(0))

    found = parameter_sensitivity(_series(), MOMENTUM, neighbours=3)

    assert found is not None
    assert (len(found.sharpes), found.rejected) == (2, 1)
    monkeypatch.setattr(retests_module, "neighbour", lambda _spec, _rng: risky)
    assert parameter_sensitivity(_series(), MOMENTUM, neighbours=2) is None


def test_parameter_sensitivity_needs_a_strategy_that_trades() -> None:
    assert parameter_sensitivity(_rising(), NEVER) is None
    with pytest.raises(DomainError, match="at least one neighbour"):
        parameter_sensitivity(_series(), MOMENTUM, neighbours=0)


# ── Summaries ────────────────────────────────────────────────────────────


def test_a_run_that_never_traded_counts_but_enters_no_mean() -> None:
    noise = NoiseTest(observed=1.0, sharpes=(0.5, None, -0.5, 1.5), amplitude=1.0)
    starting = StartingBarTest(offsets=(0, 5), sharpes=(0.4, None))
    nearby = ParameterSensitivity(observed=-2.0, sharpes=(None, -1.0, 1.0))

    assert noise.positive == 0.5
    assert noise.mean == pytest.approx(0.5)
    assert noise.median == pytest.approx(0.5)
    assert noise.p5 == pytest.approx(np.percentile([0.5, -0.5, 1.5], 5))
    assert noise.degradation == pytest.approx(0.5)
    assert not noise.passed()
    assert starting.positive == 0.5
    assert (starting.mean, starting.worst) == (0.4, 0.4)
    assert starting.deviation is None  # one ratio: no dispersion
    assert nearby.positive == pytest.approx(1 / 3)
    assert nearby.deviation == pytest.approx(np.std([-1.0, 1.0], ddof=1))
    assert nearby.degradation == pytest.approx(-1.0)  # its neighbours do better than it
    assert nearby.p5 == pytest.approx(np.percentile([-1.0, 1.0], 5))
    assert nearby.mean == 0.0


def test_figures_without_ratios_are_none() -> None:
    blank = NoiseTest(observed=0.0, sharpes=(None, None), amplitude=1.0)
    alone = StartingBarTest(offsets=(0,), sharpes=(None,))

    assert (blank.mean, blank.median, blank.p5, blank.degradation) == (None,) * 4
    assert NoiseTest(observed=0.0, sharpes=(0.3,), amplitude=1.0).degradation is None
    assert (alone.mean, alone.worst, alone.deviation) == (None, None, None)
    assert ParameterSensitivity(observed=1.0, sharpes=(None,)).deviation is None


# ── The cascade ──────────────────────────────────────────────────────────


def _cascade(checks: Sequence[bool | None], result: object = None) -> RetestCascade:
    """A cascade whose retests pass (True), fail (False) or could not measure (None)."""
    noise, starting, skipped, nearby, stable = checks
    up, down = (1.0, 1.0), (-1.0, -1.0)
    return RetestCascade(
        backtest=result,  # type: ignore[arg-type]
        noise=None if noise is None else NoiseTest(1.0, up if noise else down, 1.0),
        starting_bar=None
        if starting is None
        else StartingBarTest((0, 5), up if starting else down),
        skipped=None
        if skipped is None
        else SkippedTrades(totals=up if skipped else down, kept=4, trades=5, total=1.0),
        sensitivity=None if nearby is None else ParameterSensitivity(1.0, up if nearby else down),
        stability=None
        if stable is None
        else TemporalStability(profits=(0.1, 0.1, 0.1) if stable else (-0.1, 0.5, -0.1)),
        regimes=None,
        by_regime=None,
    )


@pytest.mark.parametrize(
    ("checks", "survived", "failed", "unmeasured"),
    [
        ((True,) * 5, True, (), ()),
        ((True, True, None, True, True), None, (), (Retest.SKIPPED_TRADES,)),
        (
            (True, False, None, True, False),
            False,
            (Retest.STARTING_BAR, Retest.TEMPORAL_STABILITY),
            (Retest.SKIPPED_TRADES,),
        ),
        ((None,) * 5, None, (), tuple(Retest)),
    ],
)
def test_a_retest_that_could_not_measure_does_not_pass(
    checks: tuple[bool | None, ...],
    survived: bool | None,
    failed: tuple[Retest, ...],
    unmeasured: tuple[Retest, ...],
) -> None:
    found = _cascade(checks)

    assert list(found.checks.values()) == list(checks)
    assert list(found.checks) == list(Retest)
    assert found.survived is survived
    assert found.failed == failed
    assert found.unmeasured == unmeasured


def test_the_cascade_runs_every_retest_on_the_same_backtest() -> None:
    series = _series(200)
    seen: list[Retest] = []

    found = retest_cascade(series, MOMENTUM, costs=COSTS, noise_runs=2, on_retest=seen.append)

    assert seen == [Retest.NOISE, Retest.STARTING_BAR, Retest.PARAMETER_SENSITIVITY]
    assert found.backtest.equity.equals(backtest_strategy(series, MOMENTUM, costs=COSTS).equity)
    assert found.noise is not None
    assert len(found.noise.sharpes) == 2
    assert found.starting_bar is not None
    assert found.sensitivity is not None
    assert len(found.sensitivity.sharpes) == 11
    assert found.stability is not None
    assert found.regimes is not None
    assert found.by_regime is not None
    assert sum(r.bars for r in found.by_regime) == 200 - 21
    assert [r.regime for r in found.by_regime] == list(Regime)
    assert found.skipped is None or found.skipped.trades == len(found.backtest.trades)
    assert set(found.checks) == set(Retest)


def test_the_regimes_of_a_warmed_up_strategy_are_those_of_its_bars() -> None:
    series = _series(200)

    found = retest_cascade(series, MOMENTUM, trade_from=series.bars.index[50], noise_runs=1)

    assert found.regimes is not None
    assert len(found.regimes.labels) == 200
    assert found.by_regime is not None
    assert sum(r.bars for r in found.by_regime) == 150  # every traded bar has a volatility


def test_a_strategy_that_never_traded_has_nothing_to_retest() -> None:
    seen: list[Retest] = []

    found = retest_cascade(_rising(), NEVER, on_retest=seen.append)

    assert seen == []
    assert (found.noise, found.starting_bar, found.sensitivity, found.skipped) == (None,) * 4
    assert (found.stability, found.by_regime) == (None, None)  # no profit to spread
    assert found.regimes is not None  # the market's, not the strategy's
    assert found.survived is None
    with pytest.raises(DomainError, match="at least one run"):
        retest_cascade(_series(), MOMENTUM, noise_runs=0)


def test_a_short_history_has_no_regimes() -> None:
    found = retest_cascade(_series(24), MOMENTUM, noise_runs=1)

    assert found.regimes is None
    assert found.by_regime is None
    assert found.stability is None
