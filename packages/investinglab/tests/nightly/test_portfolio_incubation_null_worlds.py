"""The incubation gate on portfolios of strategies without edge, and with one (ADR-0090).

Nightly only (``-m slow``, ``just null-worlds``). As ``test_incubation_null_worlds``, the
worlds are SYNTHETIC, built from the recorded Binance daily cassette
``binance/btc_usdt_1d_2025``: two independent markets per world, each a random walk with its
volatility or a stationary bootstrap of its demeaned returns, or both with strong momentum.
On each world, every classic strategy runs on both markets with half the capital each,
fixed ``FORWARD`` bars before the end and traded forward from then; the gate judges the
portfolio's joint value with its defaults, as :meth:`Toolkit.portfolio_incubation` does.

Holding two strategies together smooths the curve: a portfolio's daily returns are less
volatile than its members', so its Sharpe ratio, and the gate's PSR, can be higher than
either's. That is what this test watches: a portfolio of strategies without edge must not
incubate more than 5 % of the time beyond doubt (the whole Wilson interval above it), and
one of strategies with an edge must incubate more often than those without, beyond doubt.
Only portfolios that closed the least number of trades are judged.

Whoever fixes several portfolios and trusts the one that incubates chose among them
(ADR-0092). Each world is also such an owner: the portfolios judged in it are one family,
each held to the PSR raised for how many there are (Šidák). In worlds without edge, the
share of families where any portfolio incubates must not exceed 5 % beyond doubt; without
the correction it is measured too, for the report, to show what the correction is for.

A strategy alone rarely reaches that 5 %: its returns are mostly flat days and a few large
ones, and the PSR, which corrects for their skew and tails, is conservative with them. A
portfolio's returns are closer to normal, so its rate comes near the 5 % a PSR of 0.95 lets
through by construction; there are twice as many worlds so that the test still decides.

It writes what it measured to ``$PORTFOLIO_INCUBATION_NULL_WORLDS_REPORT`` when that is set,
for the nightly job to publish.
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
    PriceSeries,
    backtest_strategy,
    edge_series,
    null_series,
)
from investinglab.domain.incubation import evaluate, first_bar_since
from investinglab.domain.portfolio_incubation import portfolio_facts
from support.worlds import bitcoin_daily

pytestmark = pytest.mark.slow

WORLDS = 200
"""Twice the worlds of a strategy's test: a portfolio's rate sits near the PSR's own 5 %."""
LENGTH = 730
"""Two years of daily bars: one to warm the strategies up and decide them, one forward."""
FORWARD = 365
"""A year forward: enough for a real edge to show, more than incubation asks for."""
SEED = 20261225
MARKETS = 2
"""Independent markets in each world: the portfolio holds one strategy on each."""
CAPITAL = 10_000.0
NULLS = (NullWorld.RANDOM_WALK, NullWorld.BOOTSTRAP)
MOMENTUM = 0.8
"""Each return carries 0.8 times the mean of the 20 bars before it (as ``test_null_worlds``)."""
EDGE = "momentum"
POLICY = IncubationPolicy()


@dataclass(frozen=True, slots=True)
class Incubated:
    """How often the gate let a portfolio through in one kind of world.

    Attributes:
        world: The kind of world.
        judged: Portfolios judged, alone.
        edge: Of those, the ones whose PSR reached the policy's.
        incubated: Of those, the ones that incubated, each judged alone.
        families: Worlds with a portfolio judged: each one an owner's family.
        naive: Families where any portfolio incubated, each judged alone.
        corrected: Families where any portfolio incubated, each judged among its family.
    """

    world: str
    judged: int
    edge: int
    incubated: int
    families: int
    naive: int
    corrected: int

    @property
    def rate(self) -> float:
        return self.incubated / self.judged if self.judged else 0.0


def _markets(world: str, index: int) -> list[PriceSeries]:
    source = bitcoin_daily()
    found = []
    for market in range(MARKETS):
        rng = np.random.default_rng([SEED, index, market])
        found.append(
            edge_series(source, persistence=MOMENTUM, rng=rng, length=LENGTH)
            if world == EDGE
            else null_series(source, world, rng=rng, length=LENGTH)
        )
    return found


