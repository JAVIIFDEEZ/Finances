"""Parity with CryptoWorld: the same triple barrier, entry by entry.

``fixtures/parity/cryptoworld_labeling.json`` holds what CryptoWorld's own ``labeling`` gave
(``scripts/record_parity.py`` ran it) on the daily and the hourly Binance cassettes:

* the realized volatility before each bar, with two windows;
* the triple barrier of every bar as an entry, and of a random draw of them (some warming up,
  some near the end), with its default barriers, symmetric ones and wide ones;
* the average uniqueness and the meta-labels of those labels;
* the bet size of a grid of probabilities, for several fractions and floors.

Each entry labelled here touches the same barrier, on the same bar, at the same prices.
Where they differ, it is on purpose (ADR-0065), and the test says which:

* **An entry with no volatility window before it** is not labelled here (CryptoWorld fills
  its volatility with one measured later).
* **An entry whose horizon runs past the end of the data** without touching a barrier is
  unresolved here; CryptoWorld labels it a timeout at the last close.
* **A short** has its own geometry here; CryptoWorld labels longs only. With symmetric
  barriers a short is a long's mirror, except where one bar touches both barriers: the stop
  is taken, and a short's stop is the upper one.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from investinglab.analytics.labeling import (
    BarrierLabels,
    Barriers,
    Outcome,
    average_uniqueness,
    bet_size,
    meta_labels,
    realized_volatility,
    triple_barrier,
)
from support.cassettes import load_cassette

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "parity" / "cryptoworld_labeling.json"
PARITY: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
SERIES: list[dict[str, Any]] = PARITY["series"]
ROUNDED = 5e-7 + 1e-9
"""CryptoWorld rounds a label's prices, return and volatility to six decimals."""
RELATIVE = 1e-12
"""Floating-point noise only."""


def _bars(name: str) -> dict[str, np.ndarray]:
    rows = {
        int(row[0]): row for exchange in load_cassette(name).exchanges for row in exchange.payload
    }
    times = sorted(rows)
    return {
        field: np.array([float(rows[t][column]) for t in times])
        for field, column in (("high", 2), ("low", 3), ("close", 4))
    }


BARS = {series["candles"]: _bars(series["candles"]) for series in SERIES}
VOLATILITY = [(s["candles"], v) for s in SERIES for v in s["volatility"]]
CASES = [(s["candles"], case) for s in SERIES for case in s["cases"]]


def _case_id(item: tuple[str, dict[str, Any]]) -> str:
    name, case = item
    drawn = "all" if case["entries"] is None else "drawn"
    return f"{name.split('_')[2]}-{'-'.join(str(v) for v in case['barriers'])}-{drawn}"


def _labels(name: str, case: dict[str, Any], sides: int = 1) -> BarrierLabels:
    profit, stop, horizon, window = case["barriers"]
    bars = BARS[name]
    return triple_barrier(
        bars["close"],
        bars["high"],
        bars["low"],
        entries=case["entries"],
        sides=sides,
        barriers=Barriers(profit, stop, horizon, window),
    )


def _theirs(case: dict[str, Any]) -> dict[int, dict[str, Any]]:
    """CryptoWorld's labels, by entry bar."""
    columns: dict[str, list[Any]] = case["labels"]
    return {
        int(t0): {field: values[k] for field, values in columns.items()}
        for k, t0 in enumerate(columns["t0"])
    }


@pytest.mark.parametrize(("name", "recorded"), VOLATILITY, ids=lambda v: str(v)[:12])
def test_the_volatility_before_each_bar(name: str, recorded: dict[str, Any]) -> None:
    window = recorded["window"]
    found = realized_volatility(BARS[name]["close"], window)
    theirs = np.array(recorded["values"], dtype=float)
    assert np.isnan(found[: window + 1]).all()  # CryptoWorld fills these with a later one
    np.testing.assert_allclose(found[window + 1 :], theirs[window + 1 :], rtol=RELATIVE, atol=0)


