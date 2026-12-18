"""A strategy's parameter space, backtested on SYNTHETIC series: SPP (ADR-0064)."""

from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.backtest import CostModel
from investinglab.analytics.search import (
    CLASSICS,
    MIN_NEGATED_LOOKBACK,
    Block,
    Cross,
    Leg,
    Operator,
    Slope,
    StrategySpec,
)
from investinglab.analytics.validation import GridAxis
from investinglab.domain import (
    DomainError,
    PriceSeries,
    backtest_strategy,
    parameter_axes,
    parameter_permutation,
    with_values,
)
from investinglab.domain import parameter_space as space_module
from support.factories import gbm_prices, make_series

COSTS = CostModel(commission_bps=10.0, slippage_bps=5.0)
SMA_3 = Leg("SMA", {"window": 3})
MOMENTUM = StrategySpec(
    entry=Block((Slope(SMA_3, Operator.RISING, 1),)),
    exit=Block((Slope(SMA_3, Operator.FALLING, 1),)),
)
NEVER = StrategySpec(  # on a rising series a moving average never falls
    entry=Block((Slope(SMA_3, Operator.FALLING, 1),)),
    exit=Block((Slope(SMA_3, Operator.RISING, 1),)),
)
RICH = StrategySpec.from_dict(
    {
        "entry": {
            "combine": "AND",
            "conditions": [
                {
                    "type": "threshold",
                    "indicator": "RSI",
                    "params": {"window": 14},
                    "op": "lt",
                    "threshold": 30.0,
                },
                {
                    "type": "slope",
                    "indicator": "SMA",
                    "params": {"window": 20},
                    "op": "rising",
                    "bars": 3,
                },
            ],
        },
        "exit": {
            "combine": "AND",
            "conditions": [
                {
                    "type": "pattern",
                    "pattern": "SWEEP_HIGH",
                    "params": {"window": 20},
                    "lookback": 4,
                    "negate": True,
                }
            ],
        },
        "risk": {"stop_loss_pct": 0.05, "max_bars": 20},
        "sizing": {"mode": "fraction", "fraction": 0.5},
        "regime": {"adx_min": 20.0},
    }
)


def _series(n: int = 200, *, seed: int = 11) -> PriceSeries:
    """SYNTHETIC bars with a range, opening at the previous close."""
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
    return base.with_bars(frame)


def _rising(n: int = 120) -> PriceSeries:
    return make_series(np.linspace(100.0, 200.0, n), ohlc=True)


# ── The axes of a strategy ───────────────────────────────────────────────


def test_one_indicator_read_twice_moves_as_one() -> None:
    rsi = parameter_axes(CLASSICS["rsi_reversal"])
    macd = parameter_axes(CLASSICS["macd_crossover"])

    assert [a.axis.name for a in rsi] == [
        "entry.0.RSI.window",
        "entry.0.threshold",
        "exit.0.threshold",
    ]
    assert rsi[0].paths == (
        ("entry", "conditions", 0, "params", "window"),
        ("exit", "conditions", 0, "params", "window"),
    )
    assert [a.axis.name.rsplit(".", 1)[1] for a in macd] == ["fast", "slow", "signal"]
    assert all(len(a.paths) == 4 for a in macd)  # the line and the signal, to enter and leave


def test_two_readings_with_other_parameters_move_apart() -> None:
    axes = parameter_axes(CLASSICS["sma_crossover"])

    assert [(a.axis.name, a.value) for a in axes] == [
        ("entry.0.a.SMA.window", 20.0),
        ("entry.0.b.SMA.window", 50.0),
    ]


def test_every_number_the_laboratory_searches() -> None:
    axes = {a.axis.name: a.axis for a in parameter_axes(RICH)}

    assert list(axes) == [
        "entry.0.RSI.window",
        "entry.0.threshold",
        "entry.1.SMA.window",
        "entry.1.bars",
        "exit.0.SWEEP_HIGH.window",
        "exit.0.lookback",
        "risk.stop_loss_pct",
        "risk.max_bars",
        "sizing.fraction",
        "regime.adx_min",
    ]
    assert axes["entry.0.threshold"] == GridAxis("entry.0.threshold", 15.0, 85.0)
    assert axes["exit.0.lookback"].low == MIN_NEGATED_LOOKBACK  # its negation needs them
    assert axes["risk.max_bars"].integer
    assert not axes["sizing.fraction"].integer


def test_a_risk_sizing_and_a_pattern_without_negation() -> None:
    data = RICH.to_dict()
    data["exit"]["conditions"][0]["negate"] = False
    data["sizing"] = {"mode": "risk", "risk_pct": 0.02}

    axes = {a.axis.name: a.axis for a in parameter_axes(StrategySpec.from_dict(data))}

    assert axes["exit.0.lookback"].low == 1
    assert axes["sizing.risk_pct"] == GridAxis("sizing.risk_pct", 0.01, 0.05)


