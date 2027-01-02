"""A library of published trading rules, written in the strategy grammar (ADR-0072).

The seven classics (:data:`~investinglab.analytics.search.CLASSICS`) are CryptoWorld's seeds
and must stay as they are: the generator samples from them and the parity tests check them.
This library adds the rules that books, papers and trading literature made known (Wilder's
parabolic SAR, the Turtles' breakouts, Connors' RSI(2), Faber's timing model...), so that a
backtest can start from any of them and the strategy builder can open one to change it.

Each rule says where it was published and, when the grammar can only approximate it, how it
departs from the original (``approximation``): a rule the grammar cannot write is left out,
not bent until it fits. The rules are long-only unless the original trades both ways, since
most cash markets (spot crypto among them) cannot be sold short.

None of them is a recommendation: they are hypotheses with a name. Their backtests carry the
same significance, robustness and null-world checks as any other strategy.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from investinglab.analytics.backtest import RiskModel
from investinglab.analytics.search.classics import CLASSICS
from investinglab.analytics.search.grammar import (
    Block,
    Combine,
    Compare,
    Condition,
    Cross,
    Leg,
    Operator,
    PatternCondition,
    Regime,
    Slope,
    StrategyDirection,
    StrategySpec,
    Threshold,
)

__all__ = ["LIBRARY", "STRATEGIES", "Family", "NamedStrategy", "named_strategy"]


class Family(StrEnum):
    """What kind of market behaviour a rule bets on."""

    TREND = "trend"
    """Prices that have moved keep moving: averages, channels, stops that follow."""
    BREAKOUT = "breakout"
    """A price leaving its recent range starts a move."""
    MEAN_REVERSION = "mean_reversion"
    """An excess (oversold, outside its bands) tends to come back."""
    MOMENTUM = "momentum"
    """An oscillator on the side of strength: the rate of change, not the level."""
    VOLUME = "volume"
    """What the volume says confirms the price."""
    PRICE_ACTION = "price_action"
    """Candles and liquidity patterns, with a filter of the trend."""


@dataclass(frozen=True, slots=True)
class NamedStrategy:
    """A published rule, by name.

    Attributes:
        name: Its key (``connors_rsi2``): what a backtest asks for.
        family: What it bets on.
        origin: Who published it and where.
        spec: The rule in the grammar.
        classic: Whether it is one of CryptoWorld's seeds.
        approximation: How the grammar departs from the published rule; ``None`` if it does
            not.
    """

    name: str
    family: Family
    origin: str
    spec: StrategySpec
    classic: bool = False
    approximation: str | None = None


# ── Pieces ────────────────────────────────────────────────────────────

_PRICE: Final = Leg("PRICE")


def _sma(window: int) -> Leg:
    return Leg("SMA", {"window": window})


def _ema(window: int) -> Leg:
    return Leg("EMA", {"window": window})


def _block(*conditions: Condition, combine: Combine = Combine.AND) -> Block:
    return Block(tuple(conditions), combine)


def _above(a: Leg, b: Leg) -> Compare:
    return Compare(a, b, Operator.ABOVE)


def _cross_up(a: Leg, b: Leg) -> Cross:
    return Cross(a, b, Operator.CROSS_ABOVE)


def _cross_down(a: Leg, b: Leg) -> Cross:
    return Cross(a, b, Operator.CROSS_BELOW)


def _over(leg: Leg, value: float) -> Threshold:
    return Threshold(leg, Operator.GT, value)


def _under(leg: Leg, value: float) -> Threshold:
    return Threshold(leg, Operator.LT, value)


def _crossing(a: Leg, b: Leg, *, risk: RiskModel | None = None) -> StrategySpec:
    """Long when ``a`` crosses above ``b``, out when it crosses back below."""
    return StrategySpec(entry=_block(_cross_up(a, b)), exit=_block(_cross_down(a, b)), risk=risk)


def _channel(entry: int, exit_: int, *, risk: RiskModel | None = None) -> StrategySpec:
    """Long when the close breaks the high of ``entry`` bars, out below the low of ``exit_``."""
    return StrategySpec(
        entry=_block(_cross_up(_PRICE, Leg("DONCH_UPPER", {"window": entry}))),
        exit=_block(_cross_down(_PRICE, Leg("DONCH_LOWER", {"window": exit_}))),
        risk=risk,
    )


def _band(indicator: str, oversold: float, overbought: float, window: int) -> StrategySpec:
    """Long when the oscillator is oversold, out when it is overbought."""
    leg = Leg(indicator, {"window": window})
    return StrategySpec(entry=_block(_under(leg, oversold)), exit=_block(_over(leg, overbought)))


def _pattern(name: str, lookback: int = 1) -> PatternCondition:
    return PatternCondition(name, lookback=lookback)


_ATR_EXITS: Final = RiskModel(atr_stop_mult=1.5, atr_target_mult=3.0)
"""A stop 1.5 ATRs from the entry and a target twice as far: the price-action rules' exit."""

