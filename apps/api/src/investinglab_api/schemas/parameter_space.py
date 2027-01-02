"""A strategy's whole parameter space over HTTP: SPP (ADR-0064).

The request is a backtest's, with how fine the grid is, how many combinations at most and
the seed of their draw; the answer is every number that moves with its range, each
combination's Sharpe ratio and what they say: the median, which nobody picked for being good,
against the best and against the strategy's own. A combination that never traded has no
Sharpe ratio: ``null``, counted and never positive. One the grammar or the backtest refuses is
no strategy: counted apart and nowhere else.
"""

from __future__ import annotations

from pydantic import Field

from investinglab.analytics.validation import GRID_POINTS, MAX_COMBOS
from investinglab_api.schemas.backtest import BacktestIn
from investinglab_api.schemas.common import ApiModel

__all__ = [
    "MAX_GRID_COMBOS",
    "MAX_GRID_POINTS",
    "ParameterAxisOut",
    "ParameterComboOut",
    "ParameterSpaceIn",
    "ParameterSpaceOut",
    "ParameterSpreadOut",
]

MAX_GRID_POINTS = 8
"""Most values of each number a request may ask for."""
MAX_GRID_COMBOS = 400
"""Most combinations a request may ask for: each is a backtest."""


class ParameterSpaceIn(BacktestIn):
    """A backtest, and the grid of its parameter space."""

    points: int = Field(
        default=GRID_POINTS,
        ge=2,
        le=MAX_GRID_POINTS,
        description="Values of each number, from the low end of its range to the high one.",
    )
    max_combos: int = Field(
        default=MAX_COMBOS,
        ge=2,
        le=MAX_GRID_COMBOS,
        description="Most combinations backtested, drawn at random from a larger grid.",
    )
    seed: int = Field(default=42, ge=0, description="Seed of the draw of the combinations.")


class ParameterAxisOut(ApiModel):
    """A number of the strategy that moves: its range and its values."""

    name: str = Field(description="Where it is: `entry.0.RSI.window`, `risk.stop_loss_pct`...")
    low: float
    high: float
    integer: bool = Field(description="Whether it is a whole number.")
    value: float = Field(description="Its value in the strategy.")
    values: list[float] = Field(description="The values the grid tries.")
    best: float | None = Field(description="Its value in the best combination.")


class ParameterComboOut(ApiModel):
    """One combination backtested."""

    values: list[float] = Field(description="The value of each number, in the axes' order.")
    sharpe: float | None = Field(description="Annualised Sharpe ratio; `null` if it never traded.")


class ParameterSpreadOut(ApiModel):
    """What the Sharpe ratios of the combinations say."""

    median: float = Field(description="Median Sharpe ratio: the estimate nobody picked.")
    p25: float = Field(description="Lower quartile of the Sharpe ratios.")
    p5: float = Field(description="Fifth percentile of the Sharpe ratios.")
    positive_share: float = Field(
        description="Share of the combinations with a positive Sharpe ratio."
    )
    best: float = Field(description="Sharpe ratio of the best combination.")
    gap: float = Field(description="The best less the median: what hitting the parameters adds.")
    optimism: float | None = Field(description="The gap over the best's size; `null` if zero.")


class ParameterSpaceOut(ApiModel):
    """A strategy's parameter space, backtested combination by combination."""

    definition_hash: str = Field(description="The strategy's hash.")
    axes: list[ParameterAxisOut]
    size: int = Field(description="Combinations of the whole grid.")
    truncated: bool = Field(description="Whether the grid had more combinations than were run.")
    combos: list[ParameterComboOut] = Field(description="Each combination that is a strategy.")
    refused: int = Field(description="Combinations the grammar or the backtest refused.")
    untraded: int = Field(description="Combinations that never traded.")
    observed: float | None = Field(description="The strategy's own Sharpe ratio.")
    observed_gap: float | None = Field(description="Its own less the median.")
    observed_percentile: float | None = Field(
        description="Share of the measured combinations below the strategy."
    )
    spread: ParameterSpreadOut | None = Field(description="`null` with fewer than two measured.")
