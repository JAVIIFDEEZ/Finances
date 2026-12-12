"""Parity with CryptoWorld: where a direction call is resolved, and when the record drifts.

``fixtures/parity/cryptoworld_predictions.json`` holds what CryptoWorld's own code gave
(``scripts/record_parity.py`` ran it) on the daily and the hourly Binance cassettes: for calls
on thirty bars of each, five bars ahead and one, made at four moments (at the open of the bar
called, half way through it, at its close and half way through the next bar), the moment its
``log_prediction`` resolves them at (from its own table of minutes per interval) and the close
its ``_price_at`` takes then; and the fixed gaps of its drift monitor.

Where they differ, it is on purpose (ADR-0070), and the test says which:

* **The bar it resolves on.** CryptoWorld resolves at the moment of the call plus ``horizon``
  intervals, on the first candle that opens at or after it: ``horizon`` bars after the bar
  called **plus every bar begun since that bar opened**. Only a call at the very open of the
  bar called, before it has a close, lands on the bar it is about; a call on a finished bar
  lands one bar late at best. Here the outcome is the label the model learnt:
  ``close[t + horizon] > close[t]``.
* **Drift.** Its fixed gaps (eight and fifteen points below the promise, from ten outcomes)
  call luck drift with few calls and call real drift stable with many; here the hits are
  tested against the promise.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.direction import Call, Verdict, direction_dataset, direction_features
from investinglab.domain.predictions import (
    DriftStatus,
    PredictionRecord,
    Resolution,
    Status,
    resolve,
    track_record,
)
from investinglab.domain.time import Frequency
from support.cassettes import load_cassette

FIXTURE = (
    Path(__file__).resolve().parents[1] / "fixtures" / "parity" / "cryptoworld_predictions.json"
)
PARITY: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
SERIES: list[dict[str, Any]] = PARITY["series"]
MONITORING: dict[str, Any] = PARITY["monitoring"]
FREQUENCIES = {"1d": Frequency.DAY_1, "1h": Frequency.HOUR_1}
MADE = datetime(2026, 12, 11, tzinfo=UTC)


def _bars(name: str) -> pd.DataFrame:
    """The cassette's candles, oldest first, with their open times in milliseconds."""
    rows = {
        int(row[0]): row for exchange in load_cassette(name).exchanges for row in exchange.payload
    }
    times = sorted(rows)
    return pd.DataFrame(
        {
            "open_time": times,
            **{
                field: [float(rows[t][column]) for t in times]
                for field, column in (("high", 2), ("low", 3), ("close", 4), ("volume", 5))
            },
        }
    )


BARS = {series["candles"]: _bars(series["candles"]) for series in SERIES}


def _closes(series: dict[str, Any]) -> pd.Series:
    """Closes labelled as the domain labels them: open times, or sessions for days."""
    bars = BARS[series["candles"]]
    stamps = pd.to_datetime(bars["open_time"], unit="ms", utc=True)
    index = (
        pd.DatetimeIndex(stamps.dt.tz_localize(None).dt.normalize())
        if series["interval"] == "1d"
        else pd.DatetimeIndex(stamps)
    )
    return pd.Series(bars["close"].to_numpy(), index=index)


def _case_id(series: dict[str, Any], case: dict[str, Any]) -> str:
    return f"{series['interval']}-h{case['horizon']}-{case['called']}-{case['moment']}"


def _record(
    series: dict[str, Any], closes: pd.Series, called: int, horizon: int
) -> PredictionRecord:
    return PredictionRecord(
        symbol="BTCUSDT",
        frequency=FREQUENCIES[series["interval"]],
        horizon=horizon,
        bar=pd.Timestamp(closes.index[called]),
        close=float(closes.iloc[called]),
        call=Call.UP,
        probability=0.6,
        verdict=Verdict.WEAK,
        promised=0.55,
        made_at=MADE,
        continuous=True,
    )


CASES = [
    pytest.param(series, case, id=_case_id(series, case))
    for series in SERIES
    for case in series["cases"]
]


@pytest.mark.parametrize("series", SERIES, ids=lambda series: series["interval"])
def test_its_table_of_minutes_is_the_spacing_of_the_candles(series: dict[str, Any]) -> None:
    opens = BARS[series["candles"]]["open_time"].to_numpy()

    assert set(np.diff(opens).tolist()) == {series["minutes"] * 60_000}


@pytest.mark.parametrize(("series", "case"), CASES)
def test_it_takes_the_first_candle_that_opens_at_or_after_the_moment_due(
    series: dict[str, Any], case: dict[str, Any]
) -> None:
    bars = BARS[series["candles"]]
    opens = bars["open_time"].to_numpy()

    assert case["due"] == case["made"] + series["minutes"] * case["horizon"] * 60_000
    later = np.flatnonzero(opens >= case["due"])
    assert case["close"] == (None if later.size == 0 else float(bars["close"].iloc[later[0]]))