_SMA200: Final = _sma(200)
_IN_UPTREND: Final = _above(_PRICE, _SMA200)
"""The trend filter of the short-term rules: only buy what trades over its SMA(200)."""


# ── The library ───────────────────────────────────────────────────────

_CLASSIC_META: Final[dict[str, tuple[Family, str]]] = {
    "rsi_reversal": (
        Family.MEAN_REVERSION,
        "J. Welles Wilder, New Concepts in Technical Trading Systems (1978); CryptoWorld's seed",
    ),
    "macd_crossover": (
        Family.TREND,
        (
            "Gerald Appel, Technical Analysis: Power Tools for Active Investors (2005); "
            "CryptoWorld's seed"
        ),
    ),
    "sma_crossover": (Family.TREND, "Moving-average crossover; CryptoWorld's seed"),
    "ema_trend": (Family.TREND, "Price over its exponential average; CryptoWorld's seed"),
    "bollinger_bounce": (
        Family.MEAN_REVERSION,
        "John Bollinger, Bollinger on Bollinger Bands (2001); CryptoWorld's seed",
    ),
    "donchian_breakout": (
        Family.BREAKOUT,
        "Richard Donchian's channel, as the Turtles traded it; CryptoWorld's seed",
    ),
    "trend_pullback": (Family.MEAN_REVERSION, "A cheap RSI in an uptrend; CryptoWorld's seed"),
}


