"""The genetic search over the grammar: CryptoWorld's operators and loop (ADR-0059).

A population of strategies (:class:`~investinglab.analytics.search.grammar.StrategySpec`)
evolves by tournament selection, crossover, mutation and elitism, with fresh random
strategies injected each generation for diversity. It knows nothing of markets: it is given
a ``fitness(spec) -> float`` (higher is better) and calls it once per distinct strategy
(by :attr:`~StrategySpec.definition_hash`), so :attr:`Evolution.evaluations` is the number
of strategies it tried, the *N* a deflated Sharpe ratio needs.

* :func:`crossover` takes the entry block of one parent and the exit block of the other
  (and the short side's, apart), and the barriers, sizing and regime from either. Parents
  of different directions do not cross: a block tuned to buy dips means something else
  opening a short.
* :func:`mutate` applies one of fourteen operators, tried in random order until one changes
  the strategy and keeps it legal and within the search space: nudge the parameters, move a
  threshold, flip an operator, change a pattern, change how a block combines or its ``k``,
  negate, replace, add or remove a condition, draw new barriers, sizing or regime, and, when
  the search explores every side, change the direction.
* :func:`evolve` runs the loop, optionally over islands that evolve apart and pass their
  best on in a ring, with adaptive hypermutation when the best stalls and a hall of fame of
  the best strategies ever seen.

The draws follow CryptoWorld's order, call for call: the same seed and fitness give the same
search on both platforms (the parity tests check it). One difference: islands refill
duplicates after a migration with strategies of the search's direction, where CryptoWorld's
refill with long ones whatever the direction.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

import numpy as np

from investinglab.analytics.patterns import PATTERNS
from investinglab.analytics.search.generator import (
    GRAMMAR_PATTERNS,
    K_OF_N_FROM,
    OPERATORS,
    SearchDirection,
    draw_block,
    draw_condition,
    draw_pattern,
    draw_regime,
    draw_risk,
    draw_sizing,
    in_search_space,
    negatable,
    random_spec,
    sample_parameters,
    seeds,
)
from investinglab.analytics.search.grammar import (
    MAX_CONDITIONS,
    Combine,
    ConditionKind,
    StrategyDirection,
    StrategySpec,
)
from investinglab.analytics.search.neighbours import jittered, neighbour
from investinglab.analytics.technical import CATALOGUE

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

__all__ = [
    "MUTATORS",
    "Evolution",
    "Generation",
    "GeneticConfig",
    "Scored",
    "crossover",
    "evolve",
    "mutate",
]

type Data = dict[str, Any]
type Mutator = Callable[[Mapping[str, Any], np.random.Generator], Data]

_BLOCKS: Final = ("entry", "exit", "short_entry", "short_exit")
_THRESHOLD_MOVE: Final = 0.15
"""How far a mutation moves a threshold: up to this share of its oscillator's range."""
_EVEN: Final = 0.5
"""A fair coin."""
_TO_K_OF_N: Final = 0.35
_DROP_RISK: Final = 0.35
_MAX_MUTATION_RATE: Final = 0.9
_TOP: Final = 8
"""Strategies a generation's snapshot lists."""
_IMPROVEMENT: Final = 1e-12


# ── Crossover ──────────────────────────────────────────────────────


def crossover(a: StrategySpec, b: StrategySpec, rng: np.random.Generator) -> StrategySpec:
    """A child of two strategies of the same direction (``a`` itself if they differ).

    It takes the entry block of one and the exit block of the other, at random; a strategy
    that trades both ways crosses its short blocks the same way, apart. The barriers, the
    sizing and the regime each come from either parent. Each block is legal on its own, so
    the child is too.
    """
    if a.direction is not b.direction:
        return a
    first, second = a.to_dict(), b.to_dict()
    entry, leave = (first, second) if rng.random() < _EVEN else (second, first)
    child: Data = {"entry": copy.deepcopy(entry["entry"]), "exit": copy.deepcopy(leave["exit"])}
    if a.direction is not StrategyDirection.LONG:
        child["direction"] = str(a.direction)
    if a.direction is StrategyDirection.BOTH:
        entry, leave = (first, second) if rng.random() < _EVEN else (second, first)
        child["short_entry"] = copy.deepcopy(entry["short_entry"])
        child["short_exit"] = copy.deepcopy(leave["short_exit"])
    for name in ("risk", "sizing", "regime"):
        donor = first if rng.random() < _EVEN else second
        if donor.get(name):
            child[name] = copy.deepcopy(donor[name])
    return StrategySpec.from_dict(child)


