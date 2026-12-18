"""The multi-objective search over the grammar: NSGA-II's fronts, crowding and loop."""

from __future__ import annotations

import math

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from investinglab.analytics.search import (
    ParetoConfig,
    ParetoGeneration,
    SearchDirection,
    StrategyDirection,
    StrategySpec,
    crowding_distance,
    dominates,
    evolve_pareto,
    in_search_space,
    non_dominated_fronts,
    pareto_front,
)

points = st.lists(
    st.tuples(st.integers(0, 4), st.integers(0, 4), st.integers(0, 4)).map(
        lambda t: tuple(float(v) for v in t)
    ),
    min_size=1,
    max_size=30,
)


def _structure(spec: StrategySpec) -> tuple[float, float]:
    """Two objectives in conflict: more entry conditions, fewer exit ones."""
    return float(len(spec.entry.conditions)), -float(len(spec.exit.conditions))


def _digits(spec: StrategySpec) -> tuple[float, float]:
    """Two SYNTHETIC objectives read off the hash."""
    h = spec.definition_hash
    return int(h[:8], 16) / 16**8, int(h[8:16], 16) / 16**8


def test_dominance_needs_better_somewhere_and_worse_nowhere() -> None:
    assert dominates((2, 2), (1, 1))
    assert dominates((2, 1), (1, 1))
    assert not dominates((2, 1), (1, 2))  # a trade-off
    assert not dominates((1, 1), (1, 1))  # equal


def test_dominance_compares_as_many_objectives_on_both_sides() -> None:
    with pytest.raises(ValueError, match="shorter"):
        dominates((1, 2), (1,))


def test_the_fronts_peel_off_the_frontier_first() -> None:
    fronts = non_dominated_fronts([(2, 2), (1, 1), (2, 1), (1, 2)])

    assert fronts == [[0], [2, 3], [1]]


def test_nothing_has_no_fronts() -> None:
    assert non_dominated_fronts([]) == []
    assert crowding_distance([], []) == {}


@settings(max_examples=60, deadline=None)
@given(points)
def test_every_point_is_in_one_front_and_beaten_only_by_earlier_ones(
    values: list[tuple[float, ...]],
) -> None:
    fronts = non_dominated_fronts(values)
    where = {i: n for n, front in enumerate(fronts) for i in front}

    assert sorted(where) == list(range(len(values)))
    for i, a in enumerate(values):
        for j, b in enumerate(values):
            if dominates(a, b):
                assert where[i] < where[j]
    for n, front in enumerate(fronts[1:], start=1):  # each is beaten by the one before
        assert all(any(dominates(values[p], values[q]) for p in fronts[n - 1]) for q in front)


@given(points, st.integers(1, 3))
def test_the_frontier_alone_is_the_first_front(values: list[tuple[float, ...]], width: int) -> None:
    objectives = [v[:width] for v in values]  # with many ties on one or two objectives

    assert pareto_front(objectives) == non_dominated_fronts(objectives)[0]


def test_the_frontier_keeps_equals_and_reads_minus_infinity_as_worst() -> None:
    objectives = [(1.0, 2.0), (2.0, 1.0), (1.0, 2.0), (0.5, 0.5), (-math.inf, 3.0)]

    assert pareto_front(objectives) == [0, 1, 2, 4]
    assert pareto_front([]) == []


def test_the_ends_of_a_front_are_infinitely_alone() -> None:
    values = [(0.0, 1.0), (0.5, 0.5), (1.0, 0.0), (0.9, 0.1)]

    distance = crowding_distance([0, 1, 2, 3], values)

    assert distance[0] == distance[2] == math.inf
    assert distance[1] == pytest.approx((0.9 - 0.0) / 1.0 + (1.0 - 0.1) / 1.0)
    assert distance[3] == pytest.approx((1.0 - 0.5) / 1.0 + (0.5 - 0.0) / 1.0)
    assert distance[1] > distance[3]  # the lonelier is kept first


def test_an_objective_the_whole_front_ties_on_adds_nothing() -> None:
    distance = crowding_distance([0, 1, 2], [(1.0, 0.0), (1.0, 0.5), (1.0, 1.0)])

    assert distance[1] == pytest.approx(1.0)
    assert distance[0] == distance[2] == math.inf


def test_a_front_without_scores_has_no_distances_but_its_ends() -> None:
    unscored = (-math.inf, -math.inf)

    distance = crowding_distance([0, 1, 2], [unscored, unscored, unscored])

    assert distance == {0: math.inf, 1: 0.0, 2: math.inf}


