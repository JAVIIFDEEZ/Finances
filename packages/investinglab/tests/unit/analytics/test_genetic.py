"""The genetic search over the grammar: crossover, mutation and the loop (ADR-0059)."""

from __future__ import annotations

import copy
import math
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from investinglab.analytics.backtest import RiskModel, SizingMode, SizingModel
from investinglab.analytics.search import (
    CLASSICS,
    Block,
    Combine,
    Compare,
    Cross,
    Generation,
    GeneticConfig,
    Leg,
    Operator,
    PatternCondition,
    Regime,
    SearchDirection,
    Slope,
    StrategyDirection,
    StrategySpec,
    Threshold,
    crossover,
    evolve,
    genetic,
    in_search_space,
    jittered,
    mutate,
    random_spec,
)
from investinglab.analytics.search.genetic import (
    _add,
    _combine,
    _direction,
    _flip_operator,
    _k,
    _legal,
    _negate,
    _pattern,
    _regime,
    _remove,
    _replace,
    _risk,
    _sizing,
    _threshold,
)

RSI = Leg("RSI", {"window": 14})
SMA = Leg("SMA", {"window": 50})
PRICE = Leg("PRICE")


def _rng(seed: int = 0) -> np.random.Generator:
    return np.random.default_rng(seed)


def _spec(entry: Block, **extra: Any) -> StrategySpec:
    return StrategySpec(entry=entry, exit=Block((Threshold(RSI, Operator.GT, 70.0),)), **extra)


THREE = Block(
    (
        Threshold(RSI, Operator.LT, 30.0),
        Compare(PRICE, SMA, Operator.ABOVE),
        Slope(SMA, Operator.RISING, 3),
    ),
    Combine.K_OF_N,
    k=2,
)
BOTH = StrategySpec(
    entry=Block((Cross(PRICE, SMA, Operator.CROSS_ABOVE),)),
    exit=Block((Cross(PRICE, SMA, Operator.CROSS_BELOW),)),
    direction=StrategyDirection.BOTH,
    short_entry=Block((Threshold(RSI, Operator.GT, 75.0),)),
    short_exit=Block((Threshold(RSI, Operator.LT, 40.0),)),
)


# ── Crossover ──────────────────────────────────────────────────────


def test_a_child_takes_one_parents_entry_and_the_others_exit() -> None:
    a = CLASSICS["rsi_reversal"]
    b = StrategySpec(
        entry=CLASSICS["sma_crossover"].entry,
        exit=CLASSICS["sma_crossover"].exit,
        risk=RiskModel(stop_loss_pct=0.05),
    )
    rng = _rng(1)

    children = [crossover(a, b, rng) for _ in range(40)]

    assert {(c.entry, c.exit) for c in children} == {(a.entry, b.exit), (b.entry, a.exit)}
    assert {c.risk for c in children} == {None, b.risk}


def test_strategies_of_different_directions_do_not_cross() -> None:
    a = CLASSICS["rsi_reversal"]

    assert crossover(a, BOTH, _rng()) is a


def test_two_strategies_both_ways_cross_their_short_sides_too() -> None:
    other = StrategySpec(
        entry=BOTH.short_entry,  # type: ignore[arg-type]
        exit=BOTH.short_exit,  # type: ignore[arg-type]
        direction=StrategyDirection.BOTH,
        short_entry=BOTH.entry,
        short_exit=BOTH.exit,
    )
    rng = _rng(2)

    children = [crossover(BOTH, other, rng) for _ in range(40)]

    assert all(c.direction is StrategyDirection.BOTH for c in children)
    assert {c.short_entry for c in children} == {BOTH.short_entry, BOTH.entry}


# ── Mutation ───────────────────────────────────────────────────────


@settings(max_examples=40, deadline=None)
@given(seed=st.integers(0, 2**32 - 1), search=st.sampled_from(["long", "auto"]))
def test_a_mutation_changes_the_strategy_and_keeps_it_legal(seed: int, search: str) -> None:
    rng = _rng(seed)
    spec = random_spec(rng, "long")

    mutated = mutate(spec, rng, search)

    assert mutated.definition_hash != spec.definition_hash
    assert in_search_space(mutated)
    if search == "long":
        assert mutated.direction is StrategyDirection.LONG


