"""Strategies with a name and the grammar they are written in (ADR-0050, ADR-0072).

The library lists the classics and the published rules a backtest can ask for by name; the
grammar lists what a strategy of one's own can say (indicators with their parameters, price
patterns, limits), so that a client can build one without hard-coding the catalogue.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from investinglab_api.schemas.backtest import StrategyIn
from investinglab_api.schemas.common import ApiModel

__all__ = [
    "GrammarIndicatorOut",
    "GrammarOut",
    "GrammarPatternOut",
    "NamedStrategyOut",
    "ParameterOut",
    "StrategyCheckOut",
]

type StrategyFamily = Literal[
    "trend", "breakout", "mean_reversion", "momentum", "volume", "price_action"
]
type PriceColumn = Literal["open", "high", "low", "close", "volume"]


class NamedStrategyOut(ApiModel):
    """A strategy with a name: a classic or a published rule of the library."""

    name: str = Field(description="What a backtest asks for (`connors_rsi2`).")
    family: StrategyFamily = Field(description="What kind of market behaviour it bets on.")
    origin: str = Field(description="Who published it and where.")
    approximation: str | None = Field(
        description="How the grammar departs from the published rule; `null` if it does not."
    )
    classic: bool = Field(description="One of CryptoWorld's seed strategies.")
    direction: Literal["long", "short", "both"]
    strategy: StrategyIn
    definition_hash: str


class ParameterOut(ApiModel):
    """A parameter of an indicator or a pattern: its default and the range searched."""

    name: str
    default: float
    low: float = Field(description="Lowest value the generator samples (any positive is legal).")
    high: float = Field(description="Highest value the generator samples.")
    integer: bool = Field(description="A whole number of bars, at least one.")


class GrammarIndicatorOut(ApiModel):
    """An indicator a condition can read."""

    name: str
    kind: Literal["oscillator", "level"] = Field(
        description="An oscillator takes a threshold; a level (in price units) is compared "
        "with or crossed by another level."
    )
    columns: list[PriceColumn] = Field(description="Price columns it needs.")
    parameters: list[ParameterOut]
    threshold: list[float] | None = Field(
        description="An oscillator's range of meaningful thresholds; `null` for a level."
    )


class GrammarPatternOut(ApiModel):
    """A price pattern a condition can look for."""

    name: str
    family: Literal["candle", "liquidity", "session", "zone"]
    direction: Literal["bullish", "bearish", "neutral"]
    columns: list[PriceColumn]
    parameters: list[ParameterOut]
    warmup: int = Field(description="Bars it needs before it can fire.")
    intraday: bool = Field(description="It needs intraday bars (the opening of each session).")
    generated: bool = Field(description="The generator samples it (CryptoWorld's grammar has it).")


class GrammarOut(ApiModel):
    """What a strategy can say."""

    indicators: list[GrammarIndicatorOut]
    patterns: list[GrammarPatternOut]
    max_conditions: int = Field(description="Conditions a block may join.")
    min_negated_lookback: int = Field(description="Bars a negated pattern must look back over.")
    regime_adx_window: int = Field(description="Bars of the ADX the regime filter reads.")


class StrategyCheckOut(ApiModel):
    """A strategy the grammar accepts, in its canonical form."""

    strategy: StrategyIn = Field(description="Every parameter written, defaults filled in.")
    definition_hash: str = Field(description="Identifies the strategy (CryptoWorld's hash).")
    indicators: list[str] = Field(description="The indicators it reads, each once (`RSI(14)`).")