# ── Mutation: each operator on the JSON form, as CryptoWorld's ─────


def _blocks(data: Mapping[str, Any]) -> tuple[str, ...]:
    """The blocks of conditions a strategy has: all four for both ways, so none freezes."""
    return tuple(name for name in _BLOCKS if isinstance(data.get(name), dict))


def _pick_block(data: Mapping[str, Any], rng: np.random.Generator) -> str:
    blocks = _blocks(data)
    return blocks[int(rng.integers(0, len(blocks)))]


def _conditions(data: Data, kinds: Sequence[str]) -> list[Data]:
    return [c for name in _blocks(data) for c in data[name]["conditions"] if c["type"] in kinds]


def _parameters(data: Mapping[str, Any], rng: np.random.Generator) -> Data:
    """Nudge every number, as a neighbour does (a negated pattern's window may break it)."""
    return jittered(data, rng, negations=False)


def _threshold(data: Mapping[str, Any], rng: np.random.Generator) -> Data:
    """Move one threshold by up to 15 % of its oscillator's range."""
    out = copy.deepcopy(dict(data))
    found = _conditions(out, (ConditionKind.THRESHOLD,))
    if not found:
        return out
    condition = found[int(rng.integers(0, len(found)))]
    bounds = CATALOGUE[condition["indicator"]].threshold
    assert bounds is not None  # noqa: S101 - a threshold's indicator is an oscillator
    low, high = bounds
    span = (high - low) * _THRESHOLD_MOVE
    moved = condition["threshold"] + rng.uniform(-span, span)
    condition["threshold"] = round(float(min(high, max(low, moved))), 2)
    return out


def _flip_operator(data: Mapping[str, Any], rng: np.random.Generator) -> Data:
    """Turn one operator around: ``gt`` and ``lt``, a cross's, a comparison's, a slope's."""
    out = copy.deepcopy(dict(data))
    found = _conditions(out, tuple(OPERATORS))
    if not found:
        return out
    condition = found[int(rng.integers(0, len(found)))]
    first, second = OPERATORS[ConditionKind(condition["type"])]
    condition["op"] = second if condition["op"] == first else first
    return out


def _pattern(data: Mapping[str, Any], rng: np.random.Generator) -> Data:
    """Look for another pattern, or bring one in where there is none.

    A pattern's own mutation: without it, a sweep could become a gap only by losing the
    condition and drawing it again, and a strategy born without patterns could never get one.
    """
    out = copy.deepcopy(dict(data))
    targets = [
        (name, i)
        for name in _blocks(out)
        for i, condition in enumerate(out[name]["conditions"])
        if condition["type"] == ConditionKind.PATTERN
    ]
    if targets:
        name, i = targets[int(rng.integers(0, len(targets)))]
        current = out[name]["conditions"][i]["pattern"]
        options = [pattern for pattern in GRAMMAR_PATTERNS if pattern != current]
        chosen = str(rng.choice(options)) if options else current
        out[name]["conditions"][i] = {
            "type": str(ConditionKind.PATTERN),
            "pattern": chosen,
            "params": sample_parameters(PATTERNS[chosen].parameters, rng),
            "lookback": out[name]["conditions"][i].get("lookback", 1),
        }
        return out
    conditions = out[_pick_block(out, rng)]["conditions"]
    conditions[int(rng.integers(0, len(conditions)))] = draw_pattern(rng)  # drawn first
    return out


def _combine(data: Mapping[str, Any], rng: np.random.Generator) -> Data:
    """Change how a block joins its conditions: ``AND``, ``OR`` or "k of n" (3 or more)."""
    out = copy.deepcopy(dict(data))
    block = out[_pick_block(out, rng)]
    n = len(block["conditions"])
    if block["combine"] == Combine.K_OF_N:
        block.pop("k", None)
        block["combine"] = str(Combine.AND if rng.random() < _EVEN else Combine.OR)
        return out
    if n >= K_OF_N_FROM and rng.random() < _TO_K_OF_N:
        block["combine"] = str(Combine.K_OF_N)
        block["k"] = int(rng.integers(2, n))
        return out
    block["combine"] = str(Combine.OR if block["combine"] == Combine.AND else Combine.AND)
    return out


