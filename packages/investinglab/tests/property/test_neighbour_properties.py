"""Properties of a strategy's neighbours, on random strategies of the grammar (ADR-0055)."""

from __future__ import annotations

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from investinglab.analytics.patterns import PATTERNS
from investinglab.analytics.search import (
    JITTER,
    PatternCondition,
    StrategySpec,
    Threshold,
    neighbour,
)
from investinglab.analytics.technical import CATALOGUE
from support.strategies import strategy_specs


@settings(max_examples=150, deadline=None)
@given(spec=strategy_specs(), seed=st.integers(0, 2**16))
def test_a_neighbour_is_the_same_strategy_with_its_numbers_nudged(
    spec: StrategySpec, seed: int
) -> None:
    moved = neighbour(spec, np.random.default_rng(seed))

    assert list(moved.blocks) == list(spec.blocks)
    assert moved.direction == spec.direction
    for name, block in spec.blocks.items():
        other = moved.blocks[name]
        assert (other.combine, other.k) == (block.combine, block.k)
        for before, after in zip(block.conditions, other.conditions, strict=True):
            assert type(before) is type(after)
            assert before.negate == after.negate
            if isinstance(before, Threshold):
                assert isinstance(after, Threshold)
                assert after.threshold == before.threshold
            if isinstance(before, PatternCondition):
                assert isinstance(after, PatternCondition)
                assert after.pattern == before.pattern
                assert abs(after.lookback - before.lookback) <= 1
    for before, after in zip(spec.conditions, moved.conditions, strict=True):
        for before_leg, after_leg in zip(before.legs, after.legs, strict=True):
            assert after_leg.indicator == before_leg.indicator
            for key, value in after_leg.params.items():
                declared = CATALOGUE[after_leg.indicator].parameters[key]
                assert declared.low <= value <= declared.high
                reach = max(1.0, round((declared.high - declared.low) * JITTER))
                assert abs(value - before_leg.params[key]) <= reach + 1  # +1 to keep apart
    for condition in moved.conditions:
        if isinstance(condition, PatternCondition):
            for key, value in condition.params.items():
                declared = PATTERNS[condition.pattern].parameters[key]
                assert declared.low <= value <= declared.high
