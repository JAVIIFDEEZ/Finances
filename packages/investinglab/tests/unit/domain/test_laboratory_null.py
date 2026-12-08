"""The Laboratory on SYNTHETIC worlds: one run, and how runs are counted (ADR-0061)."""

from __future__ import annotations

import zlib
from dataclasses import replace
from types import MappingProxyType

import numpy as np
import pytest

from investinglab.analytics.search import GeneticConfig
from investinglab.analytics.validation import NullWorld
from investinglab.domain import (
    Confirmation,
    DomainError,
    Laboratory,
    LaboratoryConfig,
    PermutationTest,
    PriceSeries,
    RobustnessBudget,
    edge_series,
    laboratory,
    null_series,
)
from investinglab.domain import laboratory_null as module
from investinglab.domain.laboratory_null import (
    PERSISTENCE,
    LaboratoryRate,
    LaboratoryRun,
    LaboratoryWorld,
    laboratory_fingerprint,
    laboratory_rates,
    laboratory_run,
)
from support.factories import gbm_prices, make_series

SERIES = make_series(
    gbm_prices(120, sigma=0.4, seed=11), ohlc=True, volume=list(np.linspace(1, 3, 120))
)
TINY = LaboratoryConfig(
    search=GeneticConfig(
        population_size=6, generations=2, elitism=1, random_injection=1, hall_of_fame_size=4
    ),
    budget=RobustnessBudget(neighbours=2, permutations=3, simulations=20, splits=2),
    finalists=1,
    attempts=2,
    trials=5,
)


@pytest.fixture
def tiny(monkeypatch: pytest.MonkeyPatch) -> None:
    """A preset small enough for a unit test, under the name ``fast``."""
    monkeypatch.setattr(module, "LABORATORY_PRESETS", MappingProxyType({"fast": TINY}))


@pytest.mark.usefixtures("tiny")
def test_a_run_is_the_laboratory_on_a_world_three_times_longer() -> None:
    found = laboratory_run(SERIES, "bootstrap", 2, "fast", seed=5)

    rng = np.random.default_rng([5, zlib.crc32(b"bootstrap"), 2])
    world = null_series(SERIES, NullWorld.BOOTSTRAP, rng=rng, length=360)
    seeded = replace(TINY, search=replace(TINY.search, seed=TINY.search.seed + 2))
    lab = laboratory(world, config=seeded)

    assert (found.world, found.index, found.preset, found.bars) == (
        LaboratoryWorld.BOOTSTRAP,
        2,
        "fast",
        360,
    )
    assert world.source.provider == "synthetic"
    assert (found.tried, found.refused, found.gated) == (lab.tried, lab.refused, len(lab.gated))
    assert found.rounds == len(lab.evolutions)
    assert found.robust == sum(f.robust for f in lab.gated)
    assert found.found == (found.validated > 0)
    assert found.best_score == max(f.robustness.verdict.score for f in lab.gated)
    assert found.best_p is not None
    assert 0 < found.best_p <= 1


@pytest.mark.usefixtures("tiny")
def test_a_momentum_world_is_one_with_the_nightly_s_strong_edge() -> None:
    found = laboratory_run(SERIES, LaboratoryWorld.MOMENTUM, 1, "fast", seed=5)

    rng = np.random.default_rng([5, zlib.crc32(b"momentum"), 1])
    world = edge_series(SERIES, persistence=PERSISTENCE, rng=rng, length=360)
    seeded = replace(TINY, search=replace(TINY.search, seed=TINY.search.seed + 1))
    lab = laboratory(world, config=seeded)

    assert LaboratoryWorld.MOMENTUM.edge
    assert not LaboratoryWorld.RANDOM_WALK.edge
    assert world.source.provider == "synthetic"
    assert (found.world, found.bars, found.tried) == (LaboratoryWorld.MOMENTUM, 360, lab.tried)