@pytest.mark.parametrize("item", CASES, ids=_case_id)
def test_each_entry_touches_the_same_barrier_first(item: tuple[str, dict[str, Any]]) -> None:
    name, case = item
    found = _labels(name, case)
    theirs = _theirs(case)
    assert len(found) > 0
    for k, t0 in enumerate(found.entries):
        label = theirs[int(t0)]
        assert (found.exits[k], found.outcomes[k]) == (label["t1"], label["label"])
        for field, value in (
            ("entry_price", found.entry_prices[k]),
            ("exit_price", found.exit_prices[k]),
            ("upper", found.upper[k]),
            ("lower", found.lower[k]),
            ("sigma", found.sigma[k]),
            ("ret", found.returns[k]),
        ):
            assert value == pytest.approx(label[field], abs=ROUNDED), field


@pytest.mark.parametrize("item", CASES, ids=_case_id)
def test_the_entries_left_out_are_the_ones_nobody_can_label(
    item: tuple[str, dict[str, Any]],
) -> None:
    name, case = item
    _, _, horizon, window = case["barriers"]
    n = BARS[name]["close"].size
    found = _labels(name, case)
    theirs = _theirs(case)
    left_out = sorted(set(theirs) - set(found.entries.tolist()))
    warming = [t0 for t0 in left_out if t0 <= window]
    cut = [t0 for t0 in left_out if t0 > window]
    assert found.warming == len(warming)
    assert found.flat == 0
    for t0 in cut:  # a timeout before its horizon: the data ended
        assert theirs[t0]["label"] == Outcome.TIME
        assert theirs[t0]["t1"] == n - 1 < t0 + horizon
    entries = range(n) if case["entries"] is None else case["entries"]
    last = int(n - 1 in entries)  # CryptoWorld skips an entry on the last bar
    assert found.unresolved == len(cut) + last
    assert set(found.entries.tolist()) <= set(theirs)


@pytest.mark.parametrize("item", CASES, ids=_case_id)
def test_the_same_uniqueness_of_the_same_labels(item: tuple[str, dict[str, Any]]) -> None:
    name, case = item
    columns = case["labels"]
    found = average_uniqueness(columns["t0"], columns["t1"], BARS[name]["close"].size)
    np.testing.assert_allclose(found, case["uniqueness"], rtol=RELATIVE, atol=0)


@pytest.mark.parametrize("item", CASES, ids=_case_id)
def test_the_same_meta_labels(item: tuple[str, dict[str, Any]]) -> None:
    name, case = item
    found = _labels(name, case)
    hits = meta_labels(found).hits
    position = {int(t0): k for k, t0 in enumerate(case["labels"]["t0"])}
    theirs = [case["meta"]["y"][position[int(t0)]] for t0 in found.entries]
    assert hits.tolist() == theirs


@pytest.mark.parametrize(
    "item",
    [item for item in CASES if item[1]["barriers"][0] == item[1]["barriers"][1]],
    ids=_case_id,
)
def test_a_short_mirrors_a_long_with_symmetric_barriers(item: tuple[str, dict[str, Any]]) -> None:
    name, case = item
    bars = BARS[name]
    longs = _labels(name, case)
    shorts = _labels(name, case, sides=-1)
    np.testing.assert_array_equal(shorts.entries, longs.entries)
    exit_bar = longs.exits
    both = (bars["high"][exit_bar] >= longs.upper) & (bars["low"][exit_bar] <= longs.lower)
    mirrored = ~both
    np.testing.assert_array_equal(shorts.outcomes[mirrored], -longs.outcomes[mirrored])
    np.testing.assert_array_equal(shorts.exits[mirrored], longs.exits[mirrored])
    # where one bar touches both, the stop is taken whichever the side
    assert both.any()
    assert (shorts.outcomes[both] == Outcome.STOP).all()
    assert (longs.outcomes[both] == Outcome.STOP).all()


@pytest.mark.parametrize(
    "grid", PARITY["bet_sizes"], ids=lambda g: f"{g['max_fraction']}-{g['floor']}"
)
def test_the_same_bet_size(grid: dict[str, Any]) -> None:
    found = [bet_size(p, grid["max_fraction"], grid["floor"]) for p in grid["probabilities"]]
    np.testing.assert_allclose(found, grid["sizes"], rtol=RELATIVE, atol=1e-15)
