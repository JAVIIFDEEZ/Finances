"""Comparing strategies: two to four on the same bars, and which one is better, if any."""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from pydantic import Field

from investinglab.domain.comparison import COMPARISON_LEVEL, MAX_COMPARED, MIN_COMPARED
from investinglab_api.schemas.backtest import MarketOut, SignificanceOut, StrategyIn, StrategyName
from investinglab_api.schemas.common import ApiModel, DateRange, FiniteFloat, Point

if TYPE_CHECKING:
    from investinglab.analytics.search import StrategySpec

__all__ = [
    "MAX_LEVEL",
    "CompareStrategiesIn",
    "ComparedStrategyOut",
    "SharpeDifferenceOut",
    "StrategyComparisonOut",
    "StrategyPairOut",
]

MAX_LEVEL = 0.10
"""The most a comparison may allow of a false "A beats B" across its pairs."""


class CompareStrategiesIn(DateRange):
    """Two to four strategies on one symbol, traded with the same costs (ADR-0080)."""

    symbol: str = Field(min_length=1, description="`SAN.MC`, `BTC/USDT`...")
    strategies: list[StrategyIn | StrategyName] = Field(
        min_length=MIN_COMPARED,
        max_length=MAX_COMPARED,
        description="Different strategies, each as `POST /api/v1/backtests` takes it.",
    )
    profile: str | None = Field(
        default=None, description="A cost profile (`XMAD`, `binance-usdm`); where it trades."
    )
    taxable: bool | None = Field(
        default=None, description="Whether purchases pay the market's tax, if not presumed."
    )
    commission_bps: FiniteFloat | None = Field(default=None, ge=0, description="Your broker's.")
    minimum_commission: FiniteFloat | None = Field(default=None, ge=0)
    slippage_bps: FiniteFloat | None = Field(default=None, ge=0)
    initial_capital: FiniteFloat = Field(default=10_000.0, gt=0)
    level: FiniteFloat = Field(
        default=COMPARISON_LEVEL,
        gt=0,
        le=MAX_LEVEL,
        description="The probability of any false «A beats B» allowed across the pairs.",
    )

    def to_strategies(self) -> list[StrategySpec | str]:
        """What the toolkit compares: each strategy, or its name."""
        return [s if isinstance(s, str) else s.to_spec() for s in self.strategies]


class ComparedStrategyOut(ApiModel):
    """One of the strategies, traded on the bars they all share."""

    strategy: StrategyIn
    name: str | None = Field(description="Its name, if it is a classic or of the library.")
    definition_hash: str = Field(description="Identifies the strategy (CryptoWorld's hash).")
    total_return: float
    max_drawdown: float | None
    exposure: float = Field(description="Share of the bars it held a position.")
    trades: int
    significance: SignificanceOut
    equity: list[Point]


class SharpeDifferenceOut(ApiModel):
    """The first's Sharpe ratio less the second's, with its uncertainty (Ledoit and Wolf)."""

    point: float = Field(description="Annualised, as the ratios shown: one less the other.")
    low: float = Field(description="Lower end of its confidence interval.")
    high: float = Field(description="Upper end.")
    confidence: float
    standard_error: float
    p_value: float = Field(description="Two-sided, of this pair alone.")
    observations: int = Field(description="Bars both have a return on.")
    lags: int = Field(description="Autocovariances weighed in (Newey and West's rule).")


class StrategyPairOut(ApiModel):
    """Two of the strategies compared."""

    first: int = Field(description="Position of the first, in `strategies`.")
    second: int = Field(description="Position of the second.")
    correlation: float | None = Field(
        description="Of their returns bar by bar; `null` if a strategy never moved."
    )
    difference: SharpeDifferenceOut | None = Field(
        description="`null` where it cannot be measured: a strategy that never moved, fewer "
        "than 20 shared bars, or two that move as one."
    )
    adjusted_p: float | None = Field(
        description="Its p-value corrected by Holm for every pair tested together."
    )
    significant: bool = Field(description="Whether the difference survives the correction.")
    better: int | None = Field(
        description="Position of the one with the higher Sharpe ratio, if the gap is not noise."
    )


class StrategyComparisonOut(ApiModel):
    """Two to four strategies on the same bars, compared in pairs (ADR-0080)."""

    symbol: str
    name: str
    currency: str
    frequency: str
    start: date | datetime = Field(description="First bar traded.")
    end: date | datetime = Field(description="Last bar traded.")
    bars: int = Field(description="Bars every strategy has a return on: what each pair uses.")
    level: float = Field(description="The probability of any false «A beats B» allowed.")
    strategies: list[ComparedStrategyOut] = Field(description="In the order asked.")
    pairs: list[StrategyPairOut] = Field(description="First with second, first with third...")
    leader: int | None = Field(
        description="Position of the strategy that beats every other one beyond noise; "
        "`null` if the bars do not single one out."
    )
    most_diversifying: int | None = Field(
        description="Index in `pairs` of the pair whose returns move together least."
    )
    untested: int = Field(description="Pairs whose difference could not be measured.")
    market: MarketOut | None = Field(description="The costs every strategy paid.")