def test_values_are_written_wherever_the_number_is() -> None:
    axes = parameter_axes(CLASSICS["rsi_reversal"])

    moved = with_values(CLASSICS["rsi_reversal"], axes, (9, 25.5, 75.0))

    data = moved.to_dict()
    assert data["entry"]["conditions"][0]["params"]["window"] == 9
    assert data["exit"]["conditions"][0]["params"]["window"] == 9
    assert data["entry"]["conditions"][0]["threshold"] == 25.5
    assert data["exit"]["conditions"][0]["threshold"] == 75.0


def test_a_value_for_each_axis() -> None:
    axes = parameter_axes(CLASSICS["ema_trend"])
    with pytest.raises(ValueError, match="as many values"):
        with_values(CLASSICS["ema_trend"], axes, (10, 20))


def test_the_grammar_refuses_a_cross_of_a_leg_with_itself() -> None:
    axes = parameter_axes(CLASSICS["sma_crossover"])
    with pytest.raises(ValueError, match="against itself"):
        with_values(CLASSICS["sma_crossover"], axes, (30, 30))


# ── The permutation ──────────────────────────────────────────────────────


def test_the_space_is_backtested_with_the_strategys_market() -> None:
    series = _series()
    done: list[float] = []

    found = parameter_permutation(
        series, CLASSICS["sma_crossover"], costs=COSTS, points=3, progress=done.append
    )

    assert found is not None
    assert found.grid.size == 9
    assert found.refused == 3  # the same window twice is no crossing
    assert len(found.strategies) == len(found.sharpes) == 6
    assert done == pytest.approx([(i + 1) / 9 for i in range(9)])
    first = found.strategies[0]
    own = backtest_strategy(series, first, costs=COSTS).significance().sharpe
    assert found.sharpes[0] == (None if own is None else own.point)


def test_where_the_strategy_stands_in_its_space() -> None:
    found = parameter_permutation(_series(seed=4), MOMENTUM, costs=COSTS, points=5)

    assert found is not None
    assert found.spread is not None
    assert found.observed is not None
    assert found.best is found.strategies[found.spread.best_index]
    assert found.observed_gap == pytest.approx(found.observed - found.spread.median)
    measured = [s for s in found.sharpes if s is not None]
    below = sum(s < found.observed for s in measured) / len(measured)
    assert found.observed_percentile == pytest.approx(below)


def test_a_space_that_never_traded_says_nothing() -> None:
    window = space_module.SpecAxis(
        GridAxis("window", 3, 4, integer=True),
        3.0,
        parameter_axes(NEVER)[0].paths,
    )

    found = parameter_permutation(_rising(), NEVER, axes=[window], points=2)

    assert found is not None
    assert found.sharpes == (None, None)
    assert found.spread is None
    assert found.best is None
    assert found.observed is None
    assert found.observed_gap is None
    assert found.observed_percentile is None


def test_a_strategy_without_numbers_to_move_has_no_space() -> None:
    assert parameter_permutation(_series(), MOMENTUM, axes=()) is None


def test_a_combination_the_backtest_refuses_is_counted_apart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = backtest_strategy

    def picky(series: PriceSeries, strategy: StrategySpec, **market: object):  # type: ignore[no-untyped-def]
        if strategy.to_dict()["entry"]["conditions"][0]["params"]["window"] == 200:
            raise DomainError("a market it cannot trade")
        return real(series, strategy, **market)  # type: ignore[arg-type]

    monkeypatch.setattr(space_module, "backtest_strategy", picky)
    axes = parameter_axes(MOMENTUM)[:1]  # the window only: 5 and 200

    found = parameter_permutation(_series(), MOMENTUM, axes=axes, points=2)

    assert found is not None
    assert found.refused == 1
    assert found.accepted == (0,)


def test_the_strategy_itself_must_be_tradeable(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise DomainError("no funding for a perpetual")

    monkeypatch.setattr(space_module, "backtest_strategy", refuse)
    with pytest.raises(DomainError, match="funding"):
        parameter_permutation(_series(), MOMENTUM)


def test_its_own_ranges_can_be_given() -> None:
    own = parameter_axes(CLASSICS["ema_trend"])[0]
    narrow = dataclasses.replace(own, axis=GridAxis("window", 14, 40, integer=True))

    found = parameter_permutation(_series(), CLASSICS["ema_trend"], axes=[narrow], points=4)

    assert found is not None
    assert found.grid.combos == ((14.0,), (23.0,), (31.0,), (40.0,))
    windows = [
        s.to_dict()["entry"]["conditions"][0]["b"]["params"]["window"] for s in found.strategies
    ]
    assert windows == [14, 23, 31, 40]


def test_a_cross_with_the_same_leg_in_its_own_space() -> None:
    cross = StrategySpec(
        entry=Block(
            (Cross(Leg("SMA", {"window": 10}), Leg("EMA", {"window": 10}), Operator.CROSS_ABOVE),)
        ),
        exit=Block(
            (Cross(Leg("SMA", {"window": 10}), Leg("EMA", {"window": 10}), Operator.CROSS_BELOW),)
        ),
    )

    axes = parameter_axes(cross)

    assert len(axes) == 1  # two readings chosen alike move together
    assert len(axes[0].paths) == 4
