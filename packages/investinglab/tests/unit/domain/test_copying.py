"""Copying a leader: published trades as signals, and where the leader's result goes."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from investinglab.domain import (
    EXCHANGES,
    MAX_DELAY,
    USD,
    AssetClass,
    CostModel,
    DomainError,
    LeaderLog,
    LeaderSide,
    LeaderTrade,
    copy_leader,
    copy_signals,
    market_costs,
)
from investinglab.domain.time import Frequency
from support.factories import make_series

if TYPE_CHECKING:
    from investinglab.domain.series import PriceSeries

PRICES = (100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0, 107.0, 108.0, 109.0)
"""Ten Madrid sessions from Tuesday 2 January 2024; each opens at 99.5 % of its close."""


def utc(stamp: str) -> pd.Timestamp:
    return pd.Timestamp(stamp, tz="UTC")


def trade(
    side: str,
    executed: str,
    *,
    published: str | None = None,
    quantity: float = 5.0,
    price: float = 101.0,
) -> LeaderTrade:
    return LeaderTrade(
        executed_at=utc(executed),
        published_at=utc(published or executed),
        side=LeaderSide(side),
        quantity=quantity,
        price=price,
    )


def log(*trades: LeaderTrade) -> LeaderLog:
    return LeaderLog(leader="synthetic-leader", source="synthetic", trades=trades)


ROUND_TRIP = log(
    trade("buy", "2024-01-03T10:00", price=101.0),  # in the session of the 3rd
    trade("sell", "2024-01-09T12:00", price=105.0),  # in the session of the 9th
)


def series(prices: tuple[float, ...] = PRICES, *, ohlc: bool = True) -> PriceSeries:
    return make_series(prices, ohlc=ohlc)


class TestTrades:
    def test_a_trade_needs_a_time_zone(self) -> None:
        with pytest.raises(DomainError, match="time zone"):
            LeaderTrade(
                executed_at=pd.Timestamp("2024-01-03 10:00"),
                published_at=utc("2024-01-03T10:00"),
                side=LeaderSide.BUY,
                quantity=1.0,
                price=1.0,
            )

    def test_a_trade_is_not_published_before_it_happens(self) -> None:
        with pytest.raises(DomainError, match="before it happened"):
            trade("buy", "2024-01-03T10:00", published="2024-01-03T09:59")

    @pytest.mark.parametrize(("quantity", "price"), [(0.0, 1.0), (1.0, -1.0), (np.nan, 1.0)])
    def test_a_trade_has_a_positive_quantity_and_price(self, quantity: float, price: float) -> None:
        with pytest.raises(DomainError, match="finite and positive"):
            trade("buy", "2024-01-03T10:00", quantity=quantity, price=price)

    def test_the_lag_is_the_time_to_publish(self) -> None:
        late = trade("buy", "2024-01-03T10:00", published="2024-01-05T10:00")
        assert late.lag == pd.Timedelta(days=2)
        assert late.signed == 5.0
        assert trade("sell", "2024-01-03T10:00").signed == -5.0

    def test_a_log_needs_a_leader_a_source_and_trades(self) -> None:
        buy = trade("buy", "2024-01-03T10:00")
        with pytest.raises(DomainError, match="name or an address"):
            LeaderLog(" ", "synthetic", (buy,))
        with pytest.raises(DomainError, match="source"):
            LeaderLog("leader", "", (buy,))
        with pytest.raises(DomainError, match="at least one"):
            LeaderLog("leader", "synthetic", ())

    def test_a_log_keeps_the_order_traded_and_knows_the_order_published(self) -> None:
        first = trade("buy", "2024-01-03T10:00", published="2024-01-08T10:00")
        second = trade("sell", "2024-01-04T10:00", published="2024-01-05T10:00")
        both = log(second, first)
        assert both.trades == (first, second)
        assert both.published == (second, first)
        assert both.median_lag == pd.Timedelta(days=3)


class TestSignals:
    def test_a_trade_is_copied_at_the_first_open_after_it_is_published(self) -> None:
        signals = copy_signals(series(), ROUND_TRIP)
        # Bought in the session of the 3rd: copied at the open of the 4th, so the signal is
        # on the 3rd; sold on the 9th: out at the open of the 10th.
        assert signals.tolist() == [0, 1, 0, 0, 0, -1, 0, 0, 0, 0]

    def test_a_delay_moves_every_signal_that_many_bars(self) -> None:
        signals = copy_signals(series(), ROUND_TRIP, delay=2)
        assert signals.tolist() == [0, 0, 0, 1, 0, 0, 0, -1, 0, 0]

    def test_a_daily_bar_opens_no_earlier_than_its_local_midnight(self) -> None:
        # 23:30 UTC on the 3rd is already the 4th in Madrid: its session may not have opened,
        # so the trade is copied at the open of the 5th (its signal is on the 4th), never at
        # an open before it was known.
        night = log(trade("buy", "2024-01-03T23:30"))
        assert copy_signals(series(), night).tolist()[:4] == [0, 0, 1, 0]

    def test_an_intraday_bar_opens_at_its_label(self) -> None:
        index = pd.date_range("2024-01-03T09:00", periods=6, freq="h", tz="UTC")
        hourly = make_series(PRICES[:6], index=index, frequency=Frequency.HOUR_1, ohlc=True)
        signals = copy_signals(hourly, log(trade("buy", "2024-01-03T10:30")))
        assert signals.tolist() == [0, 1, 0, 0, 0, 0]  # filled at 11:00

    def test_a_partial_sale_is_not_copied_and_a_full_one_is(self) -> None:
        trades = log(
            trade("buy", "2024-01-03T10:00", quantity=4.0),
            trade("sell", "2024-01-05T10:00", quantity=1.0),
            trade("sell", "2024-01-09T10:00", quantity=3.0),
        )
        assert copy_signals(series(), trades).tolist() == [0, 1, 0, 0, 0, -1, 0, 0, 0, 0]

    def test_a_purchase_and_its_sale_in_one_bar_are_not_copied(self) -> None:
        quick = log(trade("buy", "2024-01-03T10:00"), trade("sell", "2024-01-03T11:00"))
        assert copy_signals(series(), quick).tolist()[1] == -1  # flat again: nothing to hold

    def test_coarser_bars_than_daily_cannot_be_copied(self) -> None:
        weekly = make_series(
            PRICES,
            index=pd.date_range("2024-01-05", periods=10, freq="W-FRI"),
            frequency=Frequency.WEEK_1,
        )
        with pytest.raises(DomainError, match="daily or intraday"):
            copy_signals(weekly, ROUND_TRIP)

    @pytest.mark.parametrize("delay", [-1, MAX_DELAY + 1])
    def test_a_delay_is_in_range(self, delay: int) -> None:
        with pytest.raises(DomainError, match="delay"):
            copy_signals(series(), ROUND_TRIP, delay=delay)

    @settings(max_examples=60, deadline=None)
    @given(
        st.lists(
            st.tuples(
                st.integers(min_value=0, max_value=14 * 24 * 60),  # minutes after the start
                st.integers(min_value=0, max_value=3 * 24 * 60),  # minutes to publish
                st.booleans(),
            ),
            min_size=1,
            max_size=12,
        ),
        st.integers(min_value=0, max_value=3),
    )
    def test_nothing_is_copied_before_it_is_published(
        self, raw: list[tuple[int, int, bool]], delay: int
    ) -> None:
        start = utc("2024-01-02T00:00")
        trades = log(
            *(
                LeaderTrade(
                    executed_at=start + pd.Timedelta(minutes=minutes),
                    published_at=start + pd.Timedelta(minutes=minutes + lag),
                    side=LeaderSide.BUY if buys else LeaderSide.SELL,
                    quantity=1.0,
                    price=100.0,
                )
                for minutes, lag, buys in raw
            )
        )
        bars = series()
        signals = copy_signals(bars, trades, delay=delay).to_numpy()
        opens = pd.DatetimeIndex(bars.bars.index).tz_localize("Europe/Madrid").tz_convert("UTC")
        published = [t.published_at for t in trades.trades]
        for bar in (int(at) for at in np.flatnonzero(signals)):
            fill = opens[bar + 1]  # where the engine fills the signal of ``bar``
            assert any(p <= fill for p in published)
            # and it is the bar ``delay`` after the first one each such trade could fill at
            assert any(opens.searchsorted(p, side="left") + delay == bar + 1 for p in published)


class TestCopy:
    def test_the_leader_earns_at_their_prices_and_the_copy_at_the_opens(self) -> None:
        result = copy_leader(series(), ROUND_TRIP, delays=1)
        assert result.leader_return == pytest.approx(105.0 / 101.0 - 1.0)
        assert result.leader_trips == 1
        # in at the open of the 4th (102 x 0.995), out at the open of the 10th (106 x 0.995)
        assert result.frictionless.total_return == pytest.approx(106.0 / 102.0 - 1.0)
        assert result.copy_return == pytest.approx(106.0 / 102.0 - 1.0)
        assert result.delays[1].result.total_return == pytest.approx(107.0 / 103.0 - 1.0)
        assert [d.delay for d in result.delays] == [0, 1]

    def test_the_gap_is_the_bars_plus_the_costs_plus_the_delay(self) -> None:
        costs = CostModel(commission_bps=10.0, slippage_bps=5.0)
        result = copy_leader(series(), ROUND_TRIP, delays=3, costs=costs)
        assert result.costs_cost > 0
        assert result.bars_cost is not None
        for delay in range(4):
            gap = result.leader_return - result.delays[delay].result.total_return  # type: ignore[operator]
            assert gap == pytest.approx(
                result.bars_cost + result.costs_cost + result.delay_cost(delay)
            )
        with pytest.raises(DomainError, match="delay of 4"):
            result.delay_cost(4)

    def test_a_trip_still_open_is_valued_at_the_last_close(self) -> None:
        result = copy_leader(series(), log(trade("buy", "2024-01-03T10:00", price=101.0)))
        assert result.leader_return == pytest.approx(109.0 / 101.0 - 1.0)
        assert result.leader_trips == 0

    def test_a_sale_of_a_position_from_before_the_log_is_counted(self) -> None:
        result = copy_leader(series(), log(trade("sell", "2024-01-03T10:00")))
        assert result.unmatched_sales == 1
        assert result.leader_return is None
        assert result.bars_cost is None
        assert result.copy_return == 0.0

    def test_a_sale_of_more_than_held_closes_what_there_is(self) -> None:
        trades = log(
            trade("buy", "2024-01-03T10:00", quantity=2.0, price=101.0),
            trade("sell", "2024-01-09T10:00", quantity=5.0, price=105.0),
        )
        result = copy_leader(series(), trades)
        assert result.unmatched_sales == 1
        assert result.leader_return == pytest.approx(105.0 / 101.0 - 1.0)

    def test_trades_outside_the_bars_are_left_out_and_counted(self) -> None:
        trades = log(
            trade("buy", "2023-12-20T10:00"),
            *ROUND_TRIP.trades,
            trade("buy", "2024-02-01T10:00"),
        )
        result = copy_leader(series(), trades)
        assert result.outside == 2
        assert result.log.trades == ROUND_TRIP.trades

    def test_a_trade_with_no_bar_left_to_copy_it_at_is_counted(self) -> None:
        late = log(trade("buy", "2024-01-03T10:00"), trade("sell", "2024-01-15T10:00"))
        result = copy_leader(series(), late)
        assert result.uncopied == 1  # sold in the last session: no open after it
        assert result.copy_return == pytest.approx(109.0 / (102.0 * 0.995) - 1.0)

    def test_prices_outside_their_bar_are_reported_not_removed(self) -> None:
        wrong = log(trade("buy", "2024-01-03T10:00", price=1.01), ROUND_TRIP.trades[1])
        result = copy_leader(series(), wrong)
        assert result.off_range == 1
        assert result.leader_return == pytest.approx(105.0 / 1.01 - 1.0)
        assert copy_leader(series(ohlc=False), ROUND_TRIP).off_range is None
        assert copy_leader(series(), ROUND_TRIP).off_range == 0

    def test_a_log_with_nothing_in_the_period_is_an_error(self) -> None:
        with pytest.raises(DomainError, match="None of synthetic-leader's 1 trades"):
            copy_leader(series(), log(trade("buy", "2025-01-03T10:00")))

    @pytest.mark.parametrize("delays", [-1, MAX_DELAY + 1])
    def test_the_delays_are_in_range(self, delays: int) -> None:
        with pytest.raises(DomainError, match="delays"):
            copy_leader(series(), ROUND_TRIP, delays=delays)


def test_a_markets_costs_come_with_the_copy_and_a_perpetual_needs_its_funding() -> None:
    bars = series()
    taxed = copy_leader(bars, ROUND_TRIP, delays=0, costs=market_costs(bars))
    copy = taxed.delays[0].result
    assert copy.market is not None
    assert copy.market.profile.key == "XMAD"
    assert copy.costs.tax > 0  # the purchase paid the Spanish tax
    assert taxed.frictionless.market is None  # without costs: the bars alone

    coin = make_series(
        PRICES,
        symbol="BTC/USDT",
        index=pd.date_range("2026-10-01", periods=10, freq="D"),
        currency=USD,
        asset_class=AssetClass.CRYPTO,
        exchange=EXCHANGES["CRYPTO"],
        ohlc=True,
    )
    swap = log(trade("buy", "2026-10-02T10:00"), trade("sell", "2026-10-06T10:00", price=105.0))
    with pytest.raises(DomainError, match="is a perpetual: give its funding"):
        copy_leader(coin, swap, costs=market_costs(coin, "binance-usdm"))
