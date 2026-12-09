"""Parity with CryptoWorld: the same multi-objective search (NSGA-II) from the same seeds.

``fixtures/parity/cryptoworld_pareto.json`` holds what CryptoWorld's own ``strategy_nsga``
did (``scripts/record_parity.py`` ran it):

* the Pareto fronts and the crowding distances of four SYNTHETIC sets of objectives: two to
  four objectives, uniform or drawn from a few levels so that points tie;
* four whole searches with SYNTHETIC objectives that both platforms compute the same:
  numbers read off the SHA-256 of each strategy's hash (two and three of them, and two
  coarse ones that tie), and the conditions of its entry against those of its exit.

The same seeds must give the same fronts, the same frontier of each generation and the same
final frontier here, draw for draw.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from investinglab.analytics.search import (
    ParetoConfig,
    ParetoSearch,
    StrategySpec,
    crowding_distance,
    evolve_pareto,
    non_dominated_fronts,
)

if TYPE_CHECKING:
    from collections.abc import Callable

PARITY: dict[str, Any] = json.loads(
    (
        Path(__file__).resolve().parents[1] / "fixtures" / "parity" / "cryptoworld_pareto.json"
    ).read_text(encoding="utf-8")
)
TOP = 8
"""Strategies of each generation's frontier CryptoWorld's telemetry lists."""
DECIMALS = 4
"""What CryptoWorld rounds the best of each objective to in its history."""


def _objectives(kind: str) -> Callable[[StrategySpec], tuple[float, ...]]:
    """The recording's SYNTHETIC objectives (``synthetic_objectives`` in the script)."""

    def objectives(spec: StrategySpec) -> tuple[float, ...]:
        if kind == "structure":
            return float(len(spec.entry.conditions)), -float(len(spec.exit.conditions))
        digest = hashlib.sha256(spec.definition_hash.encode("ascii")).hexdigest()
        digits = [int(digest[8 * k : 8 * k + 8], 16) for k in range(3)]
        if kind == "coarse":
            return float(digits[0] % 4), float(digits[1] % 4)
        return tuple(d / 16**8 for d in digits[: {"hash2": 2, "hash3": 3}[kind]])

    return objectives


def _distance(recorded: float | None) -> float:
    """A recorded crowding distance (``None`` stands for infinite, which JSON lacks)."""
    return math.inf if recorded is None else recorded


@pytest.mark.parametrize(
    "case", PARITY["sets"], ids=lambda c: f"{c['points']}x{c['objectives']}-{c['levels']}"
)
def test_the_fronts_and_crowding_are_cryptoworlds(case: dict[str, Any]) -> None:
    values = [tuple(row) for row in case["values"]]

    fronts = non_dominated_fronts(values)

    assert fronts == case["fronts"]
    for front, expected in zip(fronts, case["crowding"], strict=True):
        distance = crowding_distance(front, values)
        assert [distance[i] for i in front] == pytest.approx(
            [_distance(v) for v in expected], rel=1e-12
        )


def _search(case: dict[str, Any]) -> ParetoSearch:
    return evolve_pareto(_objectives(case["objectives"]), ParetoConfig(**case["config"]))


@pytest.mark.parametrize("case", PARITY["searches"], ids=lambda c: c["objectives"])
def test_a_multi_objective_search_is_cryptoworlds(case: dict[str, Any]) -> None:
    found = _search(case)

    assert [r.hash for r in found.frontier] == [h for h, _ in case["frontier"]]
    for ranked, (_, values) in zip(found.frontier, case["frontier"], strict=True):
        assert list(ranked.objectives) == pytest.approx(values, rel=1e-12)
    assert found.evaluations == case["evaluations"]


@pytest.mark.parametrize("case", PARITY["searches"], ids=lambda c: c["objectives"])
def test_every_generation_of_a_search_is_cryptoworlds(case: dict[str, Any]) -> None:
    found = _search(case)

    history = [
        {
            "generation": g.index,
            "n_fronts": g.fronts,
            "n_pareto": len(g.frontier),
            "best_per_objective": [round(b, DECIMALS) for b in g.best],
        }
        for g in found.history
    ]
    assert history == case["history"]
    assert [[r.hash for r in g.frontier[:TOP]] for g in found.history] == case["tops"]


def test_the_set_ties_points_and_the_searches_end_on_frontiers_of_several() -> None:
    tied = [c for c in PARITY["sets"] if c["levels"]]
    assert tied
    assert all(len({tuple(row) for row in c["values"]}) < c["points"] for c in tied)
    assert all(len(c["frontier"]) > 1 for c in PARITY["searches"])
