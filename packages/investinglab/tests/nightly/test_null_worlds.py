"""The robustness verdict on worlds without edge, and with one (ADR-0056, ADR-0058).

Nightly only (``-m slow``, ``just null-worlds``): hundreds of robustness tests. The worlds are
built from the recorded Binance daily cassette ``binance/btc_usdt_1d_2025`` (real returns,
for the texture) and are SYNTHETIC: random walks with its volatility, stationary bootstraps
and block permutations of its demeaned returns. Every classic strategy is tested on its own,
and the best of them as a search would choose it.

It fails when a rate is above 5 % beyond doubt (its whole Wilson interval is), and writes what
it measured to ``$NULL_WORLDS_REPORT`` when that is set, for the nightly job to publish.

The other error is measured too: in SYNTHETIC worlds with strong momentum, where the trend
strategies have a true Sharpe ratio near 3 (``verdict_calibration``), the verdict must keep
calling them robust. It fails when the rate is below half of what the calibration measured on
the same worlds, beyond doubt.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest

from investinglab.analytics.search import CLASSICS
from investinglab.analytics.validation import DEFAULT_POLICY, NullWorld, Verdict, wilson_interval
from investinglab.analytics.validation.calibration import DiagnosticArrays
from investinglab.domain import (
    FALSE_POSITIVE_LIMIT,
    FalsePositives,
    Procedure,
    edge_series,
    false_positives,
    procedure_robustness,
)
from support.calibration import load_cases
from support.worlds import bitcoin_daily

pytestmark = pytest.mark.slow

WORLDS = 30
SEED = 20261201
MEASURED: list[FalsePositives] = []

EDGE_WORLDS = 20
MOMENTUM = 0.8
"""Each return carries 0.8 times the mean of the 20 bars before it."""
TREND = ("sma_crossover", "ema_trend", "donchian_breakout")
"""The strategies that win with momentum: a true Sharpe ratio near 3 in these worlds."""
POWER_SHARE = 0.5
"""The share of the calibration's power the verdict must keep, at least."""


def _calibrated_power(procedure: Procedure) -> float:
    """What the recorded calibration approves of the trend strategies in the same worlds.

    Momentum 0.8, a year of bars and the ``fast`` budget, as here; under the default policy.
    """
    cases = [
        case
        for case in load_cases()
        if case.world == "memory"
        and case.persistence == MOMENTUM
        and case.bars == len(bitcoin_daily().bars)
        and case.preset == "fast"
        and case.procedure is procedure
        and case.strategy in TREND
    ]
    robust = DiagnosticArrays.of([case.diagnostics for case in cases]).robust(DEFAULT_POLICY)
    return float(robust.mean())


def _report(found: list[FalsePositives]) -> str:
    lines = [
        "| Mundo | Procedimiento | Mundos | Pruebas | Robustas | Tasa | IC 95 % |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | :--- |",
    ]
    for item in found:
        interval = item.interval()
        bounds = "-" if interval is None else f"{interval.low:.1%} a {interval.high:.1%}"
        lines.append(
            f"| {item.world} | {item.procedure} | {item.worlds} | {item.tested} | "
            f"{item.robust} | {item.rate:.1%} | {bounds} |"
        )
    return "\n".join(lines) + "\n"


@pytest.mark.parametrize("procedure", list(Procedure))
@pytest.mark.parametrize("world", list(NullWorld))
def test_the_verdict_approves_little_where_there_is_nothing(
    world: NullWorld, procedure: Procedure
) -> None:
    found = false_positives(
        bitcoin_daily(), CLASSICS, kind=world, procedure=procedure, worlds=WORLDS, seed=SEED
    )
    MEASURED.append(found)
    report = os.environ.get("NULL_WORLDS_REPORT")
    if report:
        Path(report).write_text(_report(MEASURED), encoding="utf-8")

    assert found.tested >= WORLDS
    assert not found.exceeds(FALSE_POSITIVE_LIMIT), _report([found])


@pytest.mark.parametrize("procedure", list(Procedure))
def test_the_verdict_finds_an_edge_that_is_there(procedure: Procedure) -> None:
    source = bitcoin_daily()
    tested = approved = 0
    strategies = CLASSICS if procedure is Procedure.BEST else {n: CLASSICS[n] for n in TREND}
    for index in range(EDGE_WORLDS):
        world = edge_series(source, persistence=MOMENTUM, rng=np.random.default_rng([SEED, index]))
        for name, found in procedure_robustness(world, strategies, procedure):
            if name in TREND:  # the best of a search may be another, without the edge
                tested += 1
                approved += found.verdict.verdict is Verdict.ROBUST

    floor = POWER_SHARE * _calibrated_power(procedure)
    interval = wilson_interval(approved, tested)
    assert interval is not None
    assert floor > 0  # the calibration approves some of them: there is a floor to keep
    assert interval.high >= floor, f"{approved} of {tested} robust, below {floor:.0%}: {interval}"