@pytest.mark.usefixtures("tiny")
def test_the_holdout_s_lowest_p_value_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    def tested(series: PriceSeries, *, config: LaboratoryConfig) -> Laboratory:
        lab = laboratory(series, config=config)
        p_values = (0.2, None, 0.04)
        return replace(
            lab,
            gated=tuple(
                replace(f, confirmation=Confirmation(PermutationTest(1.0, (), 0, p), 0.01))
                for f, p in zip(lab.gated, p_values, strict=False)
            ),
        )

    monkeypatch.setattr(module, "laboratory", tested)

    found = laboratory_run(SERIES, LaboratoryWorld.RANDOM_WALK, 0, "fast")

    assert found.gated == 2
    assert found.holdout_p == 0.2  # the second never traded the holdout: it has no p-value


@pytest.mark.usefixtures("tiny")
def test_what_cannot_be_measured_is_refused() -> None:
    with pytest.raises(DomainError, match="not 'block_permutation'"):
        laboratory_run(SERIES, NullWorld.BLOCK_PERMUTATION, 0, "fast")
    with pytest.raises(DomainError, match="Unknown preset 'deep'"):
        laboratory_run(SERIES, NullWorld.RANDOM_WALK, 0, "deep")


def _run(
    preset: str, world: LaboratoryWorld, index: int, robust: int, validated: int
) -> LaboratoryRun:
    return LaboratoryRun(
        world=world,
        index=index,
        bars=1188,
        preset=preset,
        tried=500,
        refused=0,
        rounds=1,
        gated=6,
        robust=robust,
        validated=validated,
        best_score=80 if robust else 40,
        best_p=0.02 if robust else 0.4,
        holdout_p=0.005 if validated else (0.3 if robust else None),
    )


def test_runs_are_counted_by_preset_and_by_kind_of_world() -> None:
    walk, boot = LaboratoryWorld.RANDOM_WALK, LaboratoryWorld.BOOTSTRAP
    momentum = LaboratoryWorld.MOMENTUM
    runs = [
        _run("thorough", boot, 0, 2, 1),
        _run("fast", walk, 0, 0, 0),
        _run("fast", momentum, 0, 2, 1),
        _run("fast", boot, 0, 1, 0),
        _run("fast", walk, 1, 3, 2),
        _run("thorough", walk, 0, 0, 0),
        _run("fast", momentum, 1, 0, 0),
    ]

    together = laboratory_rates(runs)
    apart = laboratory_rates(runs, by_world=True)

    assert together == (
        LaboratoryRate("fast", None, 1188, 3, 2, 1),
        LaboratoryRate("fast", momentum, 1188, 2, 1, 1),
        LaboratoryRate("thorough", None, 1188, 2, 1, 1),
    )
    assert apart == (
        LaboratoryRate("fast", walk, 1188, 2, 1, 1),
        LaboratoryRate("fast", boot, 1188, 1, 1, 0),
        LaboratoryRate("fast", momentum, 1188, 2, 1, 1),
        LaboratoryRate("thorough", walk, 1188, 1, 0, 0),
        LaboratoryRate("thorough", boot, 1188, 1, 1, 1),
    )
    assert [item.edge for item in together] == [False, True, False]


@pytest.mark.parametrize(
    ("runs", "validated", "within", "exceeds"),
    [
        (72, 0, False, False),
        (73, 0, True, False),
        (150, 2, True, False),
        (150, 3, False, False),
        (150, 15, False, True),
        (0, 0, False, False),
    ],
)
def test_a_preset_is_within_its_limit_only_beyond_doubt(
    runs: int, validated: int, *, within: bool, exceeds: bool
) -> None:
    found = LaboratoryRate("fast", None, 1188, runs, runs // 2, validated)

    assert found.within() is within
    assert found.exceeds() is exceeds
    assert found.validations.approved == validated
    assert found.candidates.approved == runs // 2  # robust in the search: not what decides


def test_the_fingerprint_follows_the_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    first = laboratory_fingerprint()

    assert laboratory_fingerprint() == first
    assert len(first) == 12
    monkeypatch.setattr(module, "LABORATORY_PRESETS", MappingProxyType({"fast": TINY}))
    assert laboratory_fingerprint() != first
