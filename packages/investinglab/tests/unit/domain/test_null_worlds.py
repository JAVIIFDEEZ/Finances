"""Null worlds of a SYNTHETIC series and the verdict's false positives on them (ADR-0056)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from investinglab.analytics.search import CLASSICS
from investinglab.analytics.validation import NullWorld
from investinglab.domain import (
    DomainError,
    FalsePositives,
    Procedure,
    RobustnessBudget,
    false_positives,
    null_series,
)
from support.factories import gbm_prices, make_series

SERIES = make_series(
    gbm_prices(300, sigma=0.4, seed=7), ohlc=True, volume=list(np.linspace(1, 3, 300))
)
TINY = RobustnessBudget(neighbours=3, permutations=5, simulations=20, splits=2)
TWO = {"rsi_reversal": CLASSICS["rsi_reversal"], "sma_crossover": CLASSICS["sma_crossover"]}


@pytest.mark.parametrize("kind", list(NullWorld))
def test_a_null_world_is_a_synthetic_series_on_the_same_calendar(kind: NullWorld) -> None:
    world = null_series(SERIES, kind, rng=np.random.default_rng(1))
    bars = world.bars

    assert bars.index.equals(SERIES.bars.index)
    assert world.source.provider == "synthetic"
    assert world.source.dataset == f"null-world:{kind}:TEST.MC"
    assert bars["close"].iloc[0] == SERIES.prices.iloc[0]
    assert np.allclose(bars["open"].to_numpy()[1:], bars["close"].to_numpy()[:-1])
    assert (bars["high"] >= bars[["open", "close"]].max(axis=1) - 1e-9).all()
    assert (bars["low"] <= bars[["open", "close"]].min(axis=1) + 1e-9).all()
    assert (bars["low"] > 0).all()
    assert set(bars["volume"]) <= set(SERIES.bars["volume"])


def test_a_world_of_closes_only_has_bodies_without_wicks() -> None:
    closes = make_series(gbm_prices(100, seed=3))

    world = null_series(closes, NullWorld.BOOTSTRAP, rng=np.random.default_rng(2)).bars

    assert world["high"].equals(world[["open", "close"]].max(axis=1))
    assert "volume" not in world.columns


def test_a_series_that_cannot_be_resampled_has_no_null_world() -> None:
    crash = make_series([100.0, 1.0, 200.0])  # demeaned, the crash would lose everything

    with pytest.raises(DomainError, match=r"No null world of TEST\.MC"):
        null_series(crash, NullWorld.BOOTSTRAP, rng=np.random.default_rng(0))


def test_each_strategy_is_tested_in_every_world_and_the_best_once() -> None:
    each = false_positives(SERIES, TWO, kind="bootstrap", worlds=2, budget=TINY, seed=3)
    best = false_positives(
        SERIES, TWO, kind=NullWorld.RANDOM_WALK, procedure="best", worlds=2, budget=TINY, seed=3
    )

    assert (each.world, each.procedure, each.worlds, each.tested) == (
        NullWorld.BOOTSTRAP,
        Procedure.EACH,
        2,
        4,
    )
    assert (best.procedure, best.tested) == (Procedure.BEST, 2)
    assert 0 <= each.robust <= each.tested
    assert each == false_positives(SERIES, TWO, kind="bootstrap", worlds=2, budget=TINY, seed=3)


def test_a_rate_is_above_its_limit_only_beyond_doubt() -> None:
    clean = FalsePositives(NullWorld.BOOTSTRAP, Procedure.EACH, worlds=30, tested=210, robust=3)
    noisy = FalsePositives(NullWorld.BOOTSTRAP, Procedure.EACH, worlds=30, tested=210, robust=30)
    borderline = FalsePositives(NullWorld.BOOTSTRAP, Procedure.BEST, worlds=30, tested=30, robust=3)
    empty = FalsePositives(NullWorld.BOOTSTRAP, Procedure.BEST, worlds=0, tested=0, robust=0)

    assert clean.rate == pytest.approx(3 / 210)
    assert not clean.exceeds()
    assert noisy.exceeds()  # 14 %, and its interval is above 5 % too
    assert not borderline.exceeds()  # 10 % of 30: too few to say it is above 5 %
    assert math.isnan(empty.rate)
    assert empty.interval() is None
    assert not empty.exceeds()


def test_what_cannot_be_measured_is_refused() -> None:
    with pytest.raises(DomainError, match="at least one strategy"):
        false_positives(SERIES, {}, kind="bootstrap")
    with pytest.raises(DomainError, match="at least one null world"):
        false_positives(SERIES, TWO, kind="bootstrap", worlds=0)
