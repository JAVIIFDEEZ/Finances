"""What happened first after each entry: López de Prado's triple barrier (ADR-0065).

CryptoWorld's ``labeling``, checked against its own output. A fixed exit rule ("sell when the
RSI crosses 70") answers the wrong question. What an entry needs to be judged by is **what
came first**: the target, the stop, or the end of the time allowed with neither.

* :func:`realized_volatility`: the spread of the returns **before** each bar, which sets how
  far its barriers are. A 3 % target means very different things in a calm market and in a
  storm, and measuring it with the volatility that came later would be reading the future.
* :func:`triple_barrier`: for each entry, the target and the stop at multiples of that
  volatility, the vertical barrier ``horizon`` bars later, and which of the three was touched
  first. If one bar touches both the stop and the target, the stop is taken: nobody can tell
  which came first inside a bar, and assuming the favourable one is exactly the optimism that
  makes a backtest promise what execution does not deliver. Stops and targets fill at their
  own price, as in the backtest engine (ADR-0049).
* :func:`meta_labels`: the target of a meta-model. A primary model (a strategy's signal)
  already chose the direction; the meta-model learns **when it is right**, and its
  probability sizes the bet. Each label weighs by its average uniqueness
  (:func:`average_uniqueness`): labels that overlap share the same returns and are not
  independent observations.
* :func:`bet_size`: from that probability to a fraction of the capital, nothing below a
  floor of conviction.

Four differences from CryptoWorld, on purpose:

* **No volatility before there is a window of it.** CryptoWorld fills the first bars with the
  first volatility it can measure, which is measured on returns after them, and counts a
  return of zero before the first close. Here the bars without ``vol_window`` returns before
  them have none, and an entry there is not labelled: it is counted as warming up.
* **An entry whose horizon runs past the end of the data** without touching a barrier is
  unresolved, not a timeout: what its missing bars would have done is not known. CryptoWorld
  labels it a timeout at the last close.
* **A short's target is below and its stop above**, each at its own multiple. CryptoWorld
  labels every entry as a long and only flips the sign of the result, which swaps the target
  and the stop of a short when their multiples differ, and takes a short's target when a bar
  touches both barriers.
* **A meta-label can be asked to beat a hurdle** (the costs of the round trip), not just
  zero: a trade that gains less than it pays is not a success.

Pure functions on NumPy arrays and positions instead of dates; the bars are the market's
sessions, so a horizon of ten is ten sessions.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import IntEnum
from typing import TYPE_CHECKING, Final

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

if TYPE_CHECKING:
    from numpy.typing import ArrayLike, NDArray

__all__ = [
    "BET_FLOOR",
    "BarrierLabels",
    "Barriers",
    "MetaLabels",
    "Outcome",
    "average_uniqueness",
    "bet_size",
    "meta_labels",
    "realized_volatility",
    "triple_barrier",
]

BET_FLOOR: Final = 0.5
"""Probability of being right at or below which a meta-model's conviction sizes nothing."""


@dataclass(frozen=True, slots=True)
class Barriers:
    """Where the three barriers are (CryptoWorld's ``BarrierConfig``, with its defaults).

    Attributes:
        profit_mult: Volatilities from the entry to the target.
        stop_mult: Volatilities from the entry to the stop.
        horizon: Bars after the entry to the vertical barrier.
        vol_window: Returns the volatility is measured on, all of them before the entry.

    Raises:
        ValueError: A multiple that is not positive and finite, a horizon below one bar or a
            window below two returns.
    """

    profit_mult: float = 2.0
    stop_mult: float = 1.0
    horizon: int = 10
    vol_window: int = 20

    def __post_init__(self) -> None:
        for name, value in (("profit_mult", self.profit_mult), ("stop_mult", self.stop_mult)):
            if not (math.isfinite(value) and value > 0):
                msg = f"{name} must be a positive number of volatilities, not {value}"
                raise ValueError(msg)
        if self.horizon < 1:
            msg = f"the horizon must be at least one bar, not {self.horizon}"
            raise ValueError(msg)
        if self.vol_window < 2:  # noqa: PLR2004 - a standard deviation needs two returns
            msg = f"the volatility needs a window of at least two returns, not {self.vol_window}"
            raise ValueError(msg)


class Outcome(IntEnum):
    """The barrier an entry touched first (CryptoWorld's label)."""

    STOP = -1
    """The stop: the trade lost its multiple of the volatility."""
    TIME = 0
    """The vertical barrier: neither, within the horizon."""
    TARGET = 1
    """The target: the trade gained its multiple of the volatility."""


