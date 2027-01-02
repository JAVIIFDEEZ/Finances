"""Parity with CryptoWorld: the same neighbours of a strategy from the same seed (ADR-0055).

``fixtures/parity/cryptoworld_neighbours.json`` holds three neighbours of each of the 67
strategies of ``cryptoworld_strategies.json`` (the classics and CryptoWorld's random ones,
long, short and both ways), drawn by its own ``jitter_params`` with one seed per strategy.
The same seed must give the same neighbours here: the same draws, in the same order, the
same rounding.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from investinglab.analytics.search import StrategySpec, neighbour

PARITY_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "parity"
PARITY: dict[str, Any] = json.loads(
    (PARITY_DIR / "cryptoworld_neighbours.json").read_text(encoding="utf-8")
)
STRATEGIES: list[dict[str, Any]] = json.loads(
    (PARITY_DIR / PARITY["strategies"]).read_text(encoding="utf-8")
)["strategies"]


@pytest.mark.parametrize(
    "case", PARITY["cases"], ids=lambda c: f"{STRATEGIES[c['strategy']]['origin']}-{c['strategy']}"
)
def test_the_neighbours_of_a_strategy_are_cryptoworlds(case: dict[str, Any]) -> None:
    spec = StrategySpec.from_dict(STRATEGIES[case["strategy"]]["spec"])
    rng = np.random.default_rng(case["seed"])

    found = [neighbour(spec, rng).to_dict() for _ in case["neighbours"]]

    assert found == [StrategySpec.from_dict(theirs).to_dict() for theirs in case["neighbours"]]


def test_every_kind_of_number_is_moved_somewhere() -> None:
    moved = json.dumps([c["neighbours"] for c in PARITY["cases"]])

    for key in ("lookback", "params", "risk", "sizing", "regime", "max_bars", "atr_stop_mult"):
        assert f'"{key}"' in moved
