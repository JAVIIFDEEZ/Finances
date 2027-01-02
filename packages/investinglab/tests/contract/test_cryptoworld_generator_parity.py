"""Parity with CryptoWorld: the same generator and genetic search from the same seeds (ADR-0059).

``fixtures/parity/cryptoworld_generator.json`` holds what CryptoWorld's own generator did
(``scripts/record_parity.py`` ran it) with the 67 strategies of
``cryptoworld_strategies.json`` (the classics and its random ones, long, short and both
ways):

* the fingerprint of its search space (``catalog_version``);
* random strategies drawn in each fixed direction, the mirror of each strategy and the seeds
  of a search in each mode;
* four mutations in a row of each strategy, with its own direction fixed and with every side
  open (``auto``), and two children of each with two partners (one of its direction);
* four genetic searches (one island and three, every direction, hypermutation) with a
  SYNTHETIC fitness read off each strategy's hash, so that both platforms score the same
  strategy the same.

The same seeds must give the same strategies here, draw for draw.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from investinglab.analytics.search import (
    GeneticConfig,
    StrategySpec,
    catalogue_version,
    crossover,
    evolve,
    mirror,
    mutate,
    random_spec,
    seeds,
)

PARITY_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "parity"
PARITY: dict[str, Any] = json.loads(
    (PARITY_DIR / "cryptoworld_generator.json").read_text(encoding="utf-8")
)
STRATEGIES = [
    StrategySpec.from_dict(case["spec"])
    for case in json.loads((PARITY_DIR / PARITY["strategies"]).read_text(encoding="utf-8"))[
        "strategies"
    ]
]
NAMES = {"migration_k": "migrants", "hof_size": "hall_of_fame_size"}
"""CryptoWorld's name of a setting -> InvestingLab's, where they differ."""


def _fitness(spec: StrategySpec) -> float:
    """The SYNTHETIC fitness of the recording: the hash's first eight digits, in [0, 1)."""
    return int(spec.definition_hash[:8], 16) / 16**8


def test_the_search_space_is_cryptoworlds() -> None:
    assert catalogue_version() == PARITY["catalogue_version"]


@pytest.mark.parametrize("direction", ["long", "short", "both"])
def test_random_strategies_are_drawn_as_cryptoworld_draws_them(direction: str) -> None:
    drawn = PARITY["drawn"]["strategies"][direction]
    offset = list(PARITY["drawn"]["strategies"]).index(direction)
    rng = np.random.default_rng(PARITY["drawn"]["seed"] + offset)

    assert [random_spec(rng, direction).to_dict() for _ in drawn] == drawn


def test_the_mirror_of_each_strategy_is_cryptoworlds() -> None:
    assert [mirror(spec).to_dict() for spec in STRATEGIES] == PARITY["mirrors"]


@pytest.mark.parametrize("search", ["long", "short", "both", "auto"])
def test_the_seeds_point_where_cryptoworlds_do(search: str) -> None:
    assert [spec.to_dict() for spec in seeds(search)] == PARITY["seeds"][search]


@pytest.mark.parametrize(
    "case", PARITY["mutations"], ids=lambda c: f"{c['strategy']:02d}-{c['mode']}"
)
def test_a_chain_of_mutations_is_cryptoworlds(case: dict[str, Any]) -> None:
    rng = np.random.default_rng(case["seed"])
    current = STRATEGIES[case["strategy"]]

    chain = []
    for _ in case["chain"]:
        current = mutate(current, rng, case["mode"])
        chain.append(current.to_dict())

    assert chain == case["chain"]


@pytest.mark.parametrize("case", PARITY["crossovers"], ids=lambda c: f"{c['a']:02d}x{c['b']:02d}")
def test_the_children_of_two_strategies_are_cryptoworlds(case: dict[str, Any]) -> None:
    rng = np.random.default_rng(case["seed"])
    a, b = STRATEGIES[case["a"]], STRATEGIES[case["b"]]

    assert [crossover(a, b, rng).to_dict() for _ in case["children"]] == case["children"]


def test_the_set_crosses_parents_of_every_direction_and_of_different_ones() -> None:
    pairs = [
        (STRATEGIES[c["a"]].direction, STRATEGIES[c["b"]].direction) for c in PARITY["crossovers"]
    ]

    assert {a for a, b in pairs if a == b} == {"long", "short", "both"}
    assert any(a != b for a, b in pairs)


def _history(found: Any) -> list[dict[str, Any]]:
    return [
        {
            "generation": g.index,
            "best": round(g.best, 4),
            "mean": round(g.mean, 4),
            "diversity": g.diversity,
            "island_best": [round(best, 4) for best in g.island_best],
            "mutation_rate": round(g.mutation_rate, 3),
            "stagnation": g.stagnation,
        }
        for g in found.history
    ]


@pytest.mark.parametrize(
    "case",
    PARITY["evolutions"],
    ids=lambda c: f"{c['config'].get('direction', 'long')}-{c['config'].get('islands', 1)}",
)
def test_a_genetic_search_is_cryptoworlds(case: dict[str, Any]) -> None:
    config = GeneticConfig(**{NAMES.get(k, k): v for k, v in case["config"].items()})

    found = evolve(_fitness, config)

    assert [[s.hash, round(s.fitness, 4)] for s in found.population] == case["population"]
    assert [[s.hash, round(s.fitness, 4)] for s in found.hall_of_fame] == case["hall_of_fame"]
    assert _history(found) == case["history"]
    assert (found.evaluations, found.islands) == (case["evaluations"], case["islands"])
    assert found.best == found.population[0]