@dataclass(frozen=True, slots=True)
class BarrierLabels:
    """The outcome of each labelled entry, in the order of the entries (positions of bars).

    Attributes:
        entries: Bar of each entry: its close is the entry price.
        exits: Bar of the barrier touched first.
        sides: ``1`` for a long, ``-1`` for a short.
        outcomes: :class:`Outcome` of each entry.
        sigma: Volatility at the entry, the unit of its barriers.
        entry_prices: Close of the entry bar.
        exit_prices: The barrier's price for a stop or a target, the close for a timeout.
        upper: Upper barrier: a long's target, a short's stop.
        lower: Lower barrier: a long's stop, a short's target.
        warming: Entries not labelled because there was no volatility yet.
        flat: Entries not labelled because the volatility was zero: their barriers would
            be at the entry itself.
        unresolved: Entries not labelled because their horizon runs past the end of the
            data and no barrier was touched before it.
    """

    entries: NDArray[np.int64]
    exits: NDArray[np.int64]
    sides: NDArray[np.int64]
    outcomes: NDArray[np.int64]
    sigma: NDArray[np.float64]
    entry_prices: NDArray[np.float64]
    exit_prices: NDArray[np.float64]
    upper: NDArray[np.float64]
    lower: NDArray[np.float64]
    warming: int
    flat: int
    unresolved: int

    def __len__(self) -> int:
        """Entries labelled."""
        return int(self.entries.size)

    @property
    def returns(self) -> NDArray[np.float64]:
        """Return of each trade in its direction, before costs (a short gains on a fall)."""
        return self.sides * (self.exit_prices / self.entry_prices - 1.0)

    @property
    def held(self) -> NDArray[np.int64]:
        """Bars from each entry to its exit."""
        return self.exits - self.entries

    def count(self, outcome: Outcome) -> int:
        """Entries that ended on ``outcome``."""
        return int(np.count_nonzero(self.outcomes == outcome))


@dataclass(frozen=True, slots=True)
class MetaLabels:
    """What a meta-model learns from: whether each trade of the primary was right.

    Attributes:
        hits: ``1`` where the trade beat the hurdle, ``0`` where it did not.
        weights: Average uniqueness of each label (:func:`average_uniqueness`).
        hurdle: Return a trade had to beat.
    """

    hits: NDArray[np.int64]
    weights: NDArray[np.float64]
    hurdle: float

    @property
    def hit_rate(self) -> float | None:
        """Share of trades that beat the hurdle; ``None`` without trades."""
        return float(self.hits.mean()) if self.hits.size else None


def realized_volatility(close: ArrayLike, window: int = 20) -> NDArray[np.float64]:
    """Standard deviation of the ``window`` returns before each bar.

    The return of bar ``i`` itself is left out, as CryptoWorld does: the volatility that sets
    bar ``i``'s barriers is measured on returns that were all known before it.

    Args:
        close: Closes, oldest first: finite and positive.
        window: Returns in each estimate (at least two).

    Returns:
        One value per bar; ``NaN`` for the first ``window + 1`` bars: the first bar has no
        return, so bar ``window + 1`` is the first with ``window`` returns before it.

    Raises:
        ValueError: A window below two or closes that are not finite and positive.
    """
    if window < 2:  # noqa: PLR2004 - a standard deviation needs two returns
        msg = f"the volatility needs a window of at least two returns, not {window}"
        raise ValueError(msg)
    closes = _prices(close, "close")
    vol = np.full(closes.size, np.nan)
    if closes.size < window + 2:
        return vol
    returns = np.diff(closes) / closes[:-1]
    windows = sliding_window_view(returns, window)
    vol[window + 1 :] = windows[:-1].std(axis=1, ddof=1)
    return vol


