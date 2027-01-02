"""The tape: every trade a venue printed for one instrument in a window of time.

Bars summarise trades; the tape is the trades themselves. From it come the measures a bar
cannot give (ADR-0073):

* **bars built from trades**: candles and their flow at any intraday frequency, with only
  the bars the window covers entirely, never a partial one;
* **the session VWAP**: the average price paid since the session opened, weighted by size,
  with the volume-weighted dispersion of prices around it (its bands);
* **large trades**: the prints whose value reaches a threshold (the "whales"), with how much
  of the window's value they carried and on which side.

A tape carries its *coverage*, the window ``[start, end)`` in which it holds every trade the
venue printed: an empty tape over a quiet minute says that nothing traded, which is a fact,
while a bar or a VWAP that needs trades from before ``start`` is not built from half of them.
"""

from __future__ import annotations

from dataclasses import InitVar, dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Final

import numpy as np
import pandas as pd

from investinglab.analytics.vwap import anchored_vwap
from investinglab.domain.errors import DomainError, InvalidSeriesError
from investinglab.domain.flow import FlowField, FlowSeries
from investinglab.domain.series import TIME_INDEX_NAME, PriceField, PriceSeries
from investinglab.domain.time import Frequency

if TYPE_CHECKING:
    from investinglab.domain.instruments import Instrument
    from investinglab.domain.series import DataSource

__all__ = ["BAR_TABLE_COLUMNS", "LargeTrades", "TradeField", "TradeTape"]


class TradeField(StrEnum):
    """Columns of a :class:`TradeTape`."""

    ID = "id"
    """The venue's identifier of the trade, increasing in the order trades happened."""
    PRICE = "price"
    """Price of the trade, in the currency the instrument is quoted in."""
    QUANTITY = "quantity"
    """Units of the instrument traded."""
    BUY = "buy"
    """Whether the aggressor (the taker) bought; ``False`` when it sold."""
    FILLS = "fills"
    """Fills the venue aggregated into this trade (one taker order, one price, one moment)."""


_COLUMNS: Final = tuple(TradeField)
_REQUIRED: Final = (TradeField.PRICE, TradeField.QUANTITY)

PRINT_COLUMNS: Final = (
    "first_id",
    "last_id",
    "buy",
    "price",
    "first_price",
    "last_price",
    "quantity",
    "notional",
    "trades",
    "fills",
)
"""Columns of :meth:`TradeTape.prints`."""

VWAP_COLUMNS: Final = ("vwap", "sigma", "volume", "since")
"""Columns of :meth:`TradeTape.vwap`."""

BAR_TABLE_COLUMNS: Final = (
    "open",
    "high",
    "low",
    "close",
    "volume",
    "notional",
    "trades",
    "buy_volume",
    "vwap",
    "sigma",
    "since",
)
"""Columns of :meth:`TradeTape.bar_table`."""


def _aware(moment: pd.Timestamp | str, name: str) -> pd.Timestamp:
    stamp = pd.Timestamp(moment)
    if stamp.tzinfo is None:
        raise DomainError(f"The {name} of a tape must be timezone-aware, got {stamp}")
    return stamp.tz_convert("UTC").as_unit("ns")


def _trade_times(
    index: pd.Index, start: pd.Timestamp, end: pd.Timestamp, problems: list[str]
) -> pd.DatetimeIndex:
    if not isinstance(index, pd.DatetimeIndex):
        problems.append(f"index must be a DatetimeIndex, got {type(index).__name__}")
        return pd.DatetimeIndex([], tz="UTC")
    if index.tz is None:
        problems.append("trade times need a timezone-aware index (it is normalised to UTC)")
        return index
    times = index.tz_convert("UTC").as_unit("ns")
    if not times.is_monotonic_increasing:
        problems.append("trades must be in time order")
    outside = (times < start) | (times >= end)
    if outside.any():
        problems.append(f"{int(outside.sum())} trades fall outside the coverage [{start}, {end})")
    return times


def _sizes(data: pd.DataFrame, problems: list[str]) -> dict[str, pd.Series]:
    """Price and quantity: numbers, finite and positive."""
    columns: dict[str, pd.Series] = {}
    for column in _REQUIRED:
        if column not in data.columns:
            problems.append(f"a {column.value!r} column is required")
            continue
        values = data[column]
        if not pd.api.types.is_numeric_dtype(values) or pd.api.types.is_bool_dtype(values):
            problems.append(f"column {column.value!r} must be numeric, got {values.dtype}")
            continue
        values = values.astype("float64")
        bad = ~np.isfinite(values) | (values <= 0)
        if bad.any():
            problems.append(
                f"{column.value!r} has {int(bad.sum())} missing, non-finite or non-positive "
                "values; a trade has a price and a size"
            )
        columns[column.value] = values
    return columns