def _k(data: Mapping[str, Any], rng: np.random.Generator) -> Data:
    """Move the ``k`` of a "k of n" block."""
    out = copy.deepcopy(dict(data))
    blocks = [
        out[name]
        for name in _blocks(out)
        if out[name]["combine"] == Combine.K_OF_N and len(out[name]["conditions"]) >= K_OF_N_FROM
    ]
    if not blocks:
        return out
    block = blocks[int(rng.integers(0, len(blocks)))]
    block["k"] = int(rng.integers(2, len(block["conditions"])))
    return out


def _negate(data: Mapping[str, Any], rng: np.random.Generator) -> Data:
    """Negate a condition that allows it, or take its negation away."""
    out = copy.deepcopy(dict(data))
    targets = [c for name in _blocks(out) for c in out[name]["conditions"] if negatable(c)]
    if not targets:
        return out
    condition = targets[int(rng.integers(0, len(targets)))]
    if condition.get("negate"):
        condition.pop("negate")
    else:
        condition["negate"] = True
    return out


def _replace(data: Mapping[str, Any], rng: np.random.Generator) -> Data:
    """Put a new random condition in place of one."""
    out = copy.deepcopy(dict(data))
    conditions = out[_pick_block(out, rng)]["conditions"]
    conditions[int(rng.integers(0, len(conditions)))] = draw_condition(rng)  # drawn first
    return out


def _add(data: Mapping[str, Any], rng: np.random.Generator) -> Data:
    """Add a random condition to a block that has room for it."""
    out = copy.deepcopy(dict(data))
    conditions = out[_pick_block(out, rng)]["conditions"]
    if len(conditions) < MAX_CONDITIONS:
        conditions.append(draw_condition(rng))
    return out


def _remove(data: Mapping[str, Any], rng: np.random.Generator) -> Data:
    """Take a condition out of a block that has more than one."""
    out = copy.deepcopy(dict(data))
    conditions = out[_pick_block(out, rng)]["conditions"]
    if len(conditions) > 1:
        conditions.pop(int(rng.integers(0, len(conditions))))
    return out


def _risk(data: Mapping[str, Any], rng: np.random.Generator) -> Data:
    """Drop the barriers, or draw new ones (or none)."""
    out = copy.deepcopy(dict(data))
    if out.get("risk") and rng.random() < _DROP_RISK:
        out.pop("risk")
        return out
    found = draw_risk(rng)
    if found:
        out["risk"] = found
    else:
        out.pop("risk", None)
    return out


def _sizing(data: Mapping[str, Any], rng: np.random.Generator) -> Data:
    """Draw a new sizing (or all the equity)."""
    out = copy.deepcopy(dict(data))
    found = draw_sizing(rng)
    if found:
        out["sizing"] = found
    else:
        out.pop("sizing", None)
    return out


def _regime(data: Mapping[str, Any], rng: np.random.Generator) -> Data:
    """Draw a new regime filter (or none)."""
    out = copy.deepcopy(dict(data))
    found = draw_regime(rng)
    if found:
        out["regime"] = found
    else:
        out.pop("regime", None)
    return out


def _direction(data: Mapping[str, Any], rng: np.random.Generator) -> Data:
    """Trade another side, keeping all the material it can.

    Long and short swap sides with the same blocks. Towards both ways, the blocks stay on
    their side and the missing side is drawn (not mirrored: a reversal upwards is not a
    reversal downwards). From both ways, the surviving side keeps its blocks and the other's
    are dropped: the way back to a simpler strategy.
    """
    out = copy.deepcopy(dict(data))
    current = str(data.get("direction", StrategyDirection.LONG))
    options = [str(d) for d in StrategyDirection if d != current]
    target = str(rng.choice(options))
    if target == StrategyDirection.BOTH:
        if current == StrategyDirection.SHORT:  # the short blocks move to the short side
            out["short_entry"], out["short_exit"] = out["entry"], out["exit"]
            out["entry"], out["exit"] = draw_block(rng), draw_block(rng)
        else:
            out["short_entry"], out["short_exit"] = draw_block(rng), draw_block(rng)
        out["direction"] = target
        return out
    if current == StrategyDirection.BOTH:
        if target == StrategyDirection.SHORT:
            out["entry"], out["exit"] = out["short_entry"], out["short_exit"]
        out.pop("short_entry", None)
        out.pop("short_exit", None)
    if target == StrategyDirection.LONG:
        out.pop("direction", None)
    else:
        out["direction"] = target
    return out


MUTATORS: Final[tuple[Mutator, ...]] = (
    _parameters,
    _threshold,
    _flip_operator,
    _pattern,
    _combine,
    _k,
    _negate,
    _replace,
    _add,
    _remove,
    _risk,
    _sizing,
    _regime,
)
"""The mutation operators, in CryptoWorld's order (the direction's joins only in ``AUTO``)."""

