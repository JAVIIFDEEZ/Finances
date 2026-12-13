"""The multi-objective search over the grammar: CryptoWorld's NSGA-II (ADR-0059).

A single score has to decide in advance how much return a point of drawdown is worth. A
multi-objective search does not: it keeps the strategies that no other beats on every
objective at once, the Pareto frontier, and leaves the trade-off (more return or less risk)
to whoever chooses. This is NSGA-II (Deb et al., 2002), as CryptoWorld's
``strategy_nsga`` runs it:

* :func:`non_dominated_fronts` sorts strategies into fronts: the first is the frontier, the
  second what only the first beats, and so on.
* :func:`crowding_distance` measures how alone a strategy is on its front, so that the
  search keeps the frontier spread out; the ends of each objective are infinitely alone and
  never dropped.
* :func:`evolve_pareto` breeds with a binary tournament (lower front first, then the lonelier)
  and the genetic search's crossover and mutation, then keeps the best of parents and
  children together by front and crowding (elitism).

It knows nothing of markets: it is given ``objectives(spec)``, every one of them higher
better (the caller turns round what it minimises, a drawdown), and calls it once per
distinct strategy, so :attr:`ParetoSearch.evaluations` is the *N* a deflated Sharpe ratio
needs.

The draws follow CryptoWorld's order, call for call: the same seed and objectives give the
same search on both platforms (the parity tests check it). Two differences, on purpose:

* CryptoWorld's searches long strategies only; this one explores the side it is given.
* A strategy without a finite value of every objective (one that never traded) is beaten
  by every strategy that has them. In CryptoWorld a ``NaN`` compares as neither better nor
  worse, so it could reach the frontier.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from investinglab.analytics.search.generator import SearchDirection
from investinglab.analytics.search.genetic import GeneticConfig, crossover, mutate
from investinglab.analytics.search.genetic import _dedup as dedup
from investinglab.analytics.search.genetic import _initial as initial

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from investinglab.analytics.search.grammar import StrategySpec

__all__ = [
    "ParetoConfig",
    "ParetoGeneration",
    "ParetoSearch",
    "Ranked",
    "crowding_distance",
    "dominates",
    "evolve_pareto",
    "non_dominated_fronts",
    "pareto_front",
]

type Objectives = tuple[float, ...]


def dominates(a: Sequence[float], b: Sequence[float]) -> bool:
    """Whether ``a`` beats ``b``: at least as good on every objective, better on one.

    Every objective is higher better. Two strategies that each beat the other somewhere do
    not dominate each other: that is a trade-off, and both may be on the frontier.
    """
    return all(x >= y for x, y in zip(a, b, strict=True)) and any(
        x > y for x, y in zip(a, b, strict=True)
    )


def non_dominated_fronts(objectives: Sequence[Sequence[float]]) -> list[list[int]]:
    """The positions of ``objectives`` sorted into Pareto fronts (NSGA-II's fast sort).

    The first front holds what nothing dominates (the frontier), the second what only the
    first dominates, and so on. Within a front, positions keep their order.
    """
    n = len(objectives)
    beaten: list[list[int]] = [[] for _ in range(n)]
    beaten_by = [0] * n
    fronts: list[list[int]] = [[]]
    for p in range(n):
        for q in range(n):
            if p == q:
                continue
            if dominates(objectives[p], objectives[q]):
                beaten[p].append(q)
            elif dominates(objectives[q], objectives[p]):
                beaten_by[p] += 1
        if beaten_by[p] == 0:
            fronts[0].append(p)
    current = 0
    while fronts[current]:
        following: list[int] = []
        for p in fronts[current]:
            for q in beaten[p]:
                beaten_by[q] -= 1
                if beaten_by[q] == 0:
                    following.append(q)
        current += 1
        fronts.append(following)
    return fronts[:-1]


def pareto_front(objectives: Sequence[Sequence[float]]) -> list[int]:
    """The positions of ``objectives`` that nothing dominates (the frontier), in their order.

    The first of :func:`non_dominated_fronts`, without sorting the rest: whatever dominates a
    strategy comes before it in descending lexicographic order, so each one is compared only
    with the frontier found so far. A frontier of ``f`` among ``n`` costs ``n·f`` comparisons,
    not ``n²``, which is what a search of thousands of strategies needs. Two strategies equal
    on every objective beat neither, and both stay.

    The values must be comparable (no ``NaN``): ``-inf`` is fine.
    """
    order = sorted(range(len(objectives)), key=lambda i: tuple(objectives[i]), reverse=True)
    front: list[int] = []
    for i in order:
        if not any(dominates(objectives[j], objectives[i]) for j in front):
            front.append(i)
    return sorted(front)


def crowding_distance(
    front: Sequence[int], objectives: Sequence[Sequence[float]]
) -> dict[int, float]:
    """How alone each position of ``front`` is: NSGA-II's crowding distance.

    For each objective, the gap between a strategy's two neighbours on the front over the
    front's range, summed over the objectives. The ends of each objective are infinitely
    alone, so the search never shrinks the frontier; an objective on which the whole front
    ties adds nothing.
    """
    if not front:
        return {}
    distance = dict.fromkeys(front, 0.0)
    for k in range(len(objectives[front[0]])):
        ordered = sorted(front, key=lambda i: objectives[i][k])
        low, high = objectives[ordered[0]][k], objectives[ordered[-1]][k]
        span = high - low
        distance[ordered[0]] = distance[ordered[-1]] = math.inf
        if not span > 0 or not math.isfinite(span):
            continue
        for j in range(1, len(ordered) - 1):
            gap = objectives[ordered[j + 1]][k] - objectives[ordered[j - 1]][k]
            distance[ordered[j]] += gap / span
    return distance


@dataclass(frozen=True, slots=True)
class ParetoConfig:
    """The settings of a multi-objective search (CryptoWorld's defaults).

    Attributes:
        population_size: Strategies per generation.
        generations: Generations ranked (the last is not reproduced).
        crossover_rate: Probability that a child has two parents.
        mutation_rate: Probability that a child is mutated.
        seed_fraction: Share of the first generation seeded with the classics (and as many
            of their neighbours); the rest is random.
        seed: The seed of every draw.
        direction: The side the search explores.
    """

    population_size: int = 40
    generations: int = 15
    crossover_rate: float = 0.7
    mutation_rate: float = 0.4
    seed_fraction: float = 0.25
    seed: int = 42
    direction: SearchDirection = SearchDirection.LONG

    def __post_init__(self) -> None:
        object.__setattr__(self, "direction", SearchDirection(self.direction))
        if self.population_size < 2:  # noqa: PLR2004 - a tournament needs two
            raise ValueError(f"population_size must be at least 2, got {self.population_size}")
        if self.generations < 1:
            raise ValueError(f"generations must be at least 1, got {self.generations}")
        for name in ("crossover_rate", "mutation_rate", "seed_fraction"):
            if not 0 <= getattr(self, name) <= 1:
                raise ValueError(f"{name} must be between 0 and 1, got {getattr(self, name)}")


@dataclass(frozen=True, slots=True)
class Ranked:
    """A strategy and its objectives (all ``-inf`` if it lacked a finite one).

    Attributes:
        spec: The strategy.
        objectives: Its value of each objective, higher better.
    """

    spec: StrategySpec
    objectives: Objectives

    @property
    def hash(self) -> str:
        """Its definition hash."""
        return self.spec.definition_hash

    @property
    def scored(self) -> bool:
        """Whether it has a finite value of every objective."""
        return all(math.isfinite(value) for value in self.objectives)


@dataclass(frozen=True, slots=True)
class ParetoGeneration:
    """What a generation looked like once ranked: the search's live telemetry.

    Attributes:
        index: Its number, from 0.
        fronts: How many fronts it fell into.
        frontier: Its first front, best first objective first, each strategy once.
        best: The best value of each objective, each from whichever strategy has it.
        evaluations: Distinct strategies evaluated so far.
    """

    index: int
    fronts: int
    frontier: tuple[Ranked, ...]
    best: Objectives
    evaluations: int


@dataclass(frozen=True, slots=True)
class ParetoSearch:
    """The outcome of a multi-objective search.

    Attributes:
        frontier: The last generation's first front, best first objective first, each
            strategy once: no strategy in it beats another on every objective.
        history: Each generation, in order.
        evaluations: Distinct strategies evaluated: the number of trials of the search.
    """

    frontier: tuple[Ranked, ...]
    history: tuple[ParetoGeneration, ...]
    evaluations: int


def _frontier(population: Sequence[Ranked], front: Sequence[int]) -> tuple[Ranked, ...]:
    """The front's strategies, best first objective first (ties keep their order).

    A population holds each strategy once, so the frontier does too.
    """
    ordered = sorted(front, key=lambda i: population[i].objectives[0], reverse=True)
    return tuple(population[i] for i in ordered)


def _tournament(
    population: Sequence[StrategySpec],
    ranks: Mapping[int, int],
    crowding: Mapping[int, float],
    rng: np.random.Generator,
) -> StrategySpec:
    """A binary tournament: the lower front wins, and on the same front the lonelier."""
    i, j = (int(x) for x in rng.integers(0, len(population), size=2))
    if ranks[i] != ranks[j]:
        return population[i] if ranks[i] < ranks[j] else population[j]
    return population[i] if crowding[i] >= crowding[j] else population[j]


def _children(
    population: Sequence[StrategySpec],
    ranks: Mapping[int, int],
    crowding: Mapping[int, float],
    config: ParetoConfig,
    rng: np.random.Generator,
) -> list[StrategySpec]:
    """As many children as the population: tournament parents, crossover and mutation."""
    children: list[StrategySpec] = []
    while len(children) < config.population_size:
        child = _tournament(population, ranks, crowding, rng)
        if rng.random() < config.crossover_rate:
            other = _tournament(population, ranks, crowding, rng)
            child = crossover(child, other, rng)
        if rng.random() < config.mutation_rate:
            child = mutate(child, rng, config.direction)
        children.append(child)
    return children


def _survivors(values: Sequence[Objectives], target: int) -> list[int]:
    """NSGA-II's elitist selection of ``target`` of more ``values`` than that.

    Whole fronts while they fit; then, of the first that does not, the loneliest.
    """
    fronts = non_dominated_fronts(values)
    kept: list[int] = []
    current = 0
    while len(kept) + len(fronts[current]) <= target:
        kept.extend(fronts[current])
        current += 1
    distance = crowding_distance(fronts[current], values)
    loneliest = sorted(fronts[current], key=lambda i: distance[i], reverse=True)
    return kept + loneliest[: target - len(kept)]


def evolve_pareto(
    objectives: Callable[[StrategySpec], Sequence[float]],
    config: ParetoConfig | None = None,
    on_generation: Callable[[ParetoGeneration], None] | None = None,
) -> ParetoSearch:
    """Evolve a population of strategies towards the Pareto frontier of ``objectives``.

    Args:
        objectives: The value of each objective of a strategy, every one higher better;
            called once per distinct strategy, always with as many values. A strategy
            without a finite value of every one (one that never traded) ranks behind every
            strategy that has them.
        config: The settings (:class:`ParetoConfig`'s defaults if ``None``).
        on_generation: Called with each generation once ranked.

    Returns:
        The frontier of the last generation, the history and the number of strategies
        evaluated.

    Raises:
        ValueError: ``objectives`` gave no value, or a different number of them.
    """
    config = config or ParetoConfig()
    rng = np.random.default_rng(config.seed)
    cache: dict[str, Objectives] = {}
    width: list[int] = []

    def rank(spec: StrategySpec) -> Ranked:
        key = spec.definition_hash
        if key not in cache:
            values = tuple(float(value) for value in objectives(spec))
            if not values or (width and len(values) != width[0]):
                raise ValueError(
                    f"objectives must give the same number of values (at least one) for "
                    f"every strategy, got {len(values)} after {width[0] if width else 0}"
                )
            width[:] = [len(values)]
            finite = all(math.isfinite(value) for value in values)
            cache[key] = values if finite else (-math.inf,) * len(values)
        return Ranked(spec, cache[key])

    genetic = GeneticConfig(
        population_size=config.population_size,
        seed_fraction=config.seed_fraction,
        seed=config.seed,
        direction=config.direction,
    )
    population = initial(genetic, rng)
    history: list[ParetoGeneration] = []
    for index in range(config.generations):
        ranked = [rank(spec) for spec in population]
        values = [r.objectives for r in ranked]
        fronts = non_dominated_fronts(values)
        ranks = {i: number for number, front in enumerate(fronts) for i in front}
        crowding: dict[int, float] = {}
        for front in fronts:
            crowding.update(crowding_distance(front, values))
        history.append(
            ParetoGeneration(
                index=index,
                fronts=len(fronts),
                frontier=_frontier(ranked, fronts[0]),
                best=tuple(max(v[k] for v in values) for k in range(len(values[0]))),
                evaluations=len(cache),
            )
        )
        if on_generation is not None:
            on_generation(history[-1])
        if index < config.generations - 1:  # the last one is ranked, not reproduced
            children = _children(population, ranks, crowding, config, rng)
            size = config.population_size
            combined = dedup([*population, *children], size * 2, rng, config.direction)
            kept = _survivors([rank(spec).objectives for spec in combined], size)
            population = [combined[i] for i in kept]

    return ParetoSearch(
        frontier=history[-1].frontier,
        history=tuple(history),
        evaluations=len(cache),
    )
