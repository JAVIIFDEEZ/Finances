"""Retests of a strategy's result: its trades missed, its profit in time, its regimes (ADR-0063).

The parts of CryptoWorld's retest cascade (``strategy_evaluation.retest_cascade`` and
``regime``) that need only numbers, checked against its own output:

* :func:`skipped_trades`: the total of the trades when a share of them is missed at random,
  drawn many times. A result that needs every trade, typical of a profit made by a few
  winners, sinks.
* :func:`temporal_stability`: the profit of equal periods of the history. A strategy whose
  profit comes from one of them had a good run, not an edge; no walk-forward that averages
  the periods shows it, since the average is what hides it.
* :func:`volatility_regimes` and :func:`regime_performance`: each bar calm, normal or
  turbulent by its realised volatility, with hysteresis, and the result in each. An edge
  that lives only in turbulent markets is still an edge, but it is worth knowing.
* :func:`noise_amplitude` and :func:`noisy_bars`: the prices moved by noise in proportion to
  the range of a bar, keeping each bar coherent (the backtests on them are the domain's).

Two differences from CryptoWorld, on purpose. Its first return is a zero it does not have,
and it enters the first volatility; here the first volatility waits for real returns, so
every volatility is CryptoWorld's one bar later. And the bars before the first volatility
are no regime here (``None``), where CryptoWorld calls them normal: they count in no
regime's result. A figure that cannot be measured is ``None``, never a zero.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Final

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

__all__ = [
    "BUCKETS",
    "CALM_QUANTILE",
    "HYSTERESIS",
    "MIN_SKIPPED_TRADES",
    "NOISE_FRACTION",
    "PASS_SHARE",
    "SKIP_RUNS",
    "SKIP_SHARE",
    "TURBULENT_QUANTILE",
    "VOLATILITY_WINDOW",
    "Regime",
    "RegimePerformance",
    "SkippedTrades",
    "TemporalStability",
    "VolatilityRegimes",
    "noise_amplitude",
    "noisy_bars",
    "regime_performance",
    "skipped_trades",
    "temporal_stability",
    "volatility_regimes",
]

SKIP_SHARE: Final = 0.1
"""Share of the trades missed in each run."""
SKIP_RUNS: Final = 200
"""Runs of trades missed at random."""
MIN_SKIPPED_TRADES: Final = 5
"""Fewest trades to miss some of them."""
BUCKETS: Final = 10
"""Equal periods the history is split into to see where the profit came from."""
VOLATILITY_WINDOW: Final = 20
"""Returns of the realised volatility of each bar."""
CALM_QUANTILE: Final = 0.33
"""Below this quantile of the volatility, a market is calm."""
TURBULENT_QUANTILE: Final = 0.67
"""Above this quantile of the volatility, a market is turbulent."""
HYSTERESIS: Final = 0.1
"""How far past a threshold the volatility goes to change regime, as a share of it."""
NOISE_FRACTION: Final = 0.25
"""Noise of a price, as a share of the mean range of a bar."""
PASS_SHARE: Final = 0.6
"""Share of the runs a retest must keep positive to pass (CryptoWorld's 60 %)."""
_STABLE_CONCENTRATION: Final = 0.5
_FLOOR: Final = 1e-9
_SPARE_BARS: Final = 5  # CryptoWorld's: a window and five bars, or no regimes


class Regime(StrEnum):
    """A market's volatility, relative to its own history."""

    CALM = "calm"
    NORMAL = "normal"
    TURBULENT = "turbulent"


def _finite(values: Sequence[float] | np.ndarray, what: str) -> np.ndarray:
    array = np.asarray(values, dtype=np.float64)
    if array.ndim != 1:
        raise ValueError(f"{what} must be one-dimensional")
    if not np.isfinite(array).all():
        raise ValueError(f"{what} must be finite")
    return array


@dataclass(frozen=True, slots=True)
class SkippedTrades:
    """The total of a strategy's trades when a share of them is missed, drawn many times.

    Attributes:
        totals: Sum of the returns of the trades kept, in each run.
        kept: Trades kept in each run.
        trades: Trades in all.
        total: Sum of the returns of every trade.
    """

    totals: tuple[float, ...]
    kept: int
    trades: int
    total: float

    @property
    def median(self) -> float:
        """Median total of the runs."""
        return float(np.median(self.totals))

    @property
    def p5(self) -> float:
        """Fifth percentile of the totals of the runs."""
        return float(np.percentile(self.totals, 5))

    @property
    def profitable(self) -> float:
        """Share of the runs whose total is positive."""
        return sum(1 for total in self.totals if total > 0) / len(self.totals)

    def passed(self, threshold: float = PASS_SHARE) -> bool:
        """Whether at least ``threshold`` of the runs still made money (CryptoWorld's 60 %)."""
        return self.profitable >= threshold


def skipped_trades(
    returns: Sequence[float] | np.ndarray,
    *,
    skip: float = SKIP_SHARE,
    runs: int = SKIP_RUNS,
    seed: int = 42,
) -> SkippedTrades | None:
    """Miss ``skip`` of the trades at random, ``runs`` times, and add up the rest.

    Live, executions fail: disconnections, rejected orders, moments nobody was looking. The
    totals are sums of the trades' returns, as CryptoWorld adds its ``pnl_pct``.

    Args:
        returns: Return of each trade, as a fraction of the capital it took.
        skip: Share of the trades missed in each run, from 0 to 0.9.
        runs: Runs.
        seed: Seed of the draws.

    Returns:
        The totals, or ``None`` with fewer than five trades: too few to miss some.

    Raises:
        ValueError: A return is not finite, ``skip`` is out of range or ``runs`` below one.
    """
    trades = _finite(returns, "Trade returns")
    if not 0 <= skip <= 0.9:  # noqa: PLR2004 - CryptoWorld's ceiling: keep a tenth at least
        raise ValueError(f"skip must be in [0, 0.9], got {skip}")
    if runs < 1:
        raise ValueError(f"Give at least one run, got {runs}")
    if trades.size < MIN_SKIPPED_TRADES:
        return None
    rng = np.random.default_rng(seed)
    kept = max(1, round(trades.size * (1.0 - skip)))
    totals = tuple(
        float(trades[rng.choice(trades.size, size=kept, replace=False)].sum()) for _ in range(runs)
    )
    return SkippedTrades(totals=totals, kept=kept, trades=trades.size, total=float(trades.sum()))


@dataclass(frozen=True, slots=True)
class TemporalStability:
    """The profit of each of equal periods of a strategy's history.

    Attributes:
        profits: Compounded return of each period, in order.
    """

    profits: tuple[float, ...]

    @property
    def positive(self) -> int:
        """Periods that made money."""
        return sum(1 for profit in self.profits if profit > 0)

    @property
    def positive_share(self) -> float:
        """Share of the periods that made money."""
        return self.positive / len(self.profits)

    @property
    def concentration(self) -> float | None:
        """Share of the gains of the profitable periods that the best one made.

        ``None`` when no period made money: there is no profit to share.
        """
        gain = sum(profit for profit in self.profits if profit > 0)
        return max(self.profits) / gain if gain > 0 else None

    @property
    def best(self) -> int:
        """Position of the best period (0 for the first)."""
        return int(np.argmax(self.profits))

    @property
    def worst(self) -> int:
        """Position of the worst period (0 for the first)."""
        return int(np.argmin(self.profits))

    @property
    def stable(self) -> bool:
        """Whether the profit is spread: the best period under half of it, half positive."""
        concentration = self.concentration
        return (
            concentration is not None
            and concentration < _STABLE_CONCENTRATION
            and self.positive >= len(self.profits) * 0.5
        )


def temporal_stability(
    returns: Sequence[float] | np.ndarray, buckets: int = BUCKETS
) -> TemporalStability | None:
    """Split a strategy's returns into ``buckets`` equal periods and compound each.

    Args:
        returns: Return of each bar.
        buckets: Periods, two at least (the first ones a bar longer when they do not divide
            the bars evenly).

    Returns:
        The periods, or ``None`` with fewer than three bars per period.

    Raises:
        ValueError: A return is not finite or ``buckets`` is below two.
    """
    values = _finite(returns, "Returns")
    if buckets < 2:  # noqa: PLR2004 - a share needs two periods
        raise ValueError(f"Give at least two periods, got {buckets}")
    if values.size < buckets * 3:
        return None
    profits = tuple(float(np.prod(1 + chunk) - 1) for chunk in np.array_split(values, buckets))
    return TemporalStability(profits=profits)


def noise_amplitude(
    high: np.ndarray, low: np.ndarray, close: np.ndarray, fraction: float = NOISE_FRACTION
) -> float | None:
    """Noise of a price: ``fraction`` of the mean range of a bar.

    Without ranges (high equal to low), the mean move from close to close stands in.

    Returns:
        The amplitude, or ``None`` when the prices do not move.

    Raises:
        ValueError: ``fraction`` is not positive and finite.
    """
    if not (np.isfinite(fraction) and fraction > 0):
        raise ValueError(f"fraction must be positive, got {fraction}")
    scale = float(np.mean(high - low))
    if not (np.isfinite(scale) and scale > 0):
        scale = float(np.mean(np.abs(np.diff(close)))) if close.size > 1 else 0.0
    amplitude = scale * fraction
    return amplitude if amplitude > 0 else None


def noisy_bars(
    bars: Mapping[str, np.ndarray], amplitude: float, rng: np.random.Generator
) -> dict[str, np.ndarray]:
    """The bars with noise: one draw of CryptoWorld's ``noise_test``.

    The close moves by a normal shock and the high and low with it; the open moves by a
    shock of its own. The high and the low are then the envelope of the bar, so that no
    bar closes above its high, and no price falls below a billionth.

    Args:
        bars: ``open``, ``high``, ``low`` and ``close`` of each bar.
        amplitude: Standard deviation of the shocks (:func:`noise_amplitude`).
        rng: Source of the shocks: two draws per bar, the close's first.

    Returns:
        The same four prices, with noise.
    """
    close = bars["close"]
    shock = rng.normal(0.0, amplitude, close.size)
    noisy_close = np.maximum(close + shock, _FLOOR)
    noisy_open = np.maximum(bars["open"] + rng.normal(0.0, amplitude, close.size), _FLOOR)
    return {
        "open": noisy_open,
        "high": np.maximum.reduce([bars["high"] + shock, noisy_close, noisy_open]),
        "low": np.minimum.reduce(
            [np.maximum(bars["low"] + shock, _FLOOR), noisy_close, noisy_open]
        ),
        "close": noisy_close,
    }


@dataclass(frozen=True, slots=True)
class VolatilityRegimes:
    """Each bar calm, normal or turbulent, by its realised volatility.

    Attributes:
        labels: The regime of each bar; ``None`` before the first volatility.
        volatility: The realised volatility of each bar (NaN before the first).
        calm_below: The calm threshold: the low quantile of the volatility.
        turbulent_above: The turbulent threshold: the high quantile of the volatility.
    """

    labels: tuple[Regime | None, ...]
    volatility: np.ndarray
    calm_below: float
    turbulent_above: float

    def count(self, regime: Regime) -> int:
        """Bars in ``regime``."""
        return sum(1 for label in self.labels if label is regime)

    @property
    def switches(self) -> int:
        """Changes of regime from one bar to the next."""
        known = [label for label in self.labels if label is not None]
        return sum(1 for a, b in itertools.pairwise(known) if a is not b)

    @property
    def current(self) -> Regime:
        """The regime of the last bar."""
        last = self.labels[-1]
        assert last is not None  # noqa: S101 - the last bar always has a volatility
        return last


def _check_regimes(
    prices: np.ndarray, window: int, calm: float, turbulent: float, hysteresis: float
) -> None:
    if (prices <= 0).any():
        raise ValueError("Closes must be positive")
    if window < 2:  # noqa: PLR2004 - a deviation needs two returns
        raise ValueError(f"window must be at least 2, got {window}")
    if not 0 <= calm <= turbulent <= 1:
        raise ValueError(f"Quantiles must satisfy 0 <= calm <= turbulent <= 1: {calm}, {turbulent}")
    if not 0 <= hysteresis < 1:
        raise ValueError(f"hysteresis must be in [0, 1), got {hysteresis}")


def _next(
    current: Regime,
    value: float,
    *,
    into_calm: float,
    out_of_calm: float,
    out_of_turbulent: float,
    into_turbulent: float,
) -> Regime:
    """The regime after a volatility: leaving one takes passing its threshold by a margin."""
    if current is Regime.CALM:
        return Regime.NORMAL if value > out_of_calm else Regime.CALM
    if current is Regime.TURBULENT:
        return Regime.NORMAL if value < out_of_turbulent else Regime.TURBULENT
    if value < into_calm:
        return Regime.CALM
    if value > into_turbulent:
        return Regime.TURBULENT
    return Regime.NORMAL


def volatility_regimes(
    close: Sequence[float] | np.ndarray,
    *,
    window: int = VOLATILITY_WINDOW,
    calm: float = CALM_QUANTILE,
    turbulent: float = TURBULENT_QUANTILE,
    hysteresis: float = HYSTERESIS,
) -> VolatilityRegimes | None:
    """Label each bar by the volatility of the ``window`` returns before it.

    The thresholds are quantiles of the series' own volatility, so that turbulent means
    turbulent for this asset. Leaving the current regime takes passing its threshold by
    ``hysteresis``; staying does not, so that a market at the border does not flicker. The
    thresholds use the whole series: this describes a history, it is not a live signal.

    Args:
        close: Closing prices, finite and positive.
        window: Returns of each volatility.
        calm: Quantile below which a market is calm.
        turbulent: Quantile above which it is turbulent.
        hysteresis: Margin to leave a regime, as a share of its threshold.

    Returns:
        The regimes, or ``None`` with fewer than ``window + 5`` bars.

    Raises:
        ValueError: A price is not finite and positive, or a setting is out of range.
    """
    prices = _finite(close, "Closes")
    _check_regimes(prices, window, calm, turbulent, hysteresis)
    if prices.size < window + _SPARE_BARS:
        return None
    returns = np.full(prices.size, np.nan)
    returns[1:] = np.diff(prices) / prices[:-1]
    volatility = np.full(prices.size, np.nan)
    for i in range(window + 1, prices.size):
        volatility[i] = float(np.std(returns[i - window : i], ddof=1))
    valid = volatility[np.isfinite(volatility)]  # four at least: the window and five bars
    low = float(np.quantile(valid, calm))
    high = float(np.quantile(valid, turbulent))
    labels: list[Regime | None] = []
    current = Regime.NORMAL
    for value in volatility:
        if not np.isfinite(value):
            labels.append(None)
            continue
        current = _next(
            current,
            float(value),
            into_calm=low * (1 - hysteresis),
            out_of_calm=low * (1 + hysteresis),
            out_of_turbulent=high * (1 - hysteresis),
            into_turbulent=high * (1 + hysteresis),
        )
        labels.append(current)
    return VolatilityRegimes(
        labels=tuple(labels), volatility=volatility, calm_below=low, turbulent_above=high
    )


@dataclass(frozen=True, slots=True)
class RegimePerformance:
    """A strategy's result in the bars of one regime.

    Attributes:
        regime: The regime.
        bars: Its bars.
        share: Its share of the bars with a regime.
        mean: Mean return of a bar (``None`` with fewer than two bars).
        total: Compounded return of its bars (``None`` with fewer than two).
        sharpe: Mean over standard deviation of a bar's return, not annualised (``None``
            with fewer than two bars or no dispersion).
    """

    regime: Regime
    bars: int
    share: float
    mean: float | None
    total: float | None
    sharpe: float | None


def regime_performance(
    returns: Sequence[float] | np.ndarray, labels: Sequence[Regime | str | None]
) -> tuple[RegimePerformance, ...] | None:
    """Split a strategy's returns by the regime of their bars: where does the edge live?

    Args:
        returns: Return of each bar.
        labels: The regime of each bar, the same bars (``None``: none, and the bar is left
            out).

    Returns:
        Calm, normal and turbulent, in that order; ``None`` when no bar has a regime.

    Raises:
        ValueError: A return is not finite, a label is not a regime, or the lengths differ.
    """
    values = _finite(returns, "Returns")
    if values.size != len(labels):
        raise ValueError(f"{values.size} returns and {len(labels)} labels: give one per bar")
    regimes = [None if label is None else Regime(label) for label in labels]
    labelled = sum(1 for regime in regimes if regime is not None)
    if labelled == 0:
        return None
    out = []
    for regime in Regime:
        segment = values[np.array([label is regime for label in regimes], dtype=bool)]
        measured = segment.size >= 2  # noqa: PLR2004 - a deviation needs two
        deviation = float(segment.std(ddof=1)) if measured else 0.0
        out.append(
            RegimePerformance(
                regime=regime,
                bars=int(segment.size),
                share=segment.size / labelled,
                mean=float(segment.mean()) if measured else None,
                total=float(np.prod(1 + segment) - 1) if measured else None,
                sharpe=float(segment.mean()) / deviation if measured and deviation > 0 else None,
            )
        )
    return tuple(out)