_AUTO_MUTATORS: Final = (*MUTATORS, _direction)


def _legal(data: Mapping[str, Any]) -> StrategySpec | None:
    """The strategy, if it is legal and within the search space (CryptoWorld's check)."""
    try:
        spec = StrategySpec.from_dict(data)
    except ValueError:
        return None
    return spec if in_search_space(spec) else None


def mutate(
    spec: StrategySpec,
    rng: np.random.Generator,
    search: SearchDirection | str = SearchDirection.LONG,
) -> StrategySpec:
    """``spec`` changed by one mutation operator, or ``spec`` if none could change it.

    The operators are tried in random order; the first whose result is legal, within the
    search space and different (another definition hash) wins. Many operators have nothing
    to bite on in some strategies (removing a condition from a block of one), and would
    otherwise waste the generation's mutation.

    Args:
        spec: The strategy.
        rng: Where the draws come from.
        search: The side the search explores; only :attr:`SearchDirection.AUTO` lets a
            mutation change the direction (with a fixed one, that would disobey the run).
    """
    pool = _AUTO_MUTATORS if SearchDirection(search) is SearchDirection.AUTO else MUTATORS
    data = spec.to_dict()
    for index in rng.permutation(len(pool)):
        candidate = _legal(pool[int(index)](data, rng))
        if candidate is not None and candidate.definition_hash != spec.definition_hash:
            return candidate
    return spec


# ── The loop ───────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class GeneticConfig:
    """The settings of a genetic search (CryptoWorld's defaults).

    Attributes:
        population_size: Strategies per generation.
        generations: Generations scored (the last is not reproduced).
        crossover_rate: Probability that a child has two parents.
        mutation_rate: Probability that a child is mutated.
        elitism: Best strategies that pass on unchanged (split among the islands).
        tournament_size: Strategies drawn for each tournament; the fittest wins.
        seed_fraction: Share of the first generation seeded with the classics (and as many
            of their neighbours); the rest is random.
        random_injection: Random strategies added each generation (split among the islands).
        seed: The seed of every draw.
        islands: Subpopulations that evolve apart (at most one per six strategies).
        migration_every: Generations between two migrations.
        migrants: Best strategies of each island that move to the next one, in a ring.
        stagnation_patience: Generations without a better best before the mutation rate is
            multiplied by ``hypermutation_factor`` (0 never).
        hypermutation_factor: How much a stalled search mutates more (up to 90 %).
        hall_of_fame_size: Best distinct strategies kept from any generation.
        direction: The side the search explores.
    """

    population_size: int = 40
    generations: int = 15
    crossover_rate: float = 0.7
    mutation_rate: float = 0.35
    elitism: int = 4
    tournament_size: int = 3
    seed_fraction: float = 0.25
    random_injection: int = 2
    seed: int = 42
    islands: int = 1
    migration_every: int = 4
    migrants: int = 2
    stagnation_patience: int = 0
    hypermutation_factor: float = 2.0
    hall_of_fame_size: int = 16
    direction: SearchDirection = SearchDirection.LONG

    def __post_init__(self) -> None:
        object.__setattr__(self, "direction", SearchDirection(self.direction))
        least = {
            "population_size": 2,
            "generations": 1,
            "tournament_size": 1,
            "islands": 1,
            "migration_every": 1,
            "hall_of_fame_size": 1,
            "elitism": 0,
            "random_injection": 0,
            "migrants": 0,
            "stagnation_patience": 0,
        }
        for name, low in least.items():
            if getattr(self, name) < low:
                raise ValueError(f"{name} must be at least {low}, got {getattr(self, name)}")
        for name in ("crossover_rate", "mutation_rate", "seed_fraction"):
            if not 0 <= getattr(self, name) <= 1:
                raise ValueError(f"{name} must be between 0 and 1, got {getattr(self, name)}")
        if self.hypermutation_factor < 1:
            raise ValueError(f"hypermutation_factor must be 1 or more: {self.hypermutation_factor}")


@dataclass(frozen=True, slots=True)
class Scored:
    """A strategy and its fitness (``-inf`` if it had none: NaN ranks last)."""

    spec: StrategySpec
    fitness: float

    @property
    def hash(self) -> str:
        """Its definition hash."""
        return self.spec.definition_hash


