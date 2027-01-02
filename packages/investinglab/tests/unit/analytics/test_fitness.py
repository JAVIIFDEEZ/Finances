"""The score a search ranks strategies by, term by term (ADR-0060)."""

from __future__ import annotations

import math
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from investinglab.analytics.search import (
    CLASSICS,
    Block,
    Leg,
    Operator,
    StrategyDirection,
    StrategySpec,
    Threshold,
    complexity,
    fitness,
    trade_targets,
)

RSI = Leg("RSI", {"window": 14})
BASE: dict[str, Any] = {
    "out_of_sample": 1.2,
    "in_sample": 1.0,
    "trades": 40,
    "turnover": 10.0,
    "complexity": 3,
    "min_trades": 16,
    "target_trades": 40,
}


def test_a_strategy_with_nothing_to_charge_scores_its_out_of_sample_sharpe() -> None:
    found = fitness(**BASE)

    assert found.value == pytest.approx(1.2)
    assert found.overfit_gap == 0.0  # it did better out of sample: nothing lost
    assert (found.trade_penalty, found.turnover_penalty, found.complexity_penalty) == (0, 0, 0)
    assert not found.degenerate


def test_half_of_the_sharpe_lost_out_of_sample_is_charged() -> None:
    found = fitness(**{**BASE, "in_sample": 2.0})

    assert found.overfit_gap == pytest.approx(0.8)
    assert found.value == pytest.approx(1.2 - 0.4)


def test_without_an_in_sample_sharpe_there_is_nothing_lost() -> None:
    assert fitness(**{**BASE, "in_sample": None}).overfit_gap == 0.0


def test_too_few_trades_cost_up_to_a_point_and_too_few_to_judge_three_more() -> None:
    short = fitness(**{**BASE, "trades": 20})
    degenerate = fitness(**{**BASE, "trades": 10})

    assert short.trade_penalty == pytest.approx(0.5)
    assert not short.degenerate
    assert degenerate.degenerate
    assert degenerate.value == pytest.approx(1.2 - 0.75 - 3.0)


def test_turnover_beyond_thirty_and_conditions_beyond_three_are_charged() -> None:
    found = fitness(**{**BASE, "turnover": 55.0, "complexity": 6, "parsimony": 0.03})

    assert found.turnover_penalty == pytest.approx(0.5)
    assert found.complexity_penalty == pytest.approx(0.09)
    assert found.value == pytest.approx(1.2 - 0.5 - 0.09)


def test_without_an_out_of_sample_sharpe_there_is_no_score() -> None:
    found = fitness(**{**BASE, "out_of_sample": None})

    assert math.isnan(found.value)
    assert found.overfit_gap == 0.0


@pytest.mark.parametrize(
    "wrong",
    [{"trades": -1}, {"target_trades": 10}, {"parsimony": -0.1}, {"complexity": -2}],
    ids=["negative-trades", "target-below-minimum", "negative-parsimony", "negative-size"],
)
def test_counts_out_of_range_are_refused(wrong: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="non-negative"):
        fitness(**{**BASE, **wrong})


@settings(max_examples=80, deadline=None)
@given(
    trades=st.integers(0, 80),
    more=st.integers(0, 40),
    turnover=st.floats(0, 100),
    extra=st.floats(0, 50),
    size=st.integers(1, 12),
)
def test_more_trades_never_cost_and_more_turnover_or_conditions_never_pay(
    trades: int, more: int, turnover: float, extra: float, size: int
) -> None:
    def score(**changes: Any) -> float:
        return fitness(**{**BASE, "parsimony": 0.05, **changes}).value

    base = score(trades=trades, turnover=turnover, complexity=size)

    assert score(trades=trades + more, turnover=turnover, complexity=size) >= base
    assert score(trades=trades, turnover=turnover + extra, complexity=size) <= base
    assert score(trades=trades, turnover=turnover, complexity=size + 1) <= base


def test_the_trade_targets_follow_the_cuts() -> None:
    assert trade_targets(4) == (16, 40)
    assert trade_targets(0) == (4, 10)  # at least one fold


def test_complexity_counts_both_sides() -> None:
    entry = Block((Threshold(RSI, Operator.LT, 30.0), Threshold(RSI, Operator.LT, 25.0)))
    leave = Block((Threshold(RSI, Operator.GT, 70.0),))
    both = StrategySpec(
        entry=entry,
        exit=leave,
        direction=StrategyDirection.BOTH,
        short_entry=leave,
        short_exit=entry,
    )

    assert complexity(StrategySpec(entry=entry, exit=leave)) == 3
    assert complexity(both) == 6
    assert complexity(CLASSICS["rsi_reversal"]) == len(CLASSICS["rsi_reversal"].conditions)