def _labels(data: pd.DataFrame, problems: list[str]) -> dict[str, pd.Series]:
    """Aggressor side, ids and fills: a boolean and two integer columns, all optional."""
    columns: dict[str, pd.Series] = {}
    if TradeField.BUY in data.columns:
        side = data[TradeField.BUY]
        if pd.api.types.is_bool_dtype(side):
            columns[TradeField.BUY.value] = side.astype(bool)
        else:
            problems.append(f"column 'buy' must be boolean, got {side.dtype}")
    for column in (TradeField.ID, TradeField.FILLS):
        if column not in data.columns:
            continue
        values = data[column]
        if pd.api.types.is_integer_dtype(values) and not pd.api.types.is_bool_dtype(values):
            columns[column.value] = values.astype("int64")
        else:
            problems.append(f"column {column.value!r} must be integer, got {values.dtype}")
    ids = columns.get(TradeField.ID.value)
    if ids is not None and not (ids.is_monotonic_increasing and ids.is_unique):
        problems.append("trade ids must be unique and increase in the order of the trades")
    fills = columns.get(TradeField.FILLS.value)
    if fills is not None and (fills < 1).any():
        problems.append("a trade aggregates at least one fill")
    return columns


def _validated_trades(
    data: object, start: pd.Timestamp, end: pd.Timestamp, subject: str
) -> pd.DataFrame:
    if not isinstance(data, pd.DataFrame):
        kind = type(data).__name__
        raise InvalidSeriesError(subject, [f"trades must be a DataFrame, got {kind}"])
    problems: list[str] = []
    times = _trade_times(data.index, start, end, problems)
    allowed = {column.value for column in _COLUMNS}
    unknown = [str(column) for column in data.columns if column not in allowed]
    if unknown:
        problems.append(f"unknown columns {unknown}; allowed: {sorted(allowed)}")
    columns = _sizes(data, problems) | _labels(data, problems)
    if problems:
        raise InvalidSeriesError(subject, problems)
    ordered = [column.value for column in _COLUMNS if column.value in columns]
    trades = pd.DataFrame({name: columns[name].to_numpy() for name in ordered})
    trades.index = times.rename(TIME_INDEX_NAME)
    return trades


@dataclass(frozen=True, slots=True, eq=False)
class LargeTrades:
    """The prints of a tape whose value reached a threshold, and what they amounted to.

    Attributes:
        symbol: Instrument traded.
        currency: Currency of every value (the one the instrument is quoted in).
        min_notional: The threshold: a print is large when ``price x quantity`` reaches it
            (NaN when it is a percentile of a tape without prints).
        consolidated: Whether consecutive trades of one taker were joined first
            (:meth:`TradeTape.prints`).
        prints: The large prints, in time order, with the columns of
            :data:`PRINT_COLUMNS`.
        total_notional: Value of every trade of the tape.
        buy_notional: Value of the large prints whose aggressor bought; ``None`` when the
            venue does not say who was the aggressor.
        sell_notional: Value of the large prints whose aggressor sold; ``None`` likewise.
        percentile: The percentile of the prints' values the threshold is, when it was
            asked as one; ``None`` for a threshold in money.
    """

    symbol: str
    currency: str
    min_notional: float
    consolidated: bool
    prints: pd.DataFrame
    total_notional: float
    buy_notional: float | None
    sell_notional: float | None
    percentile: float | None = None

    @property
    def count(self) -> int:
        """Number of large prints."""
        return len(self.prints)

    @property
    def notional(self) -> float:
        """Value of the large prints together."""
        return float(self.prints["notional"].sum())

    @property
    def share(self) -> float:
        """Share of the tape's value the large prints carried (NaN for an empty tape)."""
        return self.notional / self.total_notional if self.total_notional > 0 else float("nan")

    @property
    def imbalance(self) -> float | None:
        """``(buy - sell) / (buy + sell)`` of the large prints' value, in ``[-1, 1]``.

        ``None`` without the aggressor side, NaN without large prints.
        """
        if self.buy_notional is None or self.sell_notional is None:
            return None
        both = self.buy_notional + self.sell_notional
        return (self.buy_notional - self.sell_notional) / both if both > 0 else float("nan")


