"""The real series the null worlds and the worlds with memory are built from (ADR-0056, ADR-0058).

The recorded Binance daily cassette ``binance/btc_usdt_1d_2025`` (REAL candles of 2025, for the
texture): the worlds built from it are SYNTHETIC, and say so in their source.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pandas as pd

from investinglab.domain import (
    LABORATORY_PRESETS,
    USD,
    AssetClass,
    DataSource,
    Frequency,
    LaboratoryRun,
    PriceSeries,
    laboratory_null_run,
)
from support.cassettes import load_cassette
from support.factories import make_instrument

if TYPE_CHECKING:
    from investinglab.analytics.validation import NullWorld

CASSETTE = "binance/btc_usdt_1d_2025"


def bitcoin_daily() -> PriceSeries:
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


def laboratory_run(preset: str, kind: NullWorld, seed: tuple[int, int]) -> LaboratoryRun:
    """The Laboratory with ``preset`` on one null world of the cassette (for a process pool)."""
    return laboratory_null_run(
        bitcoin_daily(), kind, config=LABORATORY_PRESETS[preset], seed=list(seed)
    )
