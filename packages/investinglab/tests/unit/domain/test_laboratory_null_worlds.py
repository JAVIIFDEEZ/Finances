"""The Laboratory's false positives on SYNTHETIC worlds without edge: the measure itself (ADR-0060).

The rate is measured each night (``tests/nightly/test_laboratory_null_worlds.py``); here, with
a tiny search, only what a run and a measure count.
"""

from __future__ import annotations

import math

import pytest

from investinglab.analytics.search import GeneticConfig
from investinglab.analytics.validation import NullWorld
from investinglab.domain import (
    DomainError,
    LaboratoryConfig,
    LaboratoryFalsePositives,
    LaboratoryRun,
    RobustnessBudget,
    laboratory_null_run,
)
from support.worlds import bitcoin_daily

TINY = LaboratoryConfig(
    search=GeneticConfig(
        population_size=6, generations=2, elitism=1, random_injection=1, hall_of_fame_size=4
    ),
    budget=RobustnessBudget(neighbours=2, permutations=3, simulations=20, splits=2),
    finalists=1,
    attempts=2,
    restarts=1,
    trials=5,
)


def _run(robust: int, validated: int = 0) -> LaboratoryRun:
    return LaboratoryRun(
        world=NullWorld.RANDOM_WALK, tried=100, gated=6, robust=robust, validated=validated
    )


def test_a_run_counts_what_the_gate_and_the_holdout_said() -> None:
    run = laboratory_null_run(bitcoin_daily(), "bootstrap", config=TINY, seed=[1, 2])

    assert run.world is NullWorld.BOOTSTRAP
    assert run.tried > 0
    assert 1 <= run.gated <= TINY.attempts
    assert 0 <= run.validated <= run.robust <= run.gated
    assert run.false_positive is (run.robust > 0)


def test_the_same_seed_builds_the_same_world_and_the_same_run() -> None:
    first = laboratory_null_run(bitcoin_daily(), "random_walk", config=TINY, seed=7)

    assert laboratory_null_run(bitcoin_daily(), "random_walk", config=TINY, seed=7) == first


def test_a_run_is_a_false_positive_when_anything_was_called_robust() -> None:
    measure = LaboratoryFalsePositives.of(
        "fast", [_run(0), _run(2, validated=1), _run(1), _run(0), _run(0)]
    )

    assert measure.flagged == 2
    assert measure.validated == 1
    assert measure.rate == pytest.approx(0.4)
    interval = measure.interval()
    assert interval is not None
    assert interval.low < measure.rate < interval.high
    assert measure.validated_interval() is not None


def test_beyond_doubt_needs_the_whole_interval_on_one_side() -> None:
    clean = LaboratoryFalsePositives.of("fast", [_run(0)] * 80)
    few = LaboratoryFalsePositives.of("fast", [_run(0)] * 10)
    dirty = LaboratoryFalsePositives.of("fast", [_run(1)] * 10 + [_run(0)] * 10)

    assert clean.below()
    assert not clean.exceeds()
    assert not few.below()
    assert not few.exceeds()
    assert dirty.exceeds()
    assert not dirty.below()


def test_a_measure_needs_a_run() -> None:
    with pytest.raises(DomainError, match="at least one run"):
        LaboratoryFalsePositives.of("fast", [])
    assert math.isnan(LaboratoryFalsePositives("fast", ()).rate)
