"""The robustness verdict on worlds without edge: at most 5 % robust (ADR-0056).

Nightly only (``-m slow``, ``just null-worlds``): hundreds of robustness tests. The worlds are
built from the recorded Binance daily cassette ``binance/btc_usdt_1d_2025`` (real returns,
for the texture) and are SYNTHETIC: random walks with its volatility, stationary bootstraps
and block permutations of its demeaned returns. Every classic strategy is tested on its own,
and the best of them as a search would choose it.

It fails when a rate is above 5 % beyond doubt (its whole Wilson interval is), and writes what
it measured to ``$NULL_WORLDS_REPORT`` when that is set, for the nightly job to publish.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest

from investinglab.analytics.search import CLASSICS
from investinglab.analytics.validation import NullWorld
from investinglab.domain import (
    FALSE_POSITIVE_LIMIT,
    USD,
    AssetClass,
    DataSource,
    FalsePositives,
    Frequency,
    PriceSeries,
    Procedure,
    false_positives,
)
from support.cassettes import load_cassette
from support.factories import make_instrument

pytestmark = pytest.mark.slow

CASSETTE = "binance/btc_usdt_1d_2025"
WORLDS = 30
SEED = 20261201
MEASURED: list[FalsePositives] = []


def _bitcoin() -> PriceSeries:
    """The recorded daily candles, as a series whose source says where they came from."""
    rows = [row for exchange in load_cassette(CASSETTE).exchanges for row in exchange.payload]
    frame = pd.DataFrame(
        {
            "time": [int(row[0]) for row in rows],
            "open": [float(row[1]) for row in rows],
            "high": [float(row[2]) for row in rows],
            "low": [float(row[3]) for row in rows],
            "close": [float(row[4]) for row in rows],
            "volume": [float(row[5]) for row in rows],
        }
    ).drop_duplicates("time")
    frame = frame.sort_values("time").set_index(pd.to_datetime(frame["time"], unit="ms"))
    return PriceSeries(
        instrument=make_instrument(
            "BTC/USDT", currency=USD, asset_class=AssetClass.CRYPTO, exchange=None
        ),
        frequency=Frequency.DAY_1,
        source=DataSource(
            provider="binance", retrieved_at=datetime(2026, 1, 1, tzinfo=UTC), dataset=CASSETTE
        ),
        data=frame[["open", "high", "low", "close", "volume"]],
    )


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
        _bitcoin(), CLASSICS, kind=world, procedure=procedure, worlds=WORLDS, seed=SEED
    )
    MEASURED.append(found)
    report = os.environ.get("NULL_WORLDS_REPORT")
    if report:
        Path(report).write_text(_report(MEASURED), encoding="utf-8")

    assert found.tested >= WORLDS
    assert not found.exceeds(FALSE_POSITIVE_LIMIT), _report([found])