@pytest.mark.parametrize(("series", "case"), CASES)
def test_that_is_horizon_bars_later_plus_every_bar_begun_since_the_bar_called_opened(
    series: dict[str, Any], case: dict[str, Any]
) -> None:
    opens = BARS[series["candles"]]["open_time"].to_numpy()
    later = np.flatnonzero(opens >= case["due"])
    late = math.ceil(case["moment"])
    theirs = case["called"] + case["horizon"] + late

    assert (later[0] if later.size else len(opens)) == min(theirs, len(opens))
    assert (late == 0) == (case["moment"] == 0.0)  # on time only before the bar has a close


@pytest.mark.parametrize("series", SERIES, ids=lambda series: series["interval"])
def test_here_it_resolves_on_the_label_the_model_learnt(series: dict[str, Any]) -> None:
    bars = BARS[series["candles"]]
    closes = _closes(series)
    features = direction_features(bars["close"], bars["high"], bars["low"], bars["volume"])
    for horizon in sorted({case["horizon"] for case in series["cases"]}):
        data = direction_dataset(features, bars["close"], horizon=horizon)
        labels = dict(zip(data.positions.tolist(), data.targets.tolist(), strict=True))
        called = sorted({case["called"] for case in series["cases"]})
        for position in called:
            found = resolve(_record(series, closes, position, horizon), closes)
            if position + horizon >= len(closes):
                assert found.status is Status.PENDING
                continue
            assert found.status is Status.RESOLVED
            assert found.target == closes.index[position + horizon]
            if position in labels:
                assert found.up == bool(labels[position])


@pytest.mark.parametrize(
    ("series", "horizon", "share"),
    [
        (SERIES[0], 5, 0.121),
        (SERIES[0], 1, 0.236),
        (SERIES[1], 5, 0.121),
        (SERIES[1], 1, 0.243),
    ],
    ids=["1d-h5", "1d-h1", "1h-h5", "1h-h1"],
)
def test_one_bar_late_its_outcome_is_not_the_label_on_many_bars(
    series: dict[str, Any], horizon: int, share: float
) -> None:
    """A call made right at the close of its bar, CryptoWorld's best case (ADR-0070)."""
    close = BARS[series["candles"]]["close"].to_numpy()
    start = close[: -horizon - 1]
    label = close[horizon:-1] > start
    theirs = close[horizon + 1 :] > start

    assert round(float(np.mean(label != theirs)), 3) == share


def _their_status(hits: int, calls: int, promised: float) -> str:
    """CryptoWorld's drift status, from its fixed gaps and minimum sample."""
    realized = round(hits / calls, 4)
    gap = round(realized - round(promised, 4), 4)
    if calls < MONITORING["min_resolved"]:
        return "insufficient"
    if gap <= MONITORING["drift_gap"]:
        return "drift"
    if gap <= MONITORING["watch_gap"]:
        return "watch"
    return "ok"


def _daily(hits: int, calls: int, promised: float) -> list[tuple[PredictionRecord, Resolution]]:
    """Calls one day ahead on consecutive days: none overlaps another."""
    days = pd.date_range("2025-01-01", periods=calls + 1, freq="D")
    entries = []
    for position in range(calls):
        record = PredictionRecord(
            symbol="BTCUSDT",
            frequency=Frequency.DAY_1,
            horizon=1,
            bar=days[position],
            close=100.0,
            call=Call.UP,
            probability=0.6,
            verdict=Verdict.EDGE,
            promised=promised,
            made_at=MADE + pd.Timedelta(days=position),
            continuous=True,
        )
        end = 101.0 if position < hits else 99.0
        entries.append((record, Resolution(Status.RESOLVED, days[position + 1], 100.0, end)))
    return entries


def test_its_thresholds_are_the_ones_described() -> None:
    assert MONITORING == {"watch_gap": -0.08, "drift_gap": -0.15, "min_resolved": 10}


def test_fifteen_points_below_with_ten_calls_is_drift_there_and_chance_here() -> None:
    found = track_record(_daily(hits=4, calls=10, promised=0.6))

    assert _their_status(4, 10, 0.6) == "drift"
    assert found.hits is not None
    assert found.hits.p_value > 0.15
    assert found.drift is DriftStatus.OK


def test_six_points_below_with_a_thousand_calls_is_stable_there_and_drift_here() -> None:
    found = track_record(_daily(hits=520, calls=1000, promised=0.58))

    assert _their_status(520, 1000, 0.58) == "ok"
    assert found.hits is not None
    assert found.hits.p_value < 1e-3
    assert found.drift is DriftStatus.DRIFT
