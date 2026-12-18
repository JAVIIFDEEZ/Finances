"""The neighbours of a strategy: its numbers nudged, its structure kept (ADR-0055)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from investinglab.analytics.backtest import RiskModel, SizingMode, SizingModel
from investinglab.analytics.search import (
    CLASSICS,
    MIN_NEGATED_LOOKBACK,
    REGIME_ADX_RANGE,
    RISK_RANGES,
    SIZING_FRACTION_RANGE,
    SIZING_RISK_PCT_RANGE,
    Block,
    Compare,
    Leg,
    Operator,
    PatternCondition,
    Regime,
    StrategySpec,
    Threshold,
    neighbour,
)
from investinglab.analytics.search.neighbours import _separate
from investinglab.analytics.technical import CATALOGUE

RSI = Leg("RSI", {"window": 14})
SMA_20 = Leg("SMA", {"window": 20})


def test_the_same_seed_draws_the_same_neighbour() -> None:
    spec = CLASSICS["macd_crossover"]

    first = neighbour(spec, np.random.default_rng(5))
    again = neighbour(spec, np.random.default_rng(5))

    assert first == again
    assert first != neighbour(spec, np.random.default_rng(6))


def test_a_neighbour_keeps_the_structure_and_moves_only_parameters() -> None:
    spec = CLASSICS["trend_pullback"]

    moved = neighbour(spec, np.random.default_rng(1))

    for before, after in zip(spec.conditions, moved.conditions, strict=True):
        assert type(before) is type(after)
        assert before.op == after.op  # type: ignore[union-attr]
        if isinstance(before, Threshold):
            assert before.threshold == after.threshold  # type: ignore[union-attr]
    for leg in moved.legs:
        for name, value in leg.params.items():
            declared = CATALOGUE[leg.indicator].parameters[name]
            assert declared.low <= value <= declared.high


def test_barriers_sizing_and_regime_move_within_their_ranges() -> None:
    spec = StrategySpec(
        entry=Block((Threshold(RSI, Operator.LT, 30.0),)),
        exit=Block((Threshold(RSI, Operator.GT, 60.0),)),
        risk=RiskModel(atr_stop_mult=2.0, atr_target_mult=3.0, max_bars=20),
        sizing=SizingModel(SizingMode.RISK, risk_pct=0.02),
        regime=Regime(adx_min=25.0),
    )

    for seed in range(20):
        moved = neighbour(spec, np.random.default_rng(seed))
        assert moved.risk is not None
        assert moved.sizing is not None
        assert moved.regime is not None
        for name in ("atr_stop_mult", "atr_target_mult", "max_bars"):
            low, high = RISK_RANGES[name]
            assert low <= getattr(moved.risk, name) <= high
        assert isinstance(moved.risk.max_bars, int)
        assert SIZING_RISK_PCT_RANGE[0] <= moved.sizing.risk_pct <= SIZING_RISK_PCT_RANGE[1]
        assert REGIME_ADX_RANGE[0] <= moved.regime.adx_min <= REGIME_ADX_RANGE[1]


def test_a_fractional_sizing_and_a_pattern_move_too() -> None:
    spec = StrategySpec(
        entry=Block((PatternCondition("HAMMER", {"wick_ratio": 2.0}, lookback=3),)),
        exit=Block((Threshold(RSI, Operator.GT, 60.0),)),
        sizing=SizingModel(SizingMode.FRACTION, fraction=0.5),
    )

    moved = neighbour(spec, np.random.default_rng(3))

    pattern = moved.entry.conditions[0]
    assert isinstance(pattern, PatternCondition)
    assert 1 <= pattern.lookback <= 8
    assert abs(pattern.lookback - 3) <= 1
    assert 1.5 <= pattern.params["wick_ratio"] <= 3.5
    assert moved.sizing is not None
    assert SIZING_FRACTION_RANGE[0] <= moved.sizing.fraction <= SIZING_FRACTION_RANGE[1]


def test_two_legs_made_equal_are_kept_apart() -> None:
    highest = int(CATALOGUE["SMA"].parameters["window"].high)
    a: dict[str, Any] = {"indicator": "SMA", "params": {"window": 20}}
    b: dict[str, Any] = {"indicator": "SMA", "params": {"window": 20}}
    top: dict[str, Any] = {"indicator": "SMA", "params": {"window": highest}}
    top_b: dict[str, Any] = {"indicator": "SMA", "params": {"window": highest}}
    real: dict[str, Any] = {"indicator": "BB_UPPER", "params": {"window": 20, "std": 2.0}}
    real_b: dict[str, Any] = {"indicator": "BB_UPPER", "params": {"window": 20, "std": 2.0}}

    _separate(a, b)
    _separate(top, top_b)
    _separate(real, real_b)

    assert b["params"] == {"window": 21}
    assert top_b["params"] == {"window": highest - 1}
    assert real_b["params"] == {"window": 21, "std": 2.0}  # the first parameter moves


def test_a_compare_of_two_levels_stays_a_valid_condition() -> None:
    spec = StrategySpec(
        entry=Block(
            (Compare(Leg("SMA", {"window": 20}), Leg("SMA", {"window": 21}), Operator.ABOVE),)
        ),
        exit=Block((Threshold(RSI, Operator.GT, 60.0),)),
    )

    for seed in range(30):
        moved = neighbour(spec, np.random.default_rng(seed))
        a, b = moved.entry.conditions[0].legs
        assert a != b


@pytest.mark.parametrize("name", sorted(CLASSICS))
def test_every_classic_has_valid_neighbours(name: str) -> None:
    rng = np.random.default_rng(11)

    drawn = [neighbour(CLASSICS[name], rng) for _ in range(5)]

    assert all(n.definition_hash for n in drawn)


def test_a_negated_pattern_keeps_the_lookback_its_negation_needs() -> None:
    spec = StrategySpec(
        entry=Block(
            (
                Threshold(RSI, Operator.LT, 40.0),
                PatternCondition("DOJI", lookback=MIN_NEGATED_LOOKBACK, negate=True),
            )
        ),
        exit=Block((Threshold(RSI, Operator.GT, 60.0),)),
    )

    lookbacks = set()
    for seed in range(40):
        pattern = neighbour(spec, np.random.default_rng(seed)).entry.conditions[1]
        assert isinstance(pattern, PatternCondition)
        lookbacks.add(pattern.lookback)

    assert lookbacks == {MIN_NEGATED_LOOKBACK, MIN_NEGATED_LOOKBACK + 1}  # never below it