def _library() -> list[NamedStrategy]:
    rsi2 = Leg("RSI", {"window": 2})
    rsi14 = Leg("RSI", {"window": 14})
    macd = {"fast": 12, "slow": 26, "signal": 9}
    tenkan, kijun = Leg("ICHI_CONV", {"window": 9}), Leg("ICHI_BASE", {"window": 26})
    sar = Leg("PSAR", {"step": 0.02, "max_step": 0.2})
    hull = Leg("HMA", {"window": 20})
    bands = {"window": 20, "dev": 2.0}
    return [
        # ── Trend ──
        NamedStrategy(
            "golden_cross",
            Family.TREND,
            "The golden and death crosses of the SMA(50) and SMA(200), a staple of market "
            "commentary since the 1930s",
            _crossing(_sma(50), _SMA200),
        ),
        NamedStrategy(
            "ema_9_21",
            Family.TREND,
            "The short-term crossover of the EMA(9) and EMA(21), popular in swing trading",
            _crossing(_ema(9), _ema(21)),
        ),
        NamedStrategy(
            "triple_ema",
            Family.TREND,
            "The 4-9-18 triple crossover (R. C. Allen, How to Build a Fortune in Commodities, "
            "1972)",
            StrategySpec(
                entry=_block(_cross_up(_ema(4), _ema(9)), _above(_ema(9), _ema(18))),
                exit=_block(_cross_down(_ema(4), _ema(9))),
            ),
            approximation="Allen used simple averages; exponential ones here, as most "
            "platforms do today.",
        ),
        NamedStrategy(
            "faber_timing",
            Family.TREND,
            "Mebane Faber, A Quantitative Approach to Tactical Asset Allocation (2007): own "
            "an asset while it trades over its 10-month average",
            _crossing(_PRICE, _SMA200),
            approximation="Faber reads the monthly close against a 10-month SMA; on daily "
            "bars that is close to the SMA(200), read every day.",
        ),
        NamedStrategy(
            "macd_trend_filter",
            Family.TREND,
            "Gerald Appel's MACD crossover, taken only over the SMA(200) (Alexander Elder's "
            "idea of trading with the tide)",
            StrategySpec(
                entry=_block(
                    _cross_up(Leg("MACD_LINE", macd), Leg("MACD_SIGNAL", macd)), _IN_UPTREND
                ),
                exit=_block(_cross_down(Leg("MACD_LINE", macd), Leg("MACD_SIGNAL", macd))),
            ),
        ),
        NamedStrategy(
            "ichimoku_tk_cross",
            Family.TREND,
            "Goichi Hosoda's Ichimoku Kinko Hyo: the conversion line crossing the base line, "
            "with the price over the base",
            StrategySpec(
                entry=_block(_cross_up(tenkan, kijun), _above(_PRICE, kijun)),
                exit=_block(_cross_down(tenkan, kijun)),
            ),
            approximation="Without the cloud (senkou spans) or the lagging line: only the "
            "tenkan-kijun cross and the price over the kijun.",
        ),
        NamedStrategy(
            "parabolic_sar",
            Family.TREND,
            "J. Welles Wilder, New Concepts in Technical Trading Systems (1978): the "
            "parabolic stop-and-reverse, long side",
            _crossing(_PRICE, sar),
        ),
        NamedStrategy(
            "parabolic_sar_reversal",
            Family.TREND,
            "J. Welles Wilder (1978): the parabolic SAR as published, always in the market, "
            "long or short",
            StrategySpec(
                entry=_block(_cross_up(_PRICE, sar)),
                exit=_block(_cross_down(_PRICE, sar)),
                direction=StrategyDirection.BOTH,
                short_entry=_block(_cross_down(_PRICE, sar)),
                short_exit=_block(_cross_up(_PRICE, sar)),
            ),
        ),
        NamedStrategy(
            "adx_trend",
            Family.TREND,
            "J. Welles Wilder's ADX as a trend filter: the price crossing its EMA(50) only "
            "while the ADX(14) is at least 25",
            StrategySpec(
                entry=_block(_cross_up(_PRICE, _ema(50))),
                exit=_block(_cross_down(_PRICE, _ema(50))),
                regime=Regime(25.0),
            ),
            approximation="The ADX filters the entries only, without the directional lines "
            "(+DI, -DI).",
        ),
        NamedStrategy(
            "hull_trend",
            Family.TREND,
            "Alan Hull's moving average (2005): long while the HMA(20) rises with the price "
            "over it",
            StrategySpec(
                entry=_block(Slope(hull, Operator.RISING, 1), _above(_PRICE, hull)),
                exit=_block(Slope(hull, Operator.FALLING, 1)),
            ),
        ),
        NamedStrategy(
            "kama_trend",
            Family.TREND,
            "Perry Kaufman, Smarter Trading (1995): the price crossing its adaptive average, "
            "KAMA(10)",
            _crossing(_PRICE, Leg("KAMA", {"window": 10})),
        ),
        NamedStrategy(
            "aroon_trend",
            Family.TREND,
            "Tushar Chande's Aroon (1995): long while the Aroon(25) oscillator is above 50, out "
            "below -50",
            StrategySpec(
                entry=_block(_over(Leg("AROON", {"window": 25}), 50.0)),
                exit=_block(_under(Leg("AROON", {"window": 25}), -50.0)),
            ),
        ),
        NamedStrategy(
            "trix_zero",
            Family.TREND,
            "Jack Hutson's TRIX (Technical Analysis of Stocks & Commodities, 1983): long while "
            "the TRIX(15) is positive",
            StrategySpec(
                entry=_block(_over(Leg("TRIX", {"window": 15}), 0.0)),
                exit=_block(_under(Leg("TRIX", {"window": 15}), 0.0)),
            ),
        ),
        # ── Breakout ──
        NamedStrategy(
            "turtle_20_10",
            Family.BREAKOUT,
            "The Turtles' System 1 (Curtis Faith, Way of the Turtle, 2007): a 20-day "
            "breakout, out below the 10-day low, with a stop two ATRs away",
            _channel(20, 10, risk=RiskModel(atr_stop_mult=2.0)),
            approximation="Without the filter that skips a breakout after a winning one, nor "
            "the pyramiding of units.",
        ),
        NamedStrategy(
            "turtle_55_20",
            Family.BREAKOUT,
            "The Turtles' System 2 (Curtis Faith, Way of the Turtle, 2007): a 55-day "
            "breakout, out below the 20-day low, with a stop two ATRs away",
            _channel(55, 20, risk=RiskModel(atr_stop_mult=2.0)),
            approximation="Without the pyramiding of units.",
        ),
        NamedStrategy(
            "four_week_rule",
            Family.BREAKOUT,
            "Richard Donchian's four-week rule (1960s): always in, long above the 20-day high "
            "and short below the 20-day low",
            StrategySpec(
                entry=_block(_cross_up(_PRICE, Leg("DONCH_UPPER", {"window": 20}))),
                exit=_block(_cross_down(_PRICE, Leg("DONCH_LOWER", {"window": 20}))),
                direction=StrategyDirection.BOTH,
                short_entry=_block(_cross_down(_PRICE, Leg("DONCH_LOWER", {"window": 20}))),
                short_exit=_block(_cross_up(_PRICE, Leg("DONCH_UPPER", {"window": 20}))),
            ),
        ),
        NamedStrategy(
            "bollinger_breakout",
            Family.BREAKOUT,
            "John Bollinger's bands read as a breakout: the close over the upper band, out "
            "under the middle one",
            StrategySpec(
                entry=_block(_cross_up(_PRICE, Leg("BB_UPPER", bands))),
                exit=_block(_cross_down(_PRICE, _sma(20))),
            ),
        ),
        NamedStrategy(
            "keltner_breakout",
            Family.BREAKOUT,
            "Chester Keltner, How to Make Money in Commodities (1960), as Linda Raschke "
            "trades it: the close over the upper channel, out under its centre",
            StrategySpec(
                entry=_block(_cross_up(_PRICE, Leg("KELT_UPPER", {"window": 20}))),
                exit=_block(_cross_down(_PRICE, _ema(20))),
            ),
            approximation="The channel's centre is its EMA(20); Keltner's original used a "
            "10-day average of the typical price.",
        ),
        NamedStrategy(
            "volume_breakout",
            Family.BREAKOUT,
            "William O'Neil, How to Make Money in Stocks (1988): a breakout of the 20-day "
            "high on volume at least half again its average, out under the SMA(50)",
            StrategySpec(
                entry=_block(
                    _cross_up(_PRICE, Leg("DONCH_UPPER", {"window": 20})),
                    _over(Leg("VOLRATIO", {"window": 20}), 1.5),
                ),
                exit=_block(_cross_down(_PRICE, _sma(50))),
            ),
            approximation="A channel breakout on volume, without O'Neil's chart bases or "
            "fundamentals.",
        ),
        NamedStrategy(
            "inside_bar_breakout",
            Family.BREAKOUT,
            "The inside-bar breakout of price-action trading: an inside bar, then a close over "
            "the high of the two bars before, with ATR stop and target",
            StrategySpec(
                entry=_block(
                    _pattern("INSIDE_BAR", lookback=2),
                    _cross_up(_PRICE, Leg("DONCH_UPPER", {"window": 2})),
                ),
                exit=_block(_cross_down(_PRICE, _ema(20))),
                risk=_ATR_EXITS,
            ),
        ),
        # ── Mean reversion ──
        NamedStrategy(
            "connors_rsi2",
            Family.MEAN_REVERSION,
            "Larry Connors and Cesar Alvarez, Short Term Trading Strategies That Work (2008): "
            "an RSI(2) under 10 over the SMA(200), out when the close crosses its SMA(5)",
            StrategySpec(
                entry=_block(_under(rsi2, 10.0), _IN_UPTREND),
                exit=_block(_cross_up(_PRICE, _sma(5))),
            ),
        ),
        NamedStrategy(
            "double_seven",
            Family.MEAN_REVERSION,
            "Larry Connors and Cesar Alvarez, High Probability ETF Trading (2009): the Double "
            "7's, a 7-day low over the SMA(200), out at a 7-day high",
            StrategySpec(
                entry=_block(_cross_down(_PRICE, Leg("DONCH_LOWER", {"window": 7})), _IN_UPTREND),
                exit=_block(_cross_up(_PRICE, Leg("DONCH_UPPER", {"window": 7}))),
            ),
            approximation="The 7-day low and high are those of the bars' lows and highs; the "
            "book reads the closes.",
        ),
        NamedStrategy(
            "williams_r",
            Family.MEAN_REVERSION,
            "Larry Williams, How I Made One Million Dollars Last Year Trading Commodities "
            "(1973): %R(14) under -80 over the SMA(200), out above -20",
            StrategySpec(
                entry=_block(_under(Leg("WILLR", {"window": 14}), -80.0), _IN_UPTREND),
                exit=_block(_over(Leg("WILLR", {"window": 14}), -20.0)),
            ),
        ),
        NamedStrategy(
            "stochastic_reversal",
            Family.MEAN_REVERSION,
            "George Lane's stochastic oscillator (1950s): %K(14) under 20, out above 80",
            _band("STOCH", 20.0, 80.0, 14),
        ),
        NamedStrategy(
            "stoch_rsi",
            Family.MEAN_REVERSION,
            "Tushar Chande and Stanley Kroll, The New Technical Trader (1994): StochRSI(14) "
            "under 20 over the SMA(200), out above 80",
            StrategySpec(
                entry=_block(_under(Leg("STOCHRSI", {"window": 14}), 20.0), _IN_UPTREND),
                exit=_block(_over(Leg("STOCHRSI", {"window": 14}), 80.0)),
            ),
        ),
        NamedStrategy(
            "cci_reversion",
            Family.MEAN_REVERSION,
            "Donald Lambert's commodity channel index (Commodities, 1980): CCI(20) under -100, "
            "out above 100",
            _band("CCI", -100.0, 100.0, 20),
        ),
        NamedStrategy(
            "mfi_reversal",
            Family.MEAN_REVERSION,
            "Gene Quong and Avrum Soudack's money flow index (1989): MFI(14) under 20, out "
            "above 80",
            _band("MFI", 20.0, 80.0, 14),
        ),
        NamedStrategy(
            "bollinger_rsi",
            Family.MEAN_REVERSION,
            "John Bollinger's rule of confirming a band touch with an oscillator: the close "
            "under the lower band with RSI(14) under 30, out at the middle band",
            StrategySpec(
                entry=_block(_cross_down(_PRICE, Leg("BB_LOWER", bands)), _under(rsi14, 30.0)),
                exit=_block(_cross_up(_PRICE, _sma(20))),
            ),
        ),
        NamedStrategy(
            "keltner_reversion",
            Family.MEAN_REVERSION,
            "Keltner channels read as a range: the close under the lower channel in an "
            "uptrend, out at its centre",
            StrategySpec(
                entry=_block(_cross_down(_PRICE, Leg("KELT_LOWER", {"window": 20})), _IN_UPTREND),
                exit=_block(_cross_up(_PRICE, _ema(20))),
            ),
        ),
        NamedStrategy(
            "fibonacci_pullback",
            Family.MEAN_REVERSION,
            "A pullback into the Fibonacci discount zone of the last swing, in an uptrend, out "
            "with RSI(14) over 65",
            StrategySpec(
                entry=_block(_pattern("FIB_DISCOUNT"), _IN_UPTREND),
                exit=_block(_over(rsi14, 65.0)),
            ),
        ),
        # ── Momentum ──
        NamedStrategy(
            "time_series_momentum",
            Family.MOMENTUM,
            "Tobias Moskowitz, Yao Hua Ooi and Lasse Pedersen, Time Series Momentum (Journal "
            "of Financial Economics, 2012): long while the 12-month return is positive",
            StrategySpec(
                entry=_block(_over(Leg("ROC", {"window": 252}), 0.0)),
                exit=_block(_under(Leg("ROC", {"window": 252}), 0.0)),
            ),
            approximation="The 12-month return of daily bars (252 sessions), read every day; "
            "the paper rebalances monthly and sizes by volatility.",
        ),
        NamedStrategy(
            "rsi_momentum",
            Family.MOMENTUM,
            "Andrew Cardwell's and Constance Brown's RSI range rules: strength above 55, "
            "weakness under 45",
            StrategySpec(entry=_block(_over(rsi14, 55.0)), exit=_block(_under(rsi14, 45.0))),
        ),
        NamedStrategy(
            "cci_momentum",
            Family.MOMENTUM,
            "Donald Lambert's original use of the CCI: long above 100, out when it falls under 0",
            StrategySpec(
                entry=_block(_over(Leg("CCI", {"window": 20}), 100.0)),
                exit=_block(_under(Leg("CCI", {"window": 20}), 0.0)),
            ),
        ),
        NamedStrategy(
            "roc_trend",
            Family.MOMENTUM,
            "The rate of change of the price (ROC(12)) above 0 in an uptrend, out when it "
            "turns negative",
            StrategySpec(
                entry=_block(_over(Leg("ROC", {"window": 12}), 0.0), _IN_UPTREND),
                exit=_block(_under(Leg("ROC", {"window": 12}), 0.0)),
            ),
        ),
        # ── Volume ──
        NamedStrategy(
            "chaikin_money_flow",
            Family.VOLUME,
            "Marc Chaikin's money flow (CMF(20)): buying pressure over 0.05 with the price "
            "over its EMA(50), out when the flow turns under -0.05",
            StrategySpec(
                entry=_block(_over(Leg("CMF", {"window": 20}), 0.05), _above(_PRICE, _ema(50))),
                exit=_block(_under(Leg("CMF", {"window": 20}), -0.05)),
            ),
        ),
        NamedStrategy(
            "mfi_trend",
            Family.VOLUME,
            "The money flow index as a confirmation: MFI(14) above 60 with the price over its "
            "SMA(50), out under 40",
            StrategySpec(
                entry=_block(_over(Leg("MFI", {"window": 14}), 60.0), _above(_PRICE, _sma(50))),
                exit=_block(_under(Leg("MFI", {"window": 14}), 40.0)),
            ),
        ),
        # ── Price action ──
        NamedStrategy(
            "engulfing_trend",
            Family.PRICE_ACTION,
            "Steve Nison, Japanese Candlestick Charting Techniques (1991): a bullish engulfing "
            "over the SMA(50), out on a bearish one or under the average",
            StrategySpec(
                entry=_block(_pattern("BULL_ENGULF"), _above(_PRICE, _sma(50))),
                exit=_block(
                    _pattern("BEAR_ENGULF"), _cross_down(_PRICE, _sma(50)), combine=Combine.OR
                ),
            ),
        ),
        NamedStrategy(
            "hammer_reversal",
            Family.PRICE_ACTION,
            "Steve Nison (1991): a hammer with the RSI(14) under 35, with ATR stop and target",
            StrategySpec(
                entry=_block(_pattern("HAMMER"), _under(rsi14, 35.0)),
                exit=_block(_over(rsi14, 65.0)),
                risk=_ATR_EXITS,
            ),
        ),
        NamedStrategy(
            "morning_star",
            Family.PRICE_ACTION,
            "Steve Nison (1991): the three-candle morning star, out on an evening star or "
            "after ten bars",
            StrategySpec(
                entry=_block(_pattern("MORNING_STAR")),
                exit=_block(_pattern("EVENING_STAR")),
                risk=RiskModel(max_bars=10),
            ),
        ),
        NamedStrategy(
            "three_soldiers",
            Family.PRICE_ACTION,
            "Steve Nison (1991): three white soldiers, out on three black crows or under the "
            "EMA(20)",
            StrategySpec(
                entry=_block(_pattern("THREE_SOLDIERS")),
                exit=_block(
                    _pattern("THREE_CROWS"), _cross_down(_PRICE, _ema(20)), combine=Combine.OR
                ),
            ),
        ),
        NamedStrategy(
            "liquidity_sweep",
            Family.PRICE_ACTION,
            "The sweep of a swing low that closes back inside (liquidity trading, as "
            "CryptoWorld detects it), over the EMA(50), with ATR stop and target",
            StrategySpec(
                entry=_block(_pattern("SWEEP_LOW", lookback=3), _above(_PRICE, _ema(50))),
                exit=_block(_cross_down(_PRICE, _ema(50))),
                risk=_ATR_EXITS,
            ),
        ),
        NamedStrategy(
            "fair_value_gap",
            Family.PRICE_ACTION,
            "A bullish fair value gap in an uptrend (SMA(50)), out under the average, with ATR "
            "stop and target",
            StrategySpec(
                entry=_block(_pattern("FVG_BULL", lookback=3), _above(_PRICE, _sma(50))),
                exit=_block(_cross_down(_PRICE, _sma(50))),
                risk=_ATR_EXITS,
            ),
        ),
        NamedStrategy(
            "order_block",
            Family.PRICE_ACTION,
            "A return to a bullish order block in an uptrend (SMA(200)), with ATR stop and target",
            StrategySpec(
                entry=_block(_pattern("OB_BULL", lookback=3), _IN_UPTREND),
                exit=_block(_cross_down(_PRICE, _ema(50))),
                risk=_ATR_EXITS,
            ),
        ),
    ]


LIBRARY: Final[MappingProxyType[str, NamedStrategy]] = MappingProxyType(
    {strategy.name: strategy for strategy in _library()}
)
"""The published rules beyond the classics, by name."""

STRATEGIES: Final[MappingProxyType[str, NamedStrategy]] = MappingProxyType(
    {
        **{
            name: NamedStrategy(name, *_CLASSIC_META[name], spec=spec, classic=True)
            for name, spec in CLASSICS.items()
        },
        **LIBRARY,
    }
)
"""Every strategy with a name: the classics first, in CryptoWorld's order, then the library."""


def named_strategy(name: str) -> StrategySpec:
    """The strategy called ``name``: a classic or one of the library.

    Raises:
        KeyError: No strategy has that name.
    """
    found = STRATEGIES.get(name)
    if found is None:
        raise KeyError(f"Unknown strategy {name!r}; known: {sorted(STRATEGIES)}")
    return found.spec
