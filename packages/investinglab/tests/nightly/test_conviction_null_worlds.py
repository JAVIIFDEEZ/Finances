"""The conviction overlay on worlds without edge, and with one (ADR-0066, ADR-0056).

Nightly only (``-m slow``, ``just null-worlds``). The worlds are SYNTHETIC, built from the
recorded Binance daily cassette ``binance/btc_usdt_1d_2025`` (real returns, for the texture)
and longer than it: on its 396 bars no classic strategy has the 60 signals a meta-model
needs. So they are random walks with its volatility and stationary bootstraps of its demeaned
returns, of ``LENGTH`` bars (a block permutation only reorders the real moves, and cannot be
longer). On each, every classic strategy's meta-model is trained, and the overlay sizes by it
only if it is usable.

A meta-model that does not train is not counted: the overlay could not have been applied.
The test fails when the overlay is applied to more than 5 % of the trained ones beyond doubt
(the whole Wilson interval is). In worlds with strong momentum it must be applied more often
than in those without, beyond doubt, and improve most of what it is applied to: a gate shut
to everything would pass the first test by being useless.

It writes what it measured to ``$CONVICTION_NULL_WORLDS_REPORT`` when that is set, for the
nightly job to publish.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np
import pytest

from investinglab.analytics.search import CLASSICS
from investinglab.analytics.validation import NullWorld, wilson_interval
from investinglab.domain import (
    FALSE_POSITIVE_LIMIT,
    conviction_overlay,
    edge_series,
    null_series,
)
from support.worlds import bitcoin_daily

pytestmark = pytest.mark.slow

WORLDS = 40
LENGTH = 3_000
"""About eight years of daily bars: enough signals for most classics to train a meta-model."""
SEED = 20261210
NULLS = (NullWorld.RANDOM_WALK, NullWorld.BOOTSTRAP)
MOMENTUM = 0.8
"""Each return carries 0.8 times the mean of the 20 bars before it (as ``test_null_worlds``)."""
EDGE = "momentum"


@dataclass(frozen=True, slots=True)
class Applied:
    """How often the overlay was applied in one kind of world."""

    world: str
    trained: int
    applied: int
    improves: int

    @property
    def rate(self) -> float:
        return self.applied / self.trained if self.trained else 0.0


@cache
def _measure(world: str) -> Applied:
    source = bitcoin_daily()
    trained = applied = improves = 0
    for index in range(WORLDS):
        rng = np.random.default_rng([SEED, index])
        series = (
            edge_series(source, persistence=MOMENTUM, rng=rng, length=LENGTH)
            if world == EDGE
            else null_series(source, world, rng=rng, length=LENGTH)
        )
        for strategy in CLASSICS.values():
            found = conviction_overlay(series, strategy)
            if found.model is None or found.model.evaluation is None:
                continue
            trained += 1
            applied += found.applied
            improves += bool(found.improves)
    return Applied(world, trained, applied, improves)


def _report(found: list[Applied]) -> str:
    lines = [
        "| Mundo | Meta-modelos | Aplicados | Mejoran | Tasa | IC 95 % |",
        "| :--- | ---: | ---: | ---: | ---: | :--- |",
    ]
    for item in found:
        interval = wilson_interval(item.applied, item.trained)
        bounds = "-" if interval is None else f"{interval.low:.1%} a {interval.high:.1%}"
        lines.append(
            f"| {item.world} | {item.trained} | {item.applied} | {item.improves} | "
            f"{item.rate:.1%} | {bounds} |"
        )
    return "\n".join(lines) + "\n"


def _publish() -> None:
    report = os.environ.get("CONVICTION_NULL_WORLDS_REPORT")
    if report:
        measured = [_measure(world) for world in (*NULLS, EDGE)]
        Path(report).write_text(_report(measured), encoding="utf-8")


@pytest.mark.parametrize("world", NULLS)
def test_the_overlay_is_rarely_applied_where_there_is_nothing(world: NullWorld) -> None:
    found = _measure(world)

    assert found.trained >= WORLDS
    interval = wilson_interval(found.applied, found.trained)
    assert interval is not None
    assert interval.low <= FALSE_POSITIVE_LIMIT, _report([found])


def test_the_overlay_is_applied_where_there_is_an_edge_and_improves() -> None:
    edge = _measure(EDGE)
    nulls = [_measure(world) for world in NULLS]
    _publish()

    found = wilson_interval(edge.applied, edge.trained)
    none = wilson_interval(sum(n.applied for n in nulls), sum(n.trained for n in nulls))
    assert found is not None
    assert none is not None
    assert found.low > none.high, _report([*nulls, edge])
    assert 2 * edge.improves > edge.applied, _report([edge])
