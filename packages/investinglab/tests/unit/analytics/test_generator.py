"""Random strategies, their mirror, the seeds and the search space (ADR-0059)."""

from __future__ import annotations

import re
from dataclasses import replace

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from investinglab.analytics.backtest import RiskModel, SizingMode, SizingModel
from investinglab.analytics.search import (
    CLASSICS,
    Block,
    Compare,
    Leg,
    Operator,
    PatternCondition,
    Regime,
    SearchDirection,
    Slope,
    StrategyDirection,
    StrategySpec,
    Threshold,
    catalogue_version,
    in_search_space,
    mirror,
    random_spec,
    seeds,
)
from investinglab.analytics.search.generator import draw_direction

RSI = Leg("RSI", {"window": 14})


def _spec(*conditions: object, **extra: object) -> StrategySpec:
    return StrategySpec(
        entry=Block(conditions),  # type: ignore[arg-type]
        exit=Block((Threshold(RSI, Operator.GT, 70.0),)),
        **extra,  # type: ignore[arg-type]
    )


@settings(max_examples=60, deadline=None)
@given(seed=st.integers(0, 2**32 - 1), search=st.sampled_from(list(SearchDirection)))
def test_a_random_strategy_is_legal_and_within_the_search_space(seed: int, search: str) -> None:
    spec = random_spec(np.random.default_rng(seed), search)

    assert in_search_space(spec)
    assert StrategySpec.from_dict(spec.to_dict()) == spec
    if search != SearchDirection.AUTO:
        assert spec.direction == search


def test_the_same_seed_draws_the_same_strategies() -> None:
    first = [random_spec(np.random.default_rng(5), "auto") for _ in range(3)]
    again = [random_spec(np.random.default_rng(5), "auto") for _ in range(3)]

    assert first == again


def test_every_side_is_drawn_when_the_search_explores_them_all() -> None:
    rng = np.random.default_rng(3)

    drawn = [draw_direction(rng, SearchDirection.AUTO) for _ in range(400)]

    shares = {d: drawn.count(d) / len(drawn) for d in StrategyDirection}
    assert shares[StrategyDirection.LONG] == pytest.approx(0.375, abs=0.07)
    assert shares[StrategyDirection.BOTH] == pytest.approx(0.25, abs=0.07)
    assert draw_direction(rng, "short") is StrategyDirection.SHORT


def test_an_unknown_direction_is_refused() -> None:
    with pytest.raises(ValueError, match="sideways"):
        random_spec(np.random.default_rng(1), "sideways")


def test_the_catalogue_version_names_its_size_and_digest() -> None:
    assert re.fullmatch(r"31b20p-[0-9a-f]{12}", catalogue_version())


def test_the_mirror_turns_the_logic_around() -> None:
    spec = _spec(
        Threshold(RSI, Operator.LT, 30.0),
        Threshold(Leg("ADX", {"window": 14}), Operator.GT, 25.0),  # strength: no side
        Compare(Leg("PRICE"), Leg("SMA", {"window": 100}), Operator.ABOVE, negate=True),
        risk=RiskModel(stop_loss_pct=0.05),
    )

    mirrored = mirror(spec)

    rsi, adx, compare = mirrored.entry.conditions
    assert (rsi.op, rsi.threshold) == (Operator.GT, 70.0)  # type: ignore[union-attr]
    assert adx == spec.entry.conditions[1]
    assert (compare.op, compare.negate) == (Operator.BELOW, True)  # type: ignore[union-attr]
    assert mirrored.exit.conditions[0] == Threshold(RSI, Operator.LT, 30.0)
    assert mirrored.risk == spec.risk


def test_a_pattern_becomes_its_mirror_and_a_neutral_one_stays() -> None:
    spec = _spec(
        PatternCondition("SWEEP_LOW", {"window": 20}, lookback=4),
        PatternCondition("DOJI"),
        Slope(Leg("ATR_PCT", {"window": 14}), Operator.RISING, 3),
    )

    sweep, doji, slope = mirror(spec).entry.conditions

    assert sweep == PatternCondition("SWEEP_HIGH", {"window": 20}, lookback=4)
    assert doji == spec.entry.conditions[1]
    assert slope == spec.entry.conditions[2]  # volatility rising is no side


@pytest.mark.parametrize("name", list(CLASSICS))
def test_the_mirror_of_the_mirror_is_the_strategy(name: str) -> None:
    assert mirror(mirror(CLASSICS[name])) == CLASSICS[name]


def test_the_seeds_point_the_classics_at_the_side_of_the_search() -> None:
    long, short, both, auto = (seeds(s) for s in ("long", "short", "both", "auto"))

    assert long == auto == tuple(CLASSICS.values())
    assert all(s.direction is StrategyDirection.SHORT for s in short)
    assert short[0].entry == mirror(long[0]).entry
    assert both[0].entry == long[0].entry
    assert both[0].short_entry == mirror(long[0]).entry


@pytest.mark.parametrize(
    "outside",
    [
        _spec(Threshold(Leg("RSI", {"window": 50}), Operator.LT, 30.0)),  # window
        _spec(Threshold(RSI, Operator.LT, 5.0)),  # threshold
        _spec(Slope(RSI, Operator.RISING, 20)),  # bars
        _spec(PatternCondition("HAMMER", {"wick_ratio": 5.0})),  # pattern parameter
        _spec(PatternCondition("BULL_ENGULF", lookback=12)),  # window of a pattern
        _spec(PatternCondition("MORNING_STAR")),  # only the screen has it
        _spec(Threshold(RSI, Operator.LT, 30.0), risk=RiskModel(stop_loss_pct=0.5)),
        _spec(
            Threshold(RSI, Operator.LT, 30.0),
            sizing=SizingModel(SizingMode.FRACTION, fraction=0.1),
        ),
        _spec(Threshold(RSI, Operator.LT, 30.0), sizing=SizingModel(SizingMode.RISK, risk_pct=0.2)),
        _spec(Threshold(RSI, Operator.LT, 30.0), regime=Regime(50.0)),
    ],
    ids=[
        "window",
        "threshold",
        "bars",
        "pattern-parameter",
        "lookback",
        "screen-pattern",
        "risk",
        "fraction",
        "risk-per-trade",
        "regime",
    ],
)
def test_a_number_outside_its_range_is_outside_the_search_space(outside: StrategySpec) -> None:
    assert not in_search_space(outside)


def test_the_classics_lie_within_the_search_space() -> None:
    spec = replace(
        CLASSICS["rsi_reversal"],
        risk=RiskModel(stop_loss_pct=0.05, max_bars=20),
        sizing=SizingModel(SizingMode.RISK, risk_pct=0.02),
        regime=Regime(20.0),
    )

    assert all(in_search_space(s) for s in CLASSICS.values())
    assert in_search_space(spec)
