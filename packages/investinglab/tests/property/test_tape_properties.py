"""Property-based tests: what holds for any tape of trades (SYNTHETIC, ADR-0073)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from investinglab.domain import AssetClass, Currency, Frequency, InvalidSeriesError, TradeTape
from support.factories import SYNTHETIC_SOURCE, make_instrument

INSTRUMENT = make_instrument(
    "TEST/USDT", currency=Currency("USDT"), asset_class=AssetClass.CRYPTO, exchange=None
)
START = pd.Timestamp("2026-03-02 23:50", tz="UTC")
MINUTES = 20


@st.composite
def tapes(draw: st.DrawFn) -> TradeTape:
    """Trades at any moments of twenty minutes, any prices and sizes, any side."""
    n = draw(st.integers(min_value=0, max_value=80))
    moments = sorted(draw(st.lists(st.integers(0, MINUTES * 60_000 - 1), min_size=n, max_size=n)))
    prices = draw(st.lists(st.floats(1.0, 1e5), min_size=n, max_size=n))
    sizes = draw(st.lists(st.floats(1e-6, 1e3), min_size=n, max_size=n))
    sides = draw(st.lists(st.booleans(), min_size=n, max_size=n))
    data = pd.DataFrame(
        {
            "id": np.arange(n, dtype="int64"),
            "price": np.array(prices, dtype="float64"),
            "quantity": np.array(sizes, dtype="float64"),
            "buy": np.array(sides, dtype=bool),
        },
        index=START + pd.to_timedelta(np.array(moments, dtype="int64"), unit="ms"),
    )
    end = START + pd.Timedelta(minutes=MINUTES)
    return TradeTape(INSTRUMENT, SYNTHETIC_SOURCE, START, end, data)


@settings(max_examples=60, deadline=None)
@given(tape=tapes())
def test_joining_a_takers_trades_keeps_every_unit_and_every_dollar(tape: TradeTape) -> None:
    joined = tape.prints()

    assert len(joined) <= len(tape)
    assert joined["trades"].sum() == len(tape)
    assert joined["quantity"].sum() == pytest.approx(tape.trades["quantity"].sum())
    assert joined["notional"].sum() == pytest.approx(tape.notional.sum())
    single = joined[joined["trades"] == 1]
    assert (single["price"] == single["first_price"]).all()
    assert (single["first_price"] == single["last_price"]).all()


@settings(max_examples=60, deadline=None)
@given(tape=tapes())
def test_the_running_vwap_stays_between_the_prices_of_its_session(tape: TradeTape) -> None:
    vwap = tape.vwap(Frequency.DAY_1)
    since = vwap["since"].to_numpy()
    running = vwap["vwap"].to_numpy()
    prices = tape.trades["price"].to_numpy()

    for session in np.unique(since):
        mine = since == session
        assert (running[mine] >= np.minimum.accumulate(prices[mine]) * (1 - 1e-9)).all()
        assert (running[mine] <= np.maximum.accumulate(prices[mine]) * (1 + 1e-9)).all()
    assert (vwap["sigma"] >= 0).all()


@settings(max_examples=60, deadline=None)
@given(tape=tapes(), minutes=st.sampled_from([Frequency.MINUTE_1, Frequency.MINUTE_5]))
def test_bars_hold_every_unit_of_the_minutes_they_cover(
    tape: TradeTape, minutes: Frequency
) -> None:
    try:
        bars = tape.bars(minutes)
    except InvalidSeriesError:
        return  # fewer than three bars with trades
    flow = tape.flow(minutes)
    trades = tape.trades
    opens = pd.DatetimeIndex(trades.index).floor(pd.Timedelta(minutes=minutes.minutes or 0))
    covered = trades[opens.isin(bars.bars.index)]

    assert bars.bars["volume"].sum() == pytest.approx(covered["quantity"].sum())
    assert flow.flow["quote_volume"].sum() == pytest.approx(
        (covered["price"] * covered["quantity"]).sum()
    )
    assert (flow.buy_volume <= flow.volume * (1 + 1e-12)).all()
    assert list(flow.flow.index) == list(bars.bars.index)


@settings(max_examples=60, deadline=None)
@given(tape=tapes(), low=st.floats(1.0, 1e6), factor=st.floats(1.0, 100.0))
def test_a_higher_threshold_never_finds_more_large_trades(
    tape: TradeTape, low: float, factor: float
) -> None:
    fewer = tape.large_trades(low * factor)
    more = tape.large_trades(low)

    assert fewer.count <= more.count
    assert fewer.notional <= more.notional + 1e-6
    assert more.notional <= more.total_notional * (1 + 1e-9) + 1e-9