@dataclass(frozen=True, slots=True, eq=False)
class TradeTape:
    """Every trade of one instrument printed in ``[start, end)``, validated and immutable.

    Args:
        instrument: The instrument traded.
        source: Provenance (provider and download timestamp).
        start: Start of the coverage (inclusive, timezone-aware).
        end: End of the coverage (exclusive, timezone-aware).
        data: One row per trade indexed by its time, with ``price`` and ``quantity`` and
            any of ``id``, ``buy`` and ``fills``. Several trades may share a time.

    Raises:
        DomainError: If the coverage is not a timezone-aware, non-empty window.
        InvalidSeriesError: Listing every problem found. Prices and sizes are finite and
            positive, trades are in time order and inside the coverage, and ids increase.
    """

    instrument: Instrument
    source: DataSource
    start: pd.Timestamp
    end: pd.Timestamp
    data: InitVar[pd.DataFrame]
    _trades: pd.DataFrame = field(init=False, repr=False)

    __match_args__ = ("instrument", "source", "start", "end")

    def __post_init__(self, data: pd.DataFrame) -> None:
        start, end = _aware(self.start, "start"), _aware(self.end, "end")
        if start >= end:
            raise DomainError(f"A tape covers a window: start {start} is not before end {end}")
        object.__setattr__(self, "start", start)
        object.__setattr__(self, "end", end)
        object.__setattr__(
            self, "_trades", _validated_trades(data, start, end, self.instrument.symbol)
        )

    # ── What it holds ────────────────────────────────────────────────

    @property
    def symbol(self) -> str:
        """Instrument symbol."""
        return self.instrument.symbol

    @property
    def currency(self) -> str:
        """Currency of prices and values."""
        return str(self.instrument.currency)

    @property
    def trades(self) -> pd.DataFrame:
        """A copy of the trades, columns in canonical order."""
        return self._trades.copy()

    def __len__(self) -> int:
        return len(self._trades)

    @property
    def has_aggressor_side(self) -> bool:
        """Whether the venue reported who was the aggressor of each trade."""
        return TradeField.BUY in self._trades.columns

    @property
    def notional(self) -> pd.Series:
        """Value of each trade, ``price x quantity``, in the quote currency."""
        trades = self._trades
        return (trades[TradeField.PRICE] * trades[TradeField.QUANTITY]).rename("notional")

    def between(
        self, start: pd.Timestamp | str | None = None, end: pd.Timestamp | str | None = None
    ) -> TradeTape:
        """The tape of a narrower window ``[start, end)`` inside this one's coverage.

        Raises:
            DomainError: If the window reaches outside the coverage or is empty.
        """
        first = self.start if start is None else _aware(start, "start")
        last = self.end if end is None else _aware(end, "end")
        if first < self.start or last > self.end:
            raise DomainError(
                f"{self.symbol}: [{first}, {last}) reaches outside the tape's coverage "
                f"[{self.start}, {self.end})"
            )
        index = self._trades.index
        kept = self._trades[(index >= first) & (index < last)]
        return TradeTape(self.instrument, self.source, first, last, kept)

    # ── Bars ─────────────────────────────────────────────────────────

    def _whole(self, frequency: Frequency) -> tuple[np.ndarray, pd.DatetimeIndex]:
        """Which trades fall in a bar the coverage holds entirely, and each trade's bar."""
        target = Frequency(frequency)
        if not target.is_intraday:
            raise DomainError(
                f"Bars are built from trades at intraday frequencies, not {target.value!r}"
            )
        length = pd.Timedelta(minutes=target.minutes or 0)
        opens = pd.DatetimeIndex(self._trades.index).floor(length)
        whole = np.asarray((opens >= self.start) & (opens + length <= self.end), dtype=bool)
        return whole, opens

    def _binned(self, frequency: Frequency) -> tuple[pd.DataFrame, pd.DatetimeIndex]:
        """Trades of the bars the coverage holds entirely, and the open time of each."""
        whole, opens = self._whole(frequency)
        return self._trades[whole], opens[whole]

    def bars(self, frequency: Frequency | str = Frequency.MINUTE_1) -> PriceSeries:
        """Candles built from the trades: open, high, low, close and volume of each bar.

        A bar is labelled with its open time in UTC. Only the bars the coverage holds from
        open to close are built; a bar without trades has no price and is absent.

        Raises:
            DomainError: If ``frequency`` is not intraday.
            InvalidSeriesError: If fewer than three bars can be built.
        """
        trades, opens = self._binned(Frequency(frequency))
        grouped = trades.groupby(opens, sort=True)
        price = grouped[TradeField.PRICE.value]
        candles = pd.DataFrame(
            {
                PriceField.OPEN.value: price.first(),
                PriceField.HIGH.value: price.max(),
                PriceField.LOW.value: price.min(),
                PriceField.CLOSE.value: price.last(),
                PriceField.VOLUME.value: grouped[TradeField.QUANTITY.value].sum(),
            }
        )
        candles.index = pd.DatetimeIndex(candles.index).rename(TIME_INDEX_NAME)
        return PriceSeries(self.instrument, Frequency(frequency), self.source, candles)

    def flow(self, frequency: Frequency | str = Frequency.MINUTE_1) -> FlowSeries:
        """The flow of the same bars :meth:`bars` builds.

        ``trades`` counts fills when the venue reports them (as its bars do), else trades;
        the aggressor's buying is there when the venue says who the aggressor was.

        Raises:
            DomainError: If ``frequency`` is not intraday.
            InvalidSeriesError: If fewer than three bars can be built.
        """
        trades, opens = self._binned(Frequency(frequency))
        quantity = trades[TradeField.QUANTITY].to_numpy()
        value = trades[TradeField.PRICE].to_numpy() * quantity
        columns: dict[str, np.ndarray] = {
            FlowField.VOLUME.value: quantity,
            FlowField.QUOTE_VOLUME.value: value,
            FlowField.TRADES.value: (
                trades[TradeField.FILLS].to_numpy(dtype="float64")
                if TradeField.FILLS in trades.columns
                else np.ones(len(trades))
            ),
        }
        if self.has_aggressor_side:
            bought = trades[TradeField.BUY].to_numpy(dtype=bool)
            columns[FlowField.BUY_VOLUME.value] = np.where(bought, quantity, 0.0)
            columns[FlowField.BUY_QUOTE_VOLUME.value] = np.where(bought, value, 0.0)
        frame = pd.DataFrame(columns, index=opens).groupby(level=0, sort=True).sum()
        frame.index = pd.DatetimeIndex(frame.index).rename(TIME_INDEX_NAME)
        return FlowSeries(self.instrument, Frequency(frequency), self.source, frame)

    def bar_table(
        self,
        frequency: Frequency | str = Frequency.MINUTE_1,
        anchor: Frequency | str | None = Frequency.DAY_1,
    ) -> pd.DataFrame:
        """The bars of :meth:`bars` with their flow and the session VWAP at each close.

        It is a table, not a price series: a quiet window that covers fewer than the three
        bars :meth:`bars` needs still has one, with a row per bar that traded. The VWAP of
        a bar is the session's after the bar's last trade (:meth:`vwap`), so it may have
        started before the bar, in an earlier bar of the same session.

        Returns:
            One row per bar, by its open time in UTC, with the columns of
            :data:`BAR_TABLE_COLUMNS`: ``trades`` counts the tape's trades (not their
            fills); ``buy_volume`` is NaN without the aggressor side.

        Raises:
            DomainError: If ``frequency`` is not intraday or ``anchor`` is coarser than a day.
        """
        running = self.vwap(anchor)
        whole, opens = self._whole(Frequency(frequency))
        trades = self._trades[whole]
        price = trades[TradeField.PRICE].to_numpy()
        quantity = trades[TradeField.QUANTITY].to_numpy()
        bought = (
            np.where(trades[TradeField.BUY].to_numpy(dtype=bool), quantity, 0.0)
            if self.has_aggressor_side
            else np.full(len(trades), np.nan)
        )
        frame = pd.DataFrame(
            {
                "price": price,
                "quantity": quantity,
                "notional": price * quantity,
                "bought": bought,
                "vwap": running["vwap"].to_numpy()[whole],
                "sigma": running["sigma"].to_numpy()[whole],
                "since": running["since"].to_numpy()[whole],
            },
            index=opens[whole],
        )
        grouped = frame.groupby(level=0, sort=True)
        last = frame[~frame.index.duplicated(keep="last")]
        table = pd.DataFrame(
            {
                "open": grouped["price"].first(),
                "high": grouped["price"].max(),
                "low": grouped["price"].min(),
                "close": grouped["price"].last(),
                "volume": grouped["quantity"].sum(),
                "notional": grouped["notional"].sum(),
                "trades": grouped["price"].size().astype("int64"),
                "buy_volume": grouped["bought"].sum(min_count=1),
                "vwap": last["vwap"],
                "sigma": last["sigma"],
                "since": pd.Series(pd.DatetimeIndex(last["since"], tz="UTC"), index=last.index),
            }
        )
        table.index = pd.DatetimeIndex(table.index).rename(TIME_INDEX_NAME)
        return table[list(BAR_TABLE_COLUMNS)]

    # ── Session VWAP ─────────────────────────────────────────────────

    def vwap(self, anchor: Frequency | str | None = Frequency.DAY_1) -> pd.DataFrame:
        """The running VWAP at each trade, restarted at every session, and its dispersion.

        Args:
            anchor: Length of the session: a day (in the market's timezone; UTC for markets
                that never close) or an intraday period; ``None`` anchors at the start of
                the tape.

        Returns:
            One row per trade with ``vwap``, ``sigma`` (the volume-weighted standard
            deviation of prices around it; the bands are ``vwap ± k sigma``), ``volume``
            (units traded in the session so far) and ``since`` (the moment the running sums
            started). ``since`` is the session's open when the tape covers it, and the start
            of the tape otherwise: then the figure is the VWAP since the tape started, not
            the session's.

        Raises:
            DomainError: If ``anchor`` is coarser than a day.
        """
        trades = self._trades
        since = self._sessions(pd.DatetimeIndex(trades.index), anchor)
        running = anchored_vwap(
            trades[TradeField.PRICE].to_numpy(),
            trades[TradeField.QUANTITY].to_numpy(),
            since.asi8,
        )
        return pd.DataFrame(
            {
                "vwap": running.vwap,
                "sigma": running.sigma,
                "volume": running.volume,
                "since": since,
            },
            index=trades.index,
        )

    def _sessions(
        self, times: pd.DatetimeIndex, anchor: Frequency | str | None
    ) -> pd.DatetimeIndex:
        if anchor is None:
            return pd.DatetimeIndex(pd.to_datetime(np.full(len(times), self.start.value), utc=True))
        period = Frequency(anchor)
        if period.is_intraday:
            opens = times.floor(pd.Timedelta(minutes=period.minutes or 0))
        elif period is Frequency.DAY_1:
            local = times.tz_convert(self.instrument.timezone)
            opens = local.normalize().tz_convert("UTC")
        else:
            raise DomainError(f"A VWAP is anchored at most to a day, not to {period.value!r}")
        return pd.DatetimeIndex(pd.to_datetime(np.maximum(opens.asi8, self.start.value), utc=True))

    # ── Prints and large trades ──────────────────────────────────────

    def prints(self, *, consolidate: bool = True) -> pd.DataFrame:
        """The tape as prints, joining the consecutive trades of one taker when asked.

        A taker order that sweeps several price levels prints one trade per level, all at
        the same moment and on the same side. With ``consolidate`` the consecutive trades
        that share their time and their aggressor side become one print, whose ``price`` is
        their VWAP. Two takers on the same side in the same millisecond would be joined too:
        it is an approximation, and the venue does not say more. Without the aggressor side
        nothing is joined.

        Returns:
            One row per print indexed by its time, with the columns of
            :data:`PRINT_COLUMNS` (``first_id``/``last_id`` and ``buy`` are missing values
            when the venue does not report them; ``trades`` counts the trades joined and
            ``fills`` their fills, or the trades when fills are not reported).
        """
        trades = self._trades
        times = pd.DatetimeIndex(trades.index).asi8
        quantity = trades[TradeField.QUANTITY].to_numpy()
        price = trades[TradeField.PRICE].to_numpy()
        side = trades[TradeField.BUY].to_numpy() if self.has_aggressor_side else None
        if consolidate and side is not None and len(trades) > 0:
            starts = np.concatenate(([True], (times[1:] != times[:-1]) | (side[1:] != side[:-1])))
        else:
            starts = np.ones(len(trades), dtype=bool)
        group = np.cumsum(starts) - 1
        ids = (
            trades[TradeField.ID].to_numpy()
            if TradeField.ID in trades.columns
            else np.full(len(trades), -1, dtype="int64")
        )
        fills = (
            trades[TradeField.FILLS].to_numpy()
            if TradeField.FILLS in trades.columns
            else np.ones(len(trades), dtype="int64")
        )
        frame = pd.DataFrame(
            {
                "group": group,
                "id": ids,
                "price": price,
                "quantity": quantity,
                "notional": price * quantity,
                "fills": fills,
            }
        )
        grouped = frame.groupby("group", sort=True)
        quantities = grouped["quantity"].sum().to_numpy()
        notionals = grouped["notional"].sum().to_numpy()
        counts = grouped["id"].size().to_numpy()
        first_prices = grouped["price"].first().to_numpy()
        # A print of one trade has that trade's price, not its value divided back by its size.
        prices = np.where(
            counts == 1, first_prices, notionals / np.where(counts == 1, 1.0, quantities)
        )
        has_ids = TradeField.ID in trades.columns
        prints = pd.DataFrame(
            {
                "first_id": grouped["id"].first().to_numpy() if has_ids else pd.NA,
                "last_id": grouped["id"].last().to_numpy() if has_ids else pd.NA,
                "buy": side[starts] if side is not None else pd.NA,
                "price": prices,
                "first_price": first_prices,
                "last_price": grouped["price"].last().to_numpy(),
                "quantity": quantities,
                "notional": notionals,
                "trades": counts,
                "fills": grouped["fills"].sum().to_numpy(),
            },
            index=pd.DatetimeIndex(trades.index[starts]).rename(TIME_INDEX_NAME),
        )
        if has_ids:
            prints = prints.astype({"first_id": "int64", "last_id": "int64"})
        if side is not None:
            prints = prints.astype({"buy": bool})
        return prints[list(PRINT_COLUMNS)]

    def large_trades(
        self,
        min_notional: float | None = None,
        *,
        percentile: float | None = None,
        consolidate: bool = True,
    ) -> LargeTrades:
        """The prints whose value reaches a threshold, and what they amounted to.

        Args:
            min_notional: Threshold in the quote currency (100,000 is the usual "whale" of a
                pair quoted in dollars; a pair quoted in another asset needs its own).
            percentile: Or the threshold as a percentile of the prints' values in this tape
                (99 keeps the largest 1 %): it needs no currency, but it is relative to the
                window, so a quiet window has its own large prints.
            consolidate: Join the consecutive trades of one taker first (:meth:`prints`),
                so that a large order sweeping several levels counts as one large print.

        Raises:
            DomainError: If not exactly one threshold is given, ``min_notional`` is not
                finite and positive, or ``percentile`` is outside ``(0, 100)``.
        """
        if (min_notional is None) == (percentile is None):
            raise DomainError("A large trade needs a threshold: min_notional or a percentile")
        prints = self.prints(consolidate=consolidate)
        values = prints["notional"].to_numpy()
        if percentile is not None:
            if not 0 < percentile < 100:  # noqa: PLR2004 - a percentile
                raise DomainError(f"A percentile is between 0 and 100, got {percentile}")
            threshold = float(np.percentile(values, percentile)) if len(values) else float("nan")
        else:
            threshold = float(min_notional or 0.0)
            if not np.isfinite(threshold) or threshold <= 0:
                raise DomainError(f"A large trade needs a positive threshold, got {min_notional}")
        large = prints[values >= threshold]
        buy = sell = None
        if self.has_aggressor_side:
            bought = large["buy"].to_numpy(dtype=bool)
            buy = float(large["notional"][bought].sum())
            sell = float(large["notional"][~bought].sum())
        return LargeTrades(
            symbol=self.symbol,
            currency=self.currency,
            min_notional=threshold,
            consolidated=consolidate and self.has_aggressor_side,
            prints=large.copy(),
            total_notional=float(values.sum()),
            buy_notional=buy,
            sell_notional=sell,
            percentile=None if percentile is None else float(percentile),
        )

    # ── Identity ─────────────────────────────────────────────────────

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, TradeTape):
            return NotImplemented
        return (
            self.instrument == other.instrument
            and self.source == other.source
            and (self.start, self.end) == (other.start, other.end)
            and self._trades.equals(other._trades)
        )

    def __hash__(self) -> int:
        return hash((self.instrument, self.source, self.start, self.end, len(self)))

    def __repr__(self) -> str:
        return (
            f"TradeTape({self.symbol}, {self.start.isoformat()} → {self.end.isoformat()}, "
            f"n={len(self)}, source={self.source.provider})"
        )
