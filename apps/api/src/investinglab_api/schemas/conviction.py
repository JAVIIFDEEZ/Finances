"""A strategy sized by its meta-model's conviction, over HTTP (ADR-0065, ADR-0066).

The request is a backtest's, with where the three barriers that label each signal are; the
answer is what the barriers said, how the meta-model did on the trades it did not see and,
if it adds something beyond luck, the strategy with and without the conviction from the
first bar it did not train on. Without a usable meta-model, ``refusal`` says why and nothing
is sized: filtering with noise is worse than not filtering.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import Field

from investinglab.analytics.labeling import Barriers
from investinglab_api.schemas.backtest import BacktestIn, BacktestOut
from investinglab_api.schemas.common import ApiModel

__all__ = [
    "MAX_HORIZON",
    "MAX_MULTIPLE",
    "BarrierLabelsOut",
    "ConvictionIn",
    "ConvictionOut",
    "ConvictionSizeOut",
    "MetaEvaluationOut",
    "MetaModelOut",
]

MAX_MULTIPLE = 10.0
"""Most volatilities from the entry to a barrier a request may ask for."""
MAX_HORIZON = 250
"""Most bars from the entry to the vertical barrier a request may ask for."""

_BARRIERS = Barriers()

type OverlayRefusalCode = Literal[
    "incompatible_sizing", "insufficient_events", "unlabelable", "no_edge", "short_holdout"
]
type MetaRefusalCode = Literal["no_events", "few_events", "short_test", "purged", "one_class"]


class ConvictionIn(BacktestIn):
    """A backtest, and the barriers that label each of its signals."""

    profit_mult: float = Field(
        default=_BARRIERS.profit_mult,
        gt=0,
        le=MAX_MULTIPLE,
        description="Volatilities from the entry to the target.",
    )
    stop_mult: float = Field(
        default=_BARRIERS.stop_mult,
        gt=0,
        le=MAX_MULTIPLE,
        description="Volatilities from the entry to the stop.",
    )
    horizon: int = Field(
        default=_BARRIERS.horizon,
        ge=1,
        le=MAX_HORIZON,
        description="Bars from the entry to the vertical barrier.",
    )
    seed: int = Field(default=42, ge=0, description="Seed of the meta-model's forest.")


class BarrierLabelsOut(ApiModel):
    """What came first after each signal: the target, the stop or the time (ADR-0065)."""

    labelled: int = Field(description="Signals labelled.")
    targets: int = Field(description="Signals whose target came first.")
    stops: int = Field(description="Signals whose stop came first.")
    timeouts: int = Field(description="Signals that touched neither within the horizon.")
    warming: int = Field(description="Not labelled: no volatility yet.")
    flat: int = Field(description="Not labelled: a volatility of zero.")
    unresolved: int = Field(description="Not labelled: the horizon runs past the data.")
    right: float | None = Field(
        description="Share of the labelled signals whose trade beat its round trip."
    )
    held: float | None = Field(description="Mean bars from a signal to its first barrier.")
    profit_mult: float = Field(description="Volatilities from the entry to the target.")
    stop_mult: float = Field(description="Volatilities from the entry to the stop.")
    horizon: int = Field(description="Bars from the entry to the vertical barrier.")
    vol_window: int = Field(description="Returns the volatility of each signal is measured on.")


class MetaEvaluationOut(ApiModel):
    """How the meta-model did on the trades it did not see."""

    trades: int = Field(description="Test trades: the last ones, after an embargo.")
    selected: int = Field(description="Test trades it would take (a probability of a half).")
    taken_share: float
    accuracy: float = Field(description="Share of test trades whose outcome it called.")
    baseline: float = Field(description="Hit rate of the strategy taking every signal.")
    precision: float | None = Field(description="Hit rate of the trades it would take.")
    edge: float | None = Field(description="Its precision less the baseline.")
    p_value: float | None = Field(
        description="One-sided binomial test that its precision beats the baseline."
    )
    usable: bool
    min_edge: float = Field(description="Edge it needs.")
    alpha: float = Field(description="Level its test needs.")
    min_taken: int = Field(description="Fewest trades it must take to be judged.")


class MetaModelOut(ApiModel):
    """The meta-model, or why there is none."""

    events: int = Field(description="Labelled trades with every feature known.")
    features: list[str]
    refusal: MetaRefusalCode | None = Field(description="Why it was not trained.")
    train: int = Field(description="Trades it learned from, after the purge.")
    evaluation: MetaEvaluationOut | None


class ConvictionSizeOut(ApiModel):
    """The size of one signal of the test stretch."""

    time: date | datetime
    fraction: float = Field(description="Fraction of the capital; 0 below the floor.")


class ConvictionOut(ApiModel):
    """A strategy sized by conviction against its own sizing, out of sample."""

    definition_hash: str
    applied: bool
    refusal: OverlayRefusalCode | None = Field(description="Why it was not applied.")
    signals: int = Field(description="Entry signals: the events of the meta-model.")
    hurdle: float = Field(description="Return a trade had to beat to be right: its round trip.")
    floor: float = Field(
        description="Probability of being right at or below which a signal is not taken."
    )
    labels: BarrierLabelsOut | None
    model: MetaModelOut | None
    sizes: list[ConvictionSizeOut] = Field(description="Each test signal's size.")
    taken: int = Field(description="Test signals with a size above zero.")
    flat: BacktestOut | None = Field(description="The strategy as it is, on the test stretch.")
    sized: BacktestOut | None = Field(description="The same, sized by conviction.")
    sharpe_flat: float | None
    sharpe_sized: float | None
    improves: bool | None = Field(description="Whether the conviction raised the Sharpe ratio.")