@dataclass(frozen=True, slots=True)
class Generation:
    """What a generation looked like once scored: the search's live telemetry.

    Attributes:
        index: Its number, from 0.
        best: The best fitness.
        mean: The mean fitness of the strategies that have one.
        diversity: Distinct strategies.
        island_best: The best fitness of each island.
        mutation_rate: The mutation rate its children get (raised if the search stalled).
        stagnation: Generations since the best last improved.
        hypermutation: Whether the mutation rate is raised.
        top: Its best strategies, fittest first.
        evaluations: Distinct strategies scored so far.
    """

    index: int
    best: float
    mean: float
    diversity: int
    island_best: tuple[float, ...]
    mutation_rate: float
    stagnation: int
    hypermutation: bool
    top: tuple[Scored, ...]
    evaluations: int


@dataclass(frozen=True, slots=True)
class Evolution:
    """The outcome of a genetic search.

    Attributes:
        best: The fittest strategy of the last generation.
        population: The last generation, fittest first, each strategy once.
        hall_of_fame: The best distinct strategies of any generation, fittest first.
        history: Each generation, in order.
        evaluations: Distinct strategies scored: the number of trials of the search.
        islands: Subpopulations it ran with.
    """

    best: Scored
    population: tuple[Scored, ...]
    hall_of_fame: tuple[Scored, ...]
    history: tuple[Generation, ...]
    evaluations: int
    islands: int


def _dedup(
    population: Sequence[StrategySpec],
    target: int,
    rng: np.random.Generator,
    search: SearchDirection,
) -> list[StrategySpec]:
    """Each strategy once, topped up with random ones to ``target``."""
    seen: set[str] = set()
    unique: list[StrategySpec] = []
    for spec in population:
        if spec.definition_hash not in seen:
            seen.add(spec.definition_hash)
            unique.append(spec)
    while len(unique) < target:
        spec = random_spec(rng, search)
        if spec.definition_hash not in seen:
            seen.add(spec.definition_hash)
            unique.append(spec)
    return unique[:target]


def _initial(config: GeneticConfig, rng: np.random.Generator) -> list[StrategySpec]:
    """The classics pointed at the search's side, their neighbours, then random strategies."""
    pool = seeds(config.direction)
    seeded = min(len(pool), round(config.population_size * config.seed_fraction))
    population = list(pool[:seeded])
    while len(population) < seeded * 2 and len(population) < config.population_size:
        population.append(neighbour(pool[int(rng.integers(0, len(pool)))], rng))
    while len(population) < config.population_size:
        population.append(random_spec(rng, config.direction))
    return _dedup(population, config.population_size, rng, config.direction)


def _tournament(
    population: Sequence[StrategySpec],
    fitness: Sequence[float],
    size: int,
    rng: np.random.Generator,
) -> StrategySpec:
    drawn = rng.integers(0, len(population), size=min(size, len(population)))
    return population[max(drawn, key=lambda i: fitness[i])]


def _reproduce(
    ordered: Sequence[StrategySpec],
    fitness: Sequence[float],
    *,
    target: int,
    elitism: int,
    injection: int,
    rate: float,
    config: GeneticConfig,
    rng: np.random.Generator,
) -> list[StrategySpec]:
    """One island's next generation: its elite, random ones, then tournament children."""
    population = list(ordered[:elitism])
    population.extend(random_spec(rng, config.direction) for _ in range(injection))
    while len(population) < target:
        child = _tournament(ordered, fitness, config.tournament_size, rng)
        if rng.random() < config.crossover_rate:
            other = _tournament(ordered, fitness, config.tournament_size, rng)
            child = crossover(child, other, rng)
        if rng.random() < rate:
            child = mutate(child, rng, config.direction)
        population.append(child)
    return _dedup(population, target, rng, config.direction)


def _by_fitness(scored: Sequence[tuple[float, StrategySpec]]) -> list[tuple[float, StrategySpec]]:
    return sorted(scored, key=lambda pair: pair[0], reverse=True)


def _famous(
    fame: dict[str, Scored],
    scored_islands: Sequence[Sequence[tuple[float, StrategySpec]]],
    elitism: int,
    size: int,
) -> dict[str, Scored]:
    """The hall of fame with each island's best (at least two) of this generation."""
    for scored in scored_islands:
        for value, spec in scored[: max(2, elitism)]:
            key = spec.definition_hash
            if key not in fame or value > fame[key].fitness:
                fame[key] = Scored(spec, value)
    if len(fame) <= size:
        return fame
    kept = sorted(fame.values(), key=lambda s: s.fitness, reverse=True)
    return {s.hash: s for s in kept[:size]}