def test_a_strategy_nothing_can_change_comes_back_as_it_was(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = CLASSICS["rsi_reversal"]
    monkeypatch.setattr(genetic, "MUTATORS", (lambda data, rng: dict(data),))

    assert mutate(spec, _rng()) is spec


def test_a_mutation_outside_the_rules_is_not_legal() -> None:
    data = _spec(Block((PatternCondition("SWEEP_LOW", {"window": 20}, 3, negate=True),))).to_dict()
    windows = []
    for seed in range(40):
        moved = jittered(data, _rng(seed), negations=False)
        windows.append(moved["entry"]["conditions"][0]["lookback"])
        if windows[-1] < 3:
            assert _legal(moved) is None  # CryptoWorld's jitter breaks the negation
    assert min(windows) == 2
    assert (
        min(jittered(data, _rng(s))["entry"]["conditions"][0]["lookback"] for s in range(40)) == 3
    )
    assert _legal({**data, "regime": {"adx_min": 50.0}}) is None  # legal, outside the search


def test_a_threshold_moves_within_its_range() -> None:
    data = _spec(Block((Threshold(RSI, Operator.LT, 16.0),))).to_dict()

    moved = [_threshold(data, _rng(s))["entry"]["conditions"][0]["threshold"] for s in range(30)]

    assert len(set(moved)) > 1
    assert all(15.0 <= value <= 16.0 + 0.15 * 70 for value in moved)
    assert (
        _threshold(CLASSICS["sma_crossover"].to_dict(), _rng())
        == CLASSICS["sma_crossover"].to_dict()
    )


def test_an_operator_is_turned_around() -> None:
    data = CLASSICS["sma_crossover"].to_dict()

    flipped = _flip_operator(data, _rng())

    ops = [flipped[b]["conditions"][0]["op"] for b in ("entry", "exit")]
    assert sorted(ops) in (["cross_above", "cross_above"], ["cross_below", "cross_below"])
    only_patterns = _spec(Block((PatternCondition("DOJI"),))).to_dict()
    only_patterns["exit"] = copy.deepcopy(only_patterns["entry"])
    assert _flip_operator(only_patterns, _rng()) == only_patterns


def test_a_pattern_is_swapped_for_another_or_brought_in() -> None:
    with_one = _spec(Block((PatternCondition("DOJI", lookback=5),))).to_dict()
    without = CLASSICS["rsi_reversal"].to_dict()

    swapped = _pattern(with_one, _rng())["entry"]["conditions"][0]
    brought = _pattern(without, _rng())

    assert swapped["pattern"] != "DOJI"
    assert swapped["lookback"] == 5
    found = [c for b in ("entry", "exit") for c in brought[b]["conditions"]]
    assert any(c["type"] == "pattern" for c in found)


def test_a_block_changes_how_it_combines() -> None:
    k_of_n = _spec(THREE).to_dict()
    k_of_n["exit"] = copy.deepcopy(k_of_n["entry"])
    plain = CLASSICS["rsi_reversal"].to_dict()

    leaving = _combine(k_of_n, _rng())
    turned = {_combine(plain, _rng(s))["entry"]["combine"] for s in range(10)}

    assert {leaving[b]["combine"] for b in ("entry", "exit")} <= {"AND", "OR", "K_OF_N"}
    assert any("k" not in leaving[b] for b in ("entry", "exit"))
    assert "OR" in turned
    three = _spec(Block(THREE.conditions)).to_dict()
    three["exit"] = copy.deepcopy(three["entry"])
    joined = {_combine(three, _rng(s))["entry"]["combine"] for s in range(30)}
    assert {"OR", "K_OF_N"} <= joined  # AND where the exit was the block picked


def test_k_moves_only_in_a_k_of_n_block() -> None:
    plain = CLASSICS["rsi_reversal"].to_dict()

    assert _k(plain, _rng()) == plain
    assert _k(_spec(THREE).to_dict(), _rng())["entry"]["k"] == 2  # with three, k is 2


def test_a_condition_is_negated_or_its_negation_dropped() -> None:
    data = _spec(Block((Compare(PRICE, SMA, Operator.ABOVE, negate=True),))).to_dict()
    crosses = CLASSICS["sma_crossover"].to_dict()

    found = [_negate(data, _rng(s)) for s in range(20)]

    assert any("negate" not in f["entry"]["conditions"][0] for f in found)
    assert any(f["exit"]["conditions"][0].get("negate") for f in found)
    assert _negate(crosses, _rng()) == crosses  # a cross is an event


def test_conditions_are_replaced_added_and_removed_within_the_limits() -> None:
    one = CLASSICS["rsi_reversal"].to_dict()
    full = _spec(THREE).to_dict()
    full["exit"] = copy.deepcopy(full["entry"])

    replaced = _replace(one, _rng(4))
    added = _add(one, _rng())
    kept = _add(full, _rng())
    removed = _remove(full, _rng())

    assert replaced != one
    assert sum(len(added[b]["conditions"]) for b in ("entry", "exit")) == 3
    assert kept == full
    assert sum(len(removed[b]["conditions"]) for b in ("entry", "exit")) == 5
    assert _remove(one, _rng()) == one


def test_barriers_sizing_and_regime_are_drawn_again() -> None:
    spec = CLASSICS["rsi_reversal"]
    dressed = StrategySpec(
        entry=spec.entry,
        exit=spec.exit,
        risk=RiskModel(stop_loss_pct=0.05),
        sizing=SizingModel(SizingMode.FRACTION, fraction=0.5),
        regime=Regime(20.0),
    ).to_dict()

    risks = [_risk(dressed, _rng(s)).get("risk") for s in range(20)]
    sizings = [_sizing(dressed, _rng(s)).get("sizing") for s in range(20)]
    regimes = [_regime(dressed, _rng(s)).get("regime") for s in range(20)]

    for drawn in (risks, sizings, regimes):
        assert None in drawn
        assert any(d is not None and d != dressed.get("risk") for d in drawn)


@pytest.mark.parametrize(
    ("start", "to", "check"),
    [
        ("long", "short", lambda out, data: out["entry"] == data["entry"]),
        ("long", "both", lambda out, data: out["entry"] == data["entry"] and "short_entry" in out),
        ("short", "both", lambda out, data: out["short_entry"] == data["entry"]),
        ("both", "short", lambda out, data: out["entry"] == data["short_entry"]),
        ("both", "long", lambda out, data: "short_entry" not in out and "direction" not in out),
    ],
)
def test_the_direction_changes_keeping_what_it_can(start: str, to: str, check: Any) -> None:
    data = BOTH.to_dict() if start == "both" else CLASSICS["sma_crossover"].to_dict()
    if start == "short":
        data["direction"] = "short"
    changed = next(
        out for s in range(50) if (out := _direction(data, _rng(s))).get("direction", "long") == to
    )

    assert check(changed, data)
    assert StrategySpec.from_dict(changed).direction == to


# ── The loop ───────────────────────────────────────────────────────


def _fitness(spec: StrategySpec) -> float:
    return int(spec.definition_hash[:8], 16) / 16**8


def test_elitism_keeps_the_best_from_falling() -> None:
    seen: list[Generation] = []

    found = evolve(_fitness, GeneticConfig(population_size=18, generations=5, seed=3), seen.append)

    bests = [g.best for g in found.history]
    assert bests == sorted(bests)
    assert seen == list(found.history)
    assert found.best.fitness == bests[-1]
    assert [s.fitness for s in found.population] == sorted(
        (s.fitness for s in found.population), reverse=True
    )
    assert len({s.hash for s in found.population}) == len(found.population)
    assert found.hall_of_fame[0].fitness >= found.best.fitness
    assert found.evaluations == found.history[-1].evaluations


def test_the_fitness_is_called_once_per_strategy() -> None:
    calls: list[str] = []

    def counted(spec: StrategySpec) -> float:
        calls.append(spec.definition_hash)
        return _fitness(spec)

    found = evolve(counted, GeneticConfig(population_size=12, generations=4, seed=5))

    assert len(calls) == len(set(calls)) == found.evaluations


def test_a_strategy_without_a_fitness_ranks_last() -> None:
    def partial(spec: StrategySpec) -> float:
        return math.nan if spec.definition_hash < "8" else _fitness(spec)

    found = evolve(partial, GeneticConfig(population_size=12, generations=2, seed=1))

    assert found.population[-1].fitness == -math.inf
    assert math.isfinite(found.best.fitness)
    assert all(math.isfinite(g.mean) for g in found.history)
    nothing = evolve(lambda spec: math.nan, GeneticConfig(population_size=6, generations=1))
    assert math.isnan(nothing.history[0].mean)


def test_a_stalled_search_mutates_more() -> None:
    config = GeneticConfig(
        population_size=12, generations=4, seed=2, stagnation_patience=1, mutation_rate=0.3
    )

    found = evolve(lambda spec: 1.0, config)

    assert [g.stagnation for g in found.history] == [0, 1, 2, 3]
    assert [g.hypermutation for g in found.history] == [False, True, True, True]
    assert found.history[-1].mutation_rate == pytest.approx(0.6)


def test_islands_evolve_apart_and_are_never_fewer_than_six_strategies() -> None:
    config = GeneticConfig(
        population_size=24,
        generations=3,
        seed=9,
        islands=10,
        migration_every=1,
        direction=SearchDirection.SHORT,
    )

    found = evolve(_fitness, config)

    assert found.islands == 4
    assert all(len(g.island_best) == 4 for g in found.history)
    assert all(s.spec.direction is StrategyDirection.SHORT for s in found.population)


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("population_size", 1),
        ("generations", 0),
        ("crossover_rate", 1.5),
        ("seed_fraction", -0.1),
        ("hypermutation_factor", 0.5),
        ("direction", "sideways"),
    ],
)
def test_a_setting_out_of_bounds_is_refused(setting: str, value: object) -> None:
    with pytest.raises(ValueError, match=setting if setting != "direction" else "sideways"):
        GeneticConfig(**{setting: value})  # type: ignore[arg-type]