def test_the_search_returns_a_frontier_no_member_of_which_beats_another() -> None:
    found = evolve_pareto(_structure, ParetoConfig(population_size=24, generations=8, seed=1))

    values = [r.objectives for r in found.frontier]
    assert found.frontier
    assert all(in_search_space(r.spec) for r in found.frontier)
    assert all(not dominates(b, a) for a in values for b in values)
    assert [v[0] for v in values] == sorted((v[0] for v in values), reverse=True)
    assert len({r.hash for r in found.frontier}) == len(found.frontier)
    assert found.frontier == found.history[-1].frontier


def test_each_strategy_is_evaluated_once() -> None:
    calls: list[str] = []

    def objectives(spec: StrategySpec) -> tuple[float, float]:
        calls.append(spec.definition_hash)
        return _digits(spec)

    found = evolve_pareto(objectives, ParetoConfig(population_size=20, generations=6, seed=4))

    assert len(calls) == len(set(calls)) == found.evaluations
    assert len(found.history) == 6
    assert [g.evaluations for g in found.history] == sorted(g.evaluations for g in found.history)


def test_every_generation_is_reported_as_it_is_ranked() -> None:
    seen: list[ParetoGeneration] = []

    found = evolve_pareto(_digits, ParetoConfig(population_size=12, generations=3), seen.append)

    assert tuple(seen) == found.history
    assert [g.index for g in seen] == [0, 1, 2]
    for g in seen:
        assert len(g.best) == 2
        assert all(g.best[k] >= r.objectives[k] for r in g.frontier for k in range(2))
        assert g.fronts >= 1


def test_the_best_of_each_objective_never_falls() -> None:
    found = evolve_pareto(_digits, ParetoConfig(population_size=16, generations=6, seed=3))

    for k in range(2):
        best = [g.best[k] for g in found.history]
        assert best == sorted(best)  # elitism: an end of the frontier is never dropped


def test_a_strategy_without_a_finite_objective_is_beaten_by_every_scored_one() -> None:
    def objectives(spec: StrategySpec) -> tuple[float, float]:
        first, second = _digits(spec)
        return (math.nan, second) if first < 0.5 else (first, second)

    found = evolve_pareto(objectives, ParetoConfig(population_size=16, generations=3, seed=2))

    assert all(r.scored for r in found.frontier)
    assert all(r.objectives[0] >= 0.5 for r in found.frontier)


def test_a_search_where_nothing_is_scored_still_ends() -> None:
    found = evolve_pareto(
        lambda _: (math.inf, 1.0), ParetoConfig(population_size=8, generations=2, seed=5)
    )

    assert not any(r.scored for r in found.frontier)
    assert all(r.objectives == (-math.inf, -math.inf) for r in found.frontier)


def test_the_search_explores_the_side_it_is_given() -> None:
    config = ParetoConfig(
        population_size=12, generations=3, seed=6, direction=SearchDirection.SHORT
    )

    found = evolve_pareto(_digits, config)

    assert all(r.spec.direction is StrategyDirection.SHORT for r in found.frontier)


def test_objectives_must_always_give_as_many_values() -> None:
    def ragged(spec: StrategySpec) -> tuple[float, ...]:
        return _digits(spec)[: 1 + len(spec.entry.conditions) % 2]

    with pytest.raises(ValueError, match="same number of values"):
        evolve_pareto(ragged, ParetoConfig(population_size=20, generations=2))
    with pytest.raises(ValueError, match="same number of values"):
        evolve_pareto(lambda _: (), ParetoConfig(population_size=4, generations=1))


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("population_size", 1),
        ("generations", 0),
        ("crossover_rate", 1.5),
        ("mutation_rate", -0.1),
        ("seed_fraction", 2.0),
    ],
)
def test_a_setting_out_of_bounds_is_refused(setting: str, value: object) -> None:
    with pytest.raises(ValueError, match=setting):
        ParetoConfig(**{setting: value})  # type: ignore[arg-type]


def test_the_same_seed_gives_the_same_frontier() -> None:
    config = ParetoConfig(population_size=14, generations=3, seed=9)

    first, second = evolve_pareto(_digits, config), evolve_pareto(_digits, config)

    assert [r.hash for r in first.frontier] == [r.hash for r in second.frontier]
