"""The incubation gate on worlds without edge, and with one (ADR-0074, ADR-0056).

Nightly only (``-m slow``, ``just null-worlds``). The worlds are SYNTHETIC, built from the
recorded Binance daily cassette ``binance/btc_usdt_1d_2025``: random walks with its
volatility and stationary bootstraps of its demeaned returns, of ``LENGTH`` bars, and worlds
with strong momentum. On each, every classic strategy is fixed ``FORWARD`` bars before the
end and traded forward from then by the backtest's simulator, as :meth:`Toolkit.incubation`
does; then the gate judges that record with its defaults.

Only the strategies that closed the least number of trades are judged: one that did not
trade cannot incubate whatever its edge, and counting it would make the gate look stricter
than it is. The test fails when more than 5 % of them incubate on worlds without edge beyond
doubt (the whole Wilson interval is above it). On worlds with momentum they must incubate
more often than on those without, beyond doubt: a gate shut to everything would pass the
first test by being useless.

It writes what it measured to ``$INCUBATION_NULL_WORLDS_REPORT`` when that is set, for the
nightly job to publish.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.search import CLASSICS
from investinglab.analytics.validation import NullWorld, wilson_interval
from investinglab.domain import (
    FALSE_POSITIVE_LIMIT,
    IncubationPolicy,
    backtest_strategy,
    edge_series,
    incubation_facts,
    null_series,
)
from investinglab.domain.incubation import evaluate, first_bar_since
from support.worlds import bitcoin_daily

pytestmark = pytest.mark.slow

WORLDS = 100
LENGTH = 730
"""Two years of daily bars: one to warm the strategy up and decide it, one forward."""
FORWARD = 365
"""A year forward: enough for a real edge to show, more than incubation asks for."""
SEED = 20261213
NULLS = (NullWorld.RANDOM_WALK, NullWorld.BOOTSTRAP)
MOMENTUM = 0.8
"""Each return carries 0.8 times the mean of the 20 bars before it (as ``test_null_worlds``)."""
EDGE = "momentum"
POLICY = IncubationPolicy()


@dataclass(frozen=True, slots=True)
class Incubated:
    """How often the gate let a strategy through in one kind of world."""

    world: str
    judged: int
    edge: int
    incubated: int

    @property
    def rate(self) -> float:
        return self.incubated / self.judged if self.judged else 0.0


@cache
def _measure(world: str) -> Incubated:
    source = bitcoin_daily()
    judged = edge = incubated = 0
    for index in range(WORLDS):
        rng = np.random.default_rng([SEED, index])
        series = (
            edge_series(source, persistence=MOMENTUM, rng=rng, length=LENGTH)
            if world == EDGE
            else null_series(source, world, rng=rng, length=LENGTH)
        )
        bars = series.bars.index
        zone = series.instrument.timezone
        since = pd.Timestamp(bars[LENGTH - FORWARD]).tz_localize(zone)
        as_of = pd.Timestamp(bars[-1]).tz_localize(zone) + pd.Timedelta(days=1)
        start = first_bar_since(bars, since, zone)
        for strategy in CLASSICS.values():
            result = backtest_strategy(series, strategy, trade_from=start)
            facts = incubation_facts(result, since=since, as_of=as_of, rule=POLICY.decay)
            if facts.trades < POLICY.min_trades:
                continue
            verdict = evaluate(
                facts, POLICY, periods_per_year=series.instrument.schedule.sessions_per_year
            )
            judged += 1
            edge += verdict.statistical.passes
            incubated += verdict.incubated
    return Incubated(world, judged, edge, incubated)


def _report(found: list[Incubated]) -> str:
    lines = [
        "| Mundo | Juzgadas | PSR ≥ 0,95 | Incuban | Tasa | IC 95 % |",
        "| :--- | ---: | ---: | ---: | ---: | :--- |",
    ]
    for item in found:
        interval = wilson_interval(item.incubated, item.judged)
        bounds = "-" if interval is None else f"{interval.low:.1%} a {interval.high:.1%}"
        lines.append(
            f"| {item.world} | {item.judged} | {item.edge} | {item.incubated} | "
            f"{item.rate:.1%} | {bounds} |"
        )
    return "\n".join(lines) + "\n"


def _publish() -> None:
    report = os.environ.get("INCUBATION_NULL_WORLDS_REPORT")
    if report:
        measured = [_measure(world) for world in (*NULLS, EDGE)]
        Path(report).write_text(_report(measured), encoding="utf-8")


@pytest.mark.parametrize("world", NULLS)
def test_a_strategy_without_edge_rarely_incubates(world: NullWorld) -> None:
    found = _measure(world)

    assert found.judged >= WORLDS
    interval = wilson_interval(found.incubated, found.judged)
    assert interval is not None
    assert interval.low <= FALSE_POSITIVE_LIMIT, _report([found])


def test_a_strategy_with_an_edge_incubates_more_often() -> None:
    edge = _measure(EDGE)
    nulls = [_measure(world) for world in NULLS]
    _publish()

    found = wilson_interval(edge.incubated, edge.judged)
    none = wilson_interval(sum(n.incubated for n in nulls), sum(n.judged for n in nulls))
    assert found is not None
    assert none is not None
    assert found.low > none.high, _report([*nulls, edge])