def _migrate(
    islands: list[list[StrategySpec]],
    scored_islands: Sequence[Sequence[tuple[float, StrategySpec]]],
    sizes: Sequence[int],
    config: GeneticConfig,
    rng: np.random.Generator,
) -> None:
    """Each island's best move to the next one, in a ring, ahead of its own."""
    moving = [[spec for _, spec in scored[: config.migrants]] for scored in scored_islands]
    for i, migrants in enumerate(moving):
        to = (i + 1) % len(islands)
        islands[to] = _dedup(migrants + islands[to], sizes[to], rng, config.direction)


def _once(ranked: Sequence[Scored]) -> tuple[Scored, ...]:
    """Each strategy once, where it ranks best."""
    seen: set[str] = set()
    unique: list[Scored] = []
    for scored in ranked:
        if scored.hash not in seen:
            seen.add(scored.hash)
            unique.append(scored)
    return tuple(unique)


def evolve(
    fitness: Callable[[StrategySpec], float],
    config: GeneticConfig | None = None,
    on_generation: Callable[[Generation], None] | None = None,
) -> Evolution:
    """Evolve a population of strategies towards a higher ``fitness``.

    Args:
        fitness: The score of a strategy, higher better; called once per distinct strategy.
            A NaN (a strategy it cannot score, one that did not trade) ranks last.
        config: The settings (:class:`GeneticConfig`'s defaults if ``None``).
        on_generation: Called with each generation once scored.

    Returns:
        The last generation, the hall of fame, the history and the number of strategies
        scored. Elitism keeps the best fitness from falling between generations.
    """
    config = config or GeneticConfig()
    rng = np.random.default_rng(config.seed)
    cache: dict[str, float] = {}

    def fit(spec: StrategySpec) -> float:
        key = spec.definition_hash
        if key not in cache:
            value = float(fitness(spec))
            cache[key] = -math.inf if math.isnan(value) else value
        return cache[key]

    count = max(1, min(config.islands, config.population_size // 6 or 1))
    initial = _initial(config, rng)
    islands = [initial[i::count] for i in range(count)]
    sizes = [len(island) for island in islands]
    elitism = max(1, config.elitism // count)
    injection = max(1, config.random_injection // count) if config.random_injection else 0
    fame: dict[str, Scored] = {}
    history: list[Generation] = []
    best_ever, stagnation = -math.inf, 0
    everyone: list[tuple[float, StrategySpec]] = []

    for index in range(config.generations):
        scored_islands = [_by_fitness([(fit(spec), spec) for spec in i]) for i in islands]
        fame = _famous(fame, scored_islands, elitism, config.hall_of_fame_size)
        everyone = _by_fitness([pair for scored in scored_islands for pair in scored])
        best = everyone[0][0]
        best_ever, stagnation = (
            (best, 0) if best > best_ever + _IMPROVEMENT else (best_ever, stagnation + 1)
        )
        hyper = 0 < config.stagnation_patience <= stagnation
        factor = config.hypermutation_factor if hyper else 1.0
        rate = min(_MAX_MUTATION_RATE, config.mutation_rate * factor)
        finite = [value for value, _ in everyone if math.isfinite(value)]
        history.append(
            Generation(
                index=index,
                best=best,
                mean=float(np.mean(finite)) if finite else math.nan,
                diversity=len({spec.definition_hash for _, spec in everyone}),
                island_best=tuple(scored[0][0] for scored in scored_islands),
                mutation_rate=rate,
                stagnation=stagnation,
                hypermutation=hyper,
                top=tuple(Scored(spec, value) for value, spec in everyone[:_TOP]),
                evaluations=len(cache),
            )
        )
        if on_generation is not None:
            on_generation(history[-1])
        if index == config.generations - 1:  # the last one is scored, not reproduced
            break
        islands = [
            _reproduce(
                [spec for _, spec in scored],
                [value for value, _ in scored],
                target=sizes[i],
                elitism=elitism,
                injection=injection,
                rate=rate,
                config=config,
                rng=rng,
            )
            for i, scored in enumerate(scored_islands)
        ]
        if count > 1 and (index + 1) % config.migration_every == 0:
            _migrate(islands, scored_islands, sizes, config, rng)

    population = _once([Scored(spec, value) for value, spec in everyone])
    return Evolution(
        best=population[0],
        population=population,
        hall_of_fame=tuple(sorted(fame.values(), key=lambda s: s.fitness, reverse=True)),
        history=tuple(history),
        evaluations=len(cache),
        islands=count,
    )
