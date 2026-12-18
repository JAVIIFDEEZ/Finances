"""The trade tape: validation, bars from trades, session VWAP and large trades (ADR-0073).

Every tape here is SYNTHETIC (``support.factories.make_tape`` or a handful of trades
written in the test), never market data.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import pytest

from investinglab.domain import (
    AssetClass,
    Currency,
    DomainError,
    FlowField,
    Frequency,
    InvalidSeriesError,
    LargeTrades,
    TradeTape,
)
from investinglab.domain.tape import BAR_TABLE_COLUMNS, PRINT_COLUMNS, VWAP_COLUMNS
from support.factories import SYNTHETIC_SOURCE, make_instrument, make_tape

START = pd.Timestamp("2026-03-02 09:00", tz="UTC")
END = pd.Timestamp("2026-03-02 09:05", tz="UTC")
CRYPTO = make_instrument(
    "TEST/USDT", currency=Currency("USDT"), asset_class=AssetClass.CRYPTO, exchange=None
)


def _at(*seconds: float) -> pd.DatetimeIndex:
    return pd.DatetimeIndex([START + pd.Timedelta(seconds=s) for s in seconds])


def _tape(data: pd.DataFrame, start: Any = START, end: Any = END) -> TradeTape:
    return TradeTape(CRYPTO, SYNTHETIC_SOURCE, start, end, data)


def _trades(**columns: Any) -> pd.DataFrame:
    seconds = columns.pop("seconds", (1.0, 2.0, 3.0))
    base: dict[str, Any] = {"price": [100.0, 101.0, 102.0], "quantity": [1.0, 2.0, 3.0]}
    return pd.DataFrame(base | columns, index=_at(*seconds))


# ── Validation ───────────────────────────────────────────────────────


def test_a_tape_keeps_its_trades_and_its_coverage() -> None:
    tape = _tape(_trades(id=[7, 8, 9], buy=[True, False, True], fills=[1, 2, 1]))

    assert (tape.symbol, tape.currency, len(tape)) == ("TEST/USDT", "USDT", 3)
    assert (tape.start, tape.end) == (START, END)
    assert tape.has_aggressor_side
    assert list(tape.trades.columns) == ["id", "price", "quantity", "buy", "fills"]
    assert tape.notional.tolist() == [100.0, 202.0, 306.0]
    assert "n=3" in repr(tape)


def test_a_quiet_window_is_an_empty_tape_not_an_error() -> None:
    tape = _tape(pd.DataFrame({"price": [], "quantity": []}, index=pd.DatetimeIndex([], tz="UTC")))

    assert len(tape) == 0
    assert tape.prints().empty
    assert tape.vwap().empty
    assert tape.large_trades(1.0).count == 0


def test_the_coverage_is_converted_to_utc() -> None:
    madrid = START.tz_convert("Europe/Madrid")

    tape = _tape(_trades(), start=madrid)

    assert str(tape.start.tz) == "UTC"
    assert tape.start == START


@pytest.mark.parametrize(
    ("start", "end", "message"),
    [
        (END, START, "not before"),
        (START, START, "not before"),
        (START.tz_localize(None), END, "timezone-aware"),
        (START, END.tz_localize(None), "timezone-aware"),
    ],
)
def test_the_coverage_is_a_window_in_time(start: Any, end: Any, message: str) -> None:
    with pytest.raises(DomainError, match=message):
        _tape(_trades(), start=start, end=end)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (_trades(seconds=(3.0, 2.0, 1.0)), "time order"),
        (_trades(seconds=(-1.0, 2.0, 3.0)), "outside the coverage"),
        (_trades(seconds=(1.0, 2.0, 300.0)), "outside the coverage"),
        (_trades(price=[100.0, 0.0, 102.0]), "'price' has 1"),
        (_trades(quantity=[1.0, np.nan, 3.0]), "'quantity' has 1"),
        (_trades(price=["a", "b", "c"]), "'price' must be numeric"),
        (_trades(buy=[1, 0, 1]), "'buy' must be boolean"),
        (_trades(id=[1.5, 2.5, 3.5]), "'id' must be integer"),
        (_trades(id=[3, 2, 1]), "ids must be unique and increase"),
        (_trades(id=[1, 1, 2]), "ids must be unique and increase"),
        (_trades(fills=[1, 0, 1]), "at least one fill"),
        (_trades(side=[1, 0, 1]), "unknown columns"),
        (_trades().drop(columns="quantity"), "'quantity' column is required"),
        (_trades().tz_localize(None), "timezone-aware index"),
        (_trades().reset_index(drop=True), "DatetimeIndex"),
    ],
)
def test_every_broken_rule_is_reported(data: pd.DataFrame, message: str) -> None:
    with pytest.raises(InvalidSeriesError, match=message):
        _tape(data)


def test_trades_must_be_a_table() -> None:
    with pytest.raises(InvalidSeriesError, match="must be a DataFrame"):
        _tape([1, 2, 3])  # type: ignore[arg-type]


def test_several_trades_may_share_a_moment() -> None:
    tape = _tape(_trades(seconds=(1.0, 1.0, 1.0), id=[1, 2, 3]))

    assert len(tape) == 3


# ── Bars ─────────────────────────────────────────────────────────────


def test_bars_are_built_from_the_trades_of_each_minute() -> None:
    tape = make_tape(400, start="2026-03-02 09:00:20", minutes=6)
    trades = tape.trades

    bars = tape.bars(Frequency.MINUTE_1)

    # The first and the last minutes are partly outside the coverage: they are not built.
    assert bars.bars.index[0] == pd.Timestamp("2026-03-02 09:01", tz="UTC")
    assert bars.bars.index[-1] == pd.Timestamp("2026-03-02 09:05", tz="UTC")
    minute = trades.loc["2026-03-02 09:02":"2026-03-02 09:02:59.999"]
    row = bars.bars.loc[pd.Timestamp("2026-03-02 09:02", tz="UTC")]
    assert row["open"] == minute["price"].iloc[0]
    assert row["close"] == minute["price"].iloc[-1]
    assert row["high"] == minute["price"].max()
    assert row["low"] == minute["price"].min()
    assert row["volume"] == pytest.approx(minute["quantity"].sum())
    assert bars.frequency is Frequency.MINUTE_1
    assert bars.source == SYNTHETIC_SOURCE


def test_a_minute_without_trades_has_no_bar() -> None:
    seconds = (5.0, 10.0, 130.0, 200.0, 250.0)
    tape = _tape(
        pd.DataFrame(
            {"price": [1.0, 2.0, 3.0, 4.0, 5.0], "quantity": [1.0] * 5}, index=_at(*seconds)
        )
    )

    bars = tape.bars(Frequency.MINUTE_1)

    assert [stamp.minute for stamp in bars.bars.index] == [0, 2, 3, 4]


def test_the_flow_of_the_bars_carries_value_fills_and_the_aggressor() -> None:
    tape = make_tape(400, start="2026-03-02 09:00", minutes=15)
    trades = tape.trades

    flow = tape.flow(Frequency.MINUTE_5)

    first = trades.loc[:"2026-03-02 09:04:59.999"]
    row = flow.flow.iloc[0]
    assert len(flow) == 3
    assert row[FlowField.VOLUME] == pytest.approx(first["quantity"].sum())
    assert row[FlowField.QUOTE_VOLUME] == pytest.approx((first["price"] * first["quantity"]).sum())
    assert row[FlowField.TRADES] == first["fills"].sum()
    bought = first[first["buy"]]
    assert row[FlowField.BUY_VOLUME] == pytest.approx(bought["quantity"].sum())
    assert row[FlowField.BUY_QUOTE_VOLUME] == pytest.approx(
        (bought["price"] * bought["quantity"]).sum()
    )
    assert flow.vwap.iloc[0] == pytest.approx(np.average(first["price"], weights=first["quantity"]))


def test_without_fills_or_side_the_flow_counts_trades_and_has_no_split() -> None:
    tape = make_tape(300, start="2026-03-02 09:00", minutes=5, with_fills=False, with_side=False)

    flow = tape.flow(Frequency.MINUTE_1)

    assert flow.column(FlowField.TRADES).sum() == 300
    assert not flow.has_aggressor_side


@pytest.mark.parametrize("frequency", [Frequency.DAY_1, Frequency.WEEK_1])
def test_bars_from_trades_are_intraday(frequency: Frequency) -> None:
    with pytest.raises(DomainError, match="intraday"):
        make_tape().bars(frequency)


def test_too_short_a_tape_builds_too_few_bars() -> None:
    with pytest.raises(InvalidSeriesError, match="at least 3"):
        _tape(_trades()).bars(Frequency.MINUTE_1)


# ── Session VWAP ─────────────────────────────────────────────────────


def test_the_session_vwap_restarts_at_midnight_utc_for_a_market_that_never_closes() -> None:
    tape = make_tape(300, start="2026-01-01 23:50", minutes=20)
    trades = tape.trades

    vwap = tape.vwap(Frequency.DAY_1)

    assert list(vwap.columns) == list(VWAP_COLUMNS)
    # The tape starts after the session opened: until midnight it is the VWAP since its start.
    before = vwap.loc[:"2026-01-01 23:59:59.999"]
    assert (before["since"] == tape.start).all()
    after = vwap.loc["2026-01-02":]
    assert (after["since"] == pd.Timestamp("2026-01-02", tz="UTC")).all()
    session = trades.loc["2026-01-02":]
    assert after["vwap"].iloc[-1] == pytest.approx(
        np.average(session["price"], weights=session["quantity"])
    )
    assert after["volume"].iloc[0] == pytest.approx(session["quantity"].iloc[0])


def test_the_session_follows_the_market_timezone() -> None:
    madrid = make_instrument("TEST.MC")  # Madrid: midnight is 23:00 UTC in winter
    trades = _trades(seconds=(0.0, 60.0, 120.0))
    trades.index = pd.DatetimeIndex(
        ["2026-01-05 22:59", "2026-01-05 23:00", "2026-01-05 23:01"], tz="UTC"
    )
    tape = TradeTape(
        madrid,
        SYNTHETIC_SOURCE,
        pd.Timestamp("2026-01-05 22:00", tz="UTC"),
        pd.Timestamp("2026-01-06 00:00", tz="UTC"),
        trades,
    )

    vwap = tape.vwap(Frequency.DAY_1)

    assert vwap["since"].tolist() == [
        pd.Timestamp("2026-01-05 22:00", tz="UTC"),
        pd.Timestamp("2026-01-05 23:00", tz="UTC"),
        pd.Timestamp("2026-01-05 23:00", tz="UTC"),
    ]
    assert vwap["vwap"].tolist() == pytest.approx([100.0, 101.0, (202.0 + 306.0) / 5])


def test_a_vwap_can_restart_every_period_or_run_over_the_whole_tape() -> None:
    tape = make_tape(200, start="2026-03-02 09:00", minutes=20)

    hourly = tape.vwap(Frequency.MINUTE_15)
    whole = tape.vwap(None)

    assert hourly["since"].nunique() == 2
    assert (whole["since"] == tape.start).all()
    trades = tape.trades
    assert whole["vwap"].iloc[-1] == pytest.approx(
        np.average(trades["price"], weights=trades["quantity"])
    )


def test_a_vwap_is_anchored_to_a_day_at_most() -> None:
    with pytest.raises(DomainError, match="at most to a day"):
        make_tape().vwap(Frequency.WEEK_1)


# ── Bar table ────────────────────────────────────────────────────────


def test_the_bar_table_is_the_bars_with_their_flow_and_the_vwap_at_each_close() -> None:
    tape = make_tape(400, start="2026-01-01 23:50:20", minutes=20)
    trades = tape.trades

    table = tape.bar_table(Frequency.MINUTE_1)

    assert list(table.columns) == list(BAR_TABLE_COLUMNS)
    bars = tape.bars(Frequency.MINUTE_1).bars
    assert table.index.equals(bars.index)
    for column in ("open", "high", "low", "close", "volume"):
        assert table[column].to_numpy() == pytest.approx(bars[column].to_numpy())
    minute = trades.loc["2026-01-01 23:55":"2026-01-01 23:55:59.999"]
    row = table.loc[pd.Timestamp("2026-01-01 23:55", tz="UTC")]
    assert row["trades"] == len(minute)
    assert row["notional"] == pytest.approx((minute["price"] * minute["quantity"]).sum())
    assert row["buy_volume"] == pytest.approx(minute["quantity"][minute["buy"]].sum())
    # The VWAP of a bar is the session's after its last trade, which started earlier.
    running = tape.vwap(Frequency.DAY_1).loc[:"2026-01-01 23:55:59.999"].iloc[-1]
    assert (row["vwap"], row["sigma"]) == (running["vwap"], running["sigma"])
    assert row["since"] == tape.start
    after = table.loc[pd.Timestamp("2026-01-02 00:03", tz="UTC")]
    session = trades.loc["2026-01-02":"2026-01-02 00:03:59.999"]
    assert after["since"] == pd.Timestamp("2026-01-02", tz="UTC")
    assert after["vwap"] == pytest.approx(np.average(session["price"], weights=session["quantity"]))


def test_a_quiet_window_still_has_its_bar_table() -> None:
    tape = _tape(_trades(seconds=(5.0, 70.0, 75.0)))

    table = tape.bar_table(Frequency.MINUTE_1, anchor=None)

    assert table["trades"].tolist() == [1, 2]
    assert table["vwap"].iloc[-1] == pytest.approx((100.0 + 202.0 + 306.0) / 6)
    assert table["buy_volume"].isna().all()  # who was the aggressor is not known


def test_an_empty_tape_has_an_empty_bar_table() -> None:
    table = _tape(_trades().iloc[0:0]).bar_table()

    assert table.empty
    assert list(table.columns) == list(BAR_TABLE_COLUMNS)


def test_the_bar_table_is_intraday_and_its_vwap_a_day_at_most() -> None:
    tape = make_tape()

    with pytest.raises(DomainError, match="intraday"):
        tape.bar_table(Frequency.DAY_1)
    with pytest.raises(DomainError, match="at most to a day"):
        tape.bar_table(Frequency.MINUTE_1, Frequency.WEEK_1)


# ── Prints and large trades ──────────────────────────────────────────


def test_a_taker_sweeping_levels_is_one_print() -> None:
    data = _trades(
        seconds=(1.0, 1.0, 1.0),
        price=[100.0, 100.5, 101.0],
        quantity=[1.0, 1.0, 2.0],
        id=[10, 11, 12],
        buy=[True, True, False],
        fills=[2, 3, 1],
    )

    prints = _tape(data).prints()

    assert list(prints.columns) == list(PRINT_COLUMNS)
    assert len(prints) == 2  # the seller at the same moment is another taker
    sweep = prints.iloc[0]
    assert (sweep["first_id"], sweep["last_id"], sweep["trades"], sweep["fills"]) == (10, 11, 2, 5)
    assert sweep["price"] == pytest.approx(100.25)
    assert (sweep["first_price"], sweep["last_price"]) == (100.0, 100.5)
    assert sweep["notional"] == pytest.approx(200.5)
    assert bool(sweep["buy"])
    assert not bool(prints.iloc[1]["buy"])


def test_prints_can_stay_one_per_trade() -> None:
    tape = make_tape(120)

    prints = tape.prints(consolidate=False)

    assert len(prints) == 120
    assert (prints["trades"] == 1).all()
    assert prints["notional"].sum() == pytest.approx(tape.notional.sum())


def test_without_the_aggressor_side_nothing_is_joined() -> None:
    tape = make_tape(90, with_side=False, with_ids=False, with_fills=False)

    prints = tape.prints()

    assert len(prints) == 90
    assert prints["buy"].isna().all()
    assert prints["first_id"].isna().all()
    assert (prints["fills"] == 1).all()


def test_consolidating_keeps_every_unit_and_every_dollar() -> None:
    tape = make_tape(300)

    joined = tape.prints()

    assert len(joined) < len(tape)
    assert joined["quantity"].sum() == pytest.approx(tape.trades["quantity"].sum())
    assert joined["notional"].sum() == pytest.approx(tape.notional.sum())
    assert joined["fills"].sum() == tape.trades["fills"].sum()


def test_large_trades_reach_the_threshold_and_say_what_they_carried() -> None:
    tape = make_tape(400)
    threshold = float(tape.prints()["notional"].quantile(0.9))

    large = tape.large_trades(threshold)

    assert isinstance(large, LargeTrades)
    assert (large.prints["notional"] >= threshold).all()
    everything = tape.prints()
    assert large.count == int((everything["notional"] >= threshold).sum())
    assert large.total_notional == pytest.approx(tape.notional.sum())
    assert large.share == pytest.approx(large.notional / large.total_notional)
    assert large.buy_notional is not None
    assert large.sell_notional is not None
    assert large.buy_notional + large.sell_notional == pytest.approx(large.notional)
    assert large.imbalance == pytest.approx(
        (large.buy_notional - large.sell_notional) / large.notional
    )
    assert large.consolidated
    assert (large.symbol, large.currency, large.min_notional) == ("TEST/USDT", "USDT", threshold)


def test_a_sweep_is_large_where_its_levels_are_not() -> None:
    data = _trades(
        seconds=(1.0, 1.0, 2.0),
        price=[100.0, 100.0, 100.0],
        quantity=[600.0, 600.0, 10.0],
        buy=[True, True, False],
    )
    tape = _tape(data)

    assert tape.large_trades(100_000).count == 1
    assert tape.large_trades(100_000, consolidate=False).count == 0


def test_without_large_prints_the_imbalance_is_undefined() -> None:
    large = make_tape(50).large_trades(1e12)

    assert large.count == 0
    assert large.notional == 0
    assert large.imbalance is not None
    assert np.isnan(large.imbalance)


def test_without_the_aggressor_side_large_trades_have_no_sides() -> None:
    large = make_tape(50, with_side=False).large_trades(1.0)

    assert large.buy_notional is None
    assert large.sell_notional is None
    assert large.imbalance is None
    assert not large.consolidated


def test_the_share_of_an_empty_tape_is_undefined() -> None:
    empty = _tape(pd.DataFrame({"price": [], "quantity": []}, index=pd.DatetimeIndex([], tz="UTC")))

    assert np.isnan(empty.large_trades(1.0).share)


@pytest.mark.parametrize("threshold", [0.0, -5.0, float("nan"), float("inf")])
def test_a_large_trade_needs_a_positive_threshold(threshold: float) -> None:
    with pytest.raises(DomainError, match="positive threshold"):
        make_tape().large_trades(threshold)


def test_a_threshold_can_be_a_percentile_of_the_prints() -> None:
    tape = make_tape(400)
    values = tape.prints()["notional"]

    largest = tape.large_trades(percentile=99)

    assert largest.percentile == 99
    assert largest.min_notional == pytest.approx(np.percentile(values, 99))
    assert largest.count == int((values >= largest.min_notional).sum())
    assert 1 <= largest.count <= len(values) // 50
    assert tape.large_trades(1.0).percentile is None


def test_a_percentile_of_an_empty_tape_finds_nothing() -> None:
    empty = _tape(pd.DataFrame({"price": [], "quantity": []}, index=pd.DatetimeIndex([], tz="UTC")))

    large = empty.large_trades(percentile=90)

    assert large.count == 0
    assert np.isnan(large.min_notional)


@pytest.mark.parametrize(
    ("min_notional", "percentile", "message"),
    [
        (None, None, "needs a threshold"),
        (10.0, 90.0, "needs a threshold"),
        (None, 0.0, "between 0 and 100"),
        (None, 100.0, "between 0 and 100"),
    ],
)
def test_exactly_one_threshold_is_given(
    min_notional: float | None, percentile: float | None, message: str
) -> None:
    with pytest.raises(DomainError, match=message):
        make_tape().large_trades(min_notional, percentile=percentile)


# ── Windows and identity ─────────────────────────────────────────────


def test_a_narrower_window_keeps_its_trades_and_its_coverage() -> None:
    tape = make_tape(300, start="2026-03-02 09:00", minutes=10)
    middle = pd.Timestamp("2026-03-02 09:05", tz="UTC")

    first = tape.between(None, middle)
    second = tape.between(middle)

    assert (first.start, first.end, second.start, second.end) == (
        tape.start,
        middle,
        middle,
        tape.end,
    )
    assert len(first) + len(second) == len(tape)
    assert first.trades.index.max() < middle <= second.trades.index.min()


def test_a_window_outside_the_coverage_is_refused() -> None:
    tape = make_tape(start="2026-03-02 09:00", minutes=10)

    with pytest.raises(DomainError, match="outside the tape's coverage"):
        tape.between(pd.Timestamp("2026-03-02 08:59", tz="UTC"))


def test_equal_tapes_compare_equal_and_hash_alike() -> None:
    first, second = make_tape(seed=1), make_tape(seed=1)

    assert first == second
    assert hash(first) == hash(second)
    assert first != make_tape(seed=2)
    assert first.__eq__(object()) is NotImplemented