def triple_barrier(
    close: ArrayLike,
    high: ArrayLike | None = None,
    low: ArrayLike | None = None,
    *,
    entries: ArrayLike | None = None,
    sides: ArrayLike | int = 1,
    barriers: Barriers | None = None,
) -> BarrierLabels:
    """Which barrier each entry touched first.

    An entry at bar ``t`` enters at its close. Its target and its stop sit ``profit_mult``
    and ``stop_mult`` volatilities (:func:`realized_volatility` at ``t``) from that close,
    and the vertical barrier ``horizon`` bars later. From bar ``t + 1`` each bar's high and
    low are checked, the stop first: a bar that touches both is a stop.

    Args:
        close: Closes, oldest first: finite and positive.
        high: Highs (the closes if omitted).
        low: Lows (the closes if omitted).
        entries: Bars of the entries, in increasing order (every bar if omitted).
        sides: ``1`` (long) or ``-1`` (short), one for all or one per entry.
        barriers: Where the barriers are (CryptoWorld's defaults if omitted).

    Returns:
        The labelled entries, and how many were not labelled and why.

    Raises:
        ValueError: Prices that are not finite and positive or of different lengths,
            entries out of the series or not increasing, or sides other than ``1`` and ``-1``.
    """
    geometry = barriers or Barriers()
    closes = _prices(close, "close")
    n = closes.size
    highs = closes if high is None else _prices(high, "high", n)
    lows = closes if low is None else _prices(low, "low", n)
    at = _entries(entries, n)
    side = _sides(sides, at.size)
    sigma = realized_volatility(closes, geometry.vol_window)[at]
    warming = np.isnan(sigma)
    flat = ~warming & (sigma <= 0)
    ok = ~warming & ~flat
    at, side, sigma = at[ok], side[ok], sigma[ok]

    entry = closes[at]
    long = side > 0
    up = np.where(long, geometry.profit_mult, geometry.stop_mult)
    down = np.where(long, geometry.stop_mult, geometry.profit_mult)
    upper = entry * (1.0 + up * sigma)
    lower = entry * (1.0 - down * sigma)

    span = geometry.horizon
    ahead = np.concatenate([highs[1:], np.full(span, np.nan)])
    behind = np.concatenate([lows[1:], np.full(span, np.nan)])
    rises = sliding_window_view(ahead, span)[at] >= upper[:, None]
    falls = sliding_window_view(behind, span)[at] <= lower[:, None]
    stops = np.where(long[:, None], falls, rises)
    targets = np.where(long[:, None], rises, falls)
    first_stop = _first(stops, span)
    first_target = _first(targets, span)

    stopped = first_stop <= first_target
    hit = np.minimum(first_stop, first_target) < span
    timed = ~hit & (at + span <= n - 1)
    labelled = hit | timed
    step = np.where(stopped, first_stop, first_target)
    exits = np.where(hit, at + 1 + step, at + span)
    stop_price = np.where(long, lower, upper)
    target_price = np.where(long, upper, lower)
    exit_prices = np.where(
        hit, np.where(stopped, stop_price, target_price), closes[np.minimum(exits, n - 1)]
    )
    outcomes = np.where(hit, np.where(stopped, Outcome.STOP, Outcome.TARGET), Outcome.TIME)
    return BarrierLabels(
        entries=at[labelled].astype(np.int64),
        exits=exits[labelled].astype(np.int64),
        sides=side[labelled].astype(np.int64),
        outcomes=outcomes[labelled].astype(np.int64),
        sigma=sigma[labelled],
        entry_prices=entry[labelled],
        exit_prices=exit_prices[labelled],
        upper=upper[labelled],
        lower=lower[labelled],
        warming=int(np.count_nonzero(warming)),
        flat=int(np.count_nonzero(flat)),
        unresolved=int(np.count_nonzero(~labelled)),
    )


def average_uniqueness(
    entries: ArrayLike, exits: ArrayLike, bars: int | None = None
) -> NDArray[np.float64]:
    """Weight of each label by its average uniqueness (López de Prado, chapter 4).

    The concurrency of a bar is how many labels span it, from the entry bar to the exit bar,
    both included (López de Prado's snippet 4.1 and CryptoWorld). A label's average
    uniqueness is the mean of ``1 / concurrency`` over its bars: one for a label alone, a
    half for two that cover the same bars.

    Args:
        entries: Entry bar of each label.
        exits: Exit bar of each label, not before its entry.
        bars: Bars of the series (the last exit plus one if omitted).

    Returns:
        One weight per label, in ``(0, 1]``; empty without labels.

    Raises:
        ValueError: Arrays of different lengths, an exit before its entry, or bars outside
            the series.
    """
    start = np.asarray(entries, dtype=np.int64).ravel()
    end = np.asarray(exits, dtype=np.int64).ravel()
    if start.size != end.size:
        msg = f"{start.size} entries and {end.size} exits"
        raise ValueError(msg)
    if start.size == 0:
        return np.empty(0)
    size = int(end.max()) + 1 if bars is None else bars
    if np.any(end < start) or start.min() < 0 or end.max() >= size:
        msg = f"every label must run forwards within the {size} bars of the series"
        raise ValueError(msg)
    concurrency = np.zeros(size)
    for first, last in zip(start, end, strict=True):
        concurrency[first : last + 1] += 1.0
    return np.array(
        [
            float(np.mean(1.0 / concurrency[first : last + 1]))
            for first, last in zip(start, end, strict=True)
        ]
    )