@cache
def _measure(world: str) -> Incubated:
    judged = edge = incubated = families = naive = corrected = 0
    for index in range(WORLDS):
        markets = _markets(world, index)
        bars = markets[0].bars.index
        zone = markets[0].instrument.timezone
        since = pd.Timestamp(bars[LENGTH - FORWARD]).tz_localize(zone)
        as_of = pd.Timestamp(bars[-1]).tz_localize(zone) + pd.Timedelta(days=1)
        ppy = markets[0].instrument.schedule.sessions_per_year
        family = []
        for strategy in CLASSICS.values():
            results = [
                backtest_strategy(
                    series,
                    strategy,
                    initial_capital=CAPITAL / MARKETS,
                    trade_from=first_bar_since(series.bars.index, since, zone),
                )
                for series in markets
            ]
            facts, _ = portfolio_facts(results, since=since, as_of=as_of, rule=POLICY.decay)
            if facts.trades < POLICY.min_trades:
                continue
            verdict = evaluate(facts, POLICY, periods_per_year=ppy)
            judged += 1
            edge += verdict.statistical.passes
            incubated += verdict.incubated
            family.append((facts, verdict.incubated))
        if family:
            families += 1
            naive += any(alone for _, alone in family)
            corrected += any(
                evaluate(facts, POLICY, periods_per_year=ppy, family=len(family)).incubated
                for facts, _ in family
            )
    return Incubated(world, judged, edge, incubated, families, naive, corrected)


def _report(found: list[Incubated]) -> str:
    lines = [
        "| Mundo | Carteras juzgadas | PSR ≥ 0,95 | Incuban | Tasa | IC 95 % |",
        "| :--- | ---: | ---: | ---: | ---: | :--- |",
    ]
    for item in found:
        interval = wilson_interval(item.incubated, item.judged)
        bounds = "-" if interval is None else f"{interval.low:.1%} a {interval.high:.1%}"
        lines.append(
            f"| {item.world} | {item.judged} | {item.edge} | {item.incubated} | "
            f"{item.rate:.1%} | {bounds} |"
        )
    lines += [
        "",
        "| Mundo | Familias | Alguna incuba, sola | Alguna incuba, con su familia | IC 95 % |",
        "| :--- | ---: | ---: | ---: | :--- |",
    ]
    for item in found:
        interval = wilson_interval(item.corrected, item.families)
        bounds = "-" if interval is None else f"{interval.low:.1%} a {interval.high:.1%}"
        lines.append(
            f"| {item.world} | {item.families} | {item.naive} | {item.corrected} | {bounds} |"
        )
    return "\n".join(lines) + "\n"


def _publish() -> None:
    report = os.environ.get("PORTFOLIO_INCUBATION_NULL_WORLDS_REPORT")
    if report:
        measured = [_measure(world) for world in (*NULLS, EDGE)]
        Path(report).write_text(_report(measured), encoding="utf-8")


@pytest.mark.parametrize("world", NULLS)
def test_a_portfolio_without_edge_rarely_incubates(world: NullWorld) -> None:
    found = _measure(world)

    assert found.judged >= WORLDS
    interval = wilson_interval(found.incubated, found.judged)
    assert interval is not None
    assert interval.low <= FALSE_POSITIVE_LIMIT, _report([found])


@pytest.mark.parametrize("world", NULLS)
def test_an_owner_without_edge_rarely_sees_any_portfolio_incubate(world: NullWorld) -> None:
    found = _measure(world)

    assert found.families >= WORLDS // 2
    assert found.corrected <= found.naive  # the family only ever asks more
    interval = wilson_interval(found.corrected, found.families)
    assert interval is not None
    assert interval.low <= FALSE_POSITIVE_LIMIT, _report([found])


def test_a_portfolio_with_an_edge_incubates_more_often() -> None:
    edge = _measure(EDGE)
    nulls = [_measure(world) for world in NULLS]
    _publish()

    found = wilson_interval(edge.incubated, edge.judged)
    none = wilson_interval(sum(n.incubated for n in nulls), sum(n.judged for n in nulls))
    assert found is not None
    assert none is not None
    assert found.low > none.high, _report([*nulls, edge])

    # judged among its family, an owner with an edge still sees one incubate far more often
    found = wilson_interval(edge.corrected, edge.families)
    none = wilson_interval(sum(n.corrected for n in nulls), sum(n.families for n in nulls))
    assert found is not None
    assert none is not None
    assert found.low > none.high, _report([*nulls, edge])