def meta_labels(labels: BarrierLabels, hurdle: float = 0.0) -> MetaLabels:
    """Whether each trade of the primary model was right: the target of its meta-model.

    Args:
        labels: The primary's entries, labelled by :func:`triple_barrier` with their sides.
        hurdle: Return a trade has to beat to count as right (its round-trip costs, say).

    Returns:
        The hits and the average uniqueness of each label.

    Raises:
        ValueError: A hurdle that is not finite.
    """
    if not math.isfinite(hurdle):
        msg = f"the hurdle must be a finite return, not {hurdle}"
        raise ValueError(msg)
    return MetaLabels(
        hits=(labels.returns > hurdle).astype(np.int64),
        weights=average_uniqueness(labels.entries, labels.exits),
        hurdle=hurdle,
    )


def bet_size(probability: float, max_fraction: float = 1.0, floor: float = BET_FLOOR) -> float:
    """The fraction of the capital a meta-model's probability of being right is worth.

    At or below ``floor`` there is no conviction and the size is zero: not trading is a
    decision, and the most profitable one without an edge. Above it the size grows linearly
    with the conviction in excess of the floor, up to ``max_fraction``: Kelly's full bet is
    too much when the probability is estimated, which it always is.

    Args:
        probability: Probability that the trade is right, in ``[0, 1]``.
        max_fraction: Size at a probability of one, in ``(0, 1]``.
        floor: Probability that sizes nothing, in ``[0, 1)``.

    Returns:
        The fraction of the capital, from zero to ``max_fraction``.

    Raises:
        ValueError: A probability, a fraction or a floor out of its range.
    """
    if not 0.0 <= probability <= 1.0:
        msg = f"a probability is between 0 and 1, not {probability}"
        raise ValueError(msg)
    if not 0.0 < max_fraction <= 1.0:
        msg = f"the largest fraction must be in (0, 1], not {max_fraction}"
        raise ValueError(msg)
    if not 0.0 <= floor < 1.0:
        msg = f"the floor of conviction must be in [0, 1), not {floor}"
        raise ValueError(msg)
    if probability <= floor:
        return 0.0
    return (probability - floor) / (1.0 - floor) * max_fraction


def _prices(values: ArrayLike, name: str, size: int | None = None) -> NDArray[np.float64]:
    """A one-dimensional array of finite, positive prices (of ``size`` of them if given)."""
    prices = np.asarray(values, dtype=np.float64)
    if prices.ndim != 1:
        msg = f"the {name} prices must be one-dimensional"
        raise ValueError(msg)
    if size is not None and prices.size != size:
        msg = f"{prices.size} {name} prices for {size} closes"
        raise ValueError(msg)
    if not np.all(np.isfinite(prices) & (prices > 0)):
        msg = f"the {name} prices must be finite and positive"
        raise ValueError(msg)
    return prices


def _entries(values: ArrayLike | None, n: int) -> NDArray[np.int64]:
    """Bars of the entries: within the series and increasing."""
    if values is None:
        return np.arange(n, dtype=np.int64)
    raw = np.asarray(values).ravel()
    if raw.size and not np.issubdtype(raw.dtype, np.integer):
        msg = "the entries are positions of bars: whole numbers"
        raise ValueError(msg)
    at = raw.astype(np.int64)
    if at.size and (at.min() < 0 or at.max() >= n or np.any(np.diff(at) <= 0)):
        msg = f"the entries must be increasing bars of the {n} of the series"
        raise ValueError(msg)
    return at


def _sides(values: ArrayLike | int, size: int) -> NDArray[np.int64]:
    """One side per entry, each ``1`` or ``-1``."""
    raw = np.asarray(values, dtype=np.float64)
    side = np.full(size, float(raw)) if raw.ndim == 0 else raw.ravel()
    if side.size != size or not np.all((side == 1) | (side == -1)):
        msg = f"the sides must be 1 (long) or -1 (short), one for all or one per entry ({size})"
        raise ValueError(msg)
    return side.astype(np.int64)


def _first(touched: NDArray[np.bool_], span: int) -> NDArray[np.int64]:
    """Position of the first touch of each row, ``span`` where there is none."""
    found = touched.any(axis=1)
    return np.where(found, touched.argmax(axis=1), span).astype(np.int64)
