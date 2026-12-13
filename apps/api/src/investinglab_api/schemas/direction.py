"""The direction model over HTTP: where the price goes next, and whether it beats knowing nothing.

The request names a symbol, its bars, the horizon and the conformal error rate (ADR-0069).
The answer is the model's call on the last bar and what its out-of-sample answers are worth:

* against the majority class and persistence;
* its calibration and its conformal sets;
* the groups of features it owes its accuracy to, and what pushed its last call.

What could not be measured is ``null``, never a zero.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from investinglab.analytics.conformal import DEFAULT_ALPHA
from investinglab.analytics.direction import DEFAULT_HORIZON, DEFAULT_SEED
from investinglab.domain.time import Frequency
from investinglab_api.schemas.common import ApiModel, DateRange, FiniteFloat

__all__ = [
    "MAX_ALPHA",
    "MAX_DIRECTION_HORIZON",
    "CallCode",
    "ConformalCoverageOut",
    "ConformalOut",
    "DirectionAssessmentOut",
    "DirectionDriverOut",
    "DirectionIn",
    "DirectionOut",
    "DirectionVerdict",
    "DirectionWalkOut",
    "FeatureImportanceOut",
    "HitRateOut",
    "KeptCallOut",
    "PersistenceOut",
    "PredictionSetOut",
    "ProbabilityCalibrationOut",
]

MAX_DIRECTION_HORIZON = 60
"""Most bars ahead a request may ask about: further, there are few rows left to judge it."""
MAX_ALPHA = 0.5
"""Largest conformal error rate: above a half, a set that holds nothing is the right answer."""

type RefusalCode = Literal["few_bars", "few_rows", "one_class", "no_test"]
type DirectionVerdict = Literal["edge", "weak", "no_edge"]
type CallCode = Literal["up", "down", "both", "neither", "neutral"]
type RuleCode = Literal["conformal", "fixed_band"]


class DirectionIn(DateRange):
    """A symbol, the bars to learn from and what to call."""

    symbol: str = Field(min_length=1, description="`BTC/USDT`, `SAN.MC`...")
    horizon: int = Field(
        default=DEFAULT_HORIZON, ge=1, le=MAX_DIRECTION_HORIZON, description="Bars ahead."
    )
    alpha: FiniteFloat = Field(
        default=DEFAULT_ALPHA,
        gt=0,
        le=MAX_ALPHA,
        description="The conformal error rate: its sets should miss at most this share.",
    )
    seed: int = Field(default=DEFAULT_SEED, ge=0, description="Seed of every model and shuffle.")


class HitRateOut(ApiModel):
    """The out-of-sample hit rate against always calling the majority class."""

    observations: int = Field(description="Out-of-sample rows it was judged on.")
    accuracy: float = Field(description="Share of rows it called right.")
    low: float = Field(description="Lower end of its 95 % Wilson interval.")
    high: float = Field(description="Upper end.")
    baseline: float = Field(
        description="Hit rate of always calling the majority class (known after the fact)."
    )
    up_rate: float = Field(description="Share of rows that went up.")
    significant: bool = Field(description="Whether even the lower end beats the baseline.")
    precision_up: float = Field(description="Share of its calls up that went up.")
    recall_up: float = Field(description="Share of the rises it called.")
    f1_up: float = Field(description="The harmonic mean of the two.")


class PersistenceOut(ApiModel):
    """The model against persistence (the last move, repeated), by McNemar's paired test."""

    accuracy: float = Field(description="Hit rate of persistence on the same rows.")
    observations: int = Field(description="Rows both answered.")
    model_only: int = Field(description="Rows the model gets right and persistence wrong.")
    persistence_only: int = Field(description="Rows persistence gets right and the model wrong.")
    p_value: float = Field(description="One-sided: the model winning this many by chance.")
    beats: bool = Field(description="Whether the model hits more, beyond chance at 5 %.")


class ProbabilityCalibrationOut(ApiModel):
    """Whether its probabilities can be read as probabilities."""

    auc: float | None = Field(
        description="Chance that a rise gets a higher probability than a fall; 0.5 is none."
    )
    brier: float | None = Field(
        description="Mean squared error of the calibrated probabilities (0.25 is a coin)."
    )
    nested: bool = Field(
        description=(
            "Whether that calibration learnt from the first half and was scored on the second; "
            "if not, it was scored on what it learnt from."
        )
    )
    slope: float | None = Field(description="Platt's weight of the model's probability.")
    intercept: float | None = Field(description="Platt's constant.")


class ConformalCoverageOut(ApiModel):
    """How the conformal sets did after their calibration."""

    observations: int
    covered: float = Field(description="Share whose outcome was in the set.")
    both: float = Field(description="Share of sets with both directions: it could not tell.")
    empty: float = Field(description="Share of empty sets: unlike anything calibrated on.")
    mean_size: float = Field(description="Directions per set: the measure of usefulness.")


class ConformalOut(ApiModel):
    """The conformal threshold, and how its sets did on rows it was not calibrated on."""

    alpha: float = Field(description="The error rate asked for.")
    calibration: int = Field(description="Out-of-sample answers it was calibrated on.")
    min_probability: float = Field(description="Probability a direction needs to enter a set.")
    degenerate: bool = Field(
        description="Too few answers for the level asked: every set holds both directions."
    )
    holdout: ConformalCoverageOut | None = Field(
        description="The second half, with the threshold fixed."
    )
    adaptive_observations: int | None = Field(description="Rows the adaptive run went through.")
    adaptive_error: float | None = Field(
        description="Share of rows the adaptive run left out (it aims at alpha)."
    )


class DirectionAssessmentOut(ApiModel):
    """What its out-of-sample answers are worth."""

    verdict: DirectionVerdict = Field(
        description=(
            "`edge`: it beats the majority class beyond its interval and persistence by "
            "McNemar; `weak`: it beats the majority class, but not both; `no_edge`: a coin."
        )
    )
    hit_rate: HitRateOut
    persistence: PersistenceOut | None = Field(description="`null` without persistence's answers.")
    calibration: ProbabilityCalibrationOut
    conformal: ConformalOut | None = Field(description="`null` with too few answers.")


class DirectionWalkOut(ApiModel):
    """The stretches it was judged on, after training on everything before each."""

    folds: list[float] = Field(description="Hit rate on each stretch, in time order.")
    splits: int = Field(description="Stretches asked for.")
    usable: int = Field(description="Stretches with both outcomes to learn from.")
    gap: int = Field(description="Bars between each training window and its stretch.")
    embargo_bars: int = Field(description="Of which, bars of embargo beyond the horizon.")
    removed: int = Field(description="Training rows left out because their label reached it.")


class FeatureImportanceOut(ApiModel):
    """What its out-of-sample accuracy owes a group of correlated features."""

    features: list[str] = Field(description="The features of the group, the first naming it.")
    importance: float = Field(description="Mean accuracy lost when the group is shuffled.")
    std_error: float | None = Field(description="Its standard error between stretches.")
    p_value: float | None = Field(description="One-sided p-value of a loss above zero.")
    significant: bool = Field(description="Whether it survives Benjamini-Hochberg.")


class DirectionDriverOut(ApiModel):
    """How much one feature pushed the last call up."""

    feature: str
    contribution: float = Field(
        description="The forest's probability of a rise less that with the feature at its median."
    )


class PredictionSetOut(ApiModel):
    """The directions within the conformal threshold for the last bar."""

    up: bool
    down: bool


class KeptCallOut(ApiModel):
    """A call kept in the record of predictions, to be resolved when the bar it is about closes."""

    id: UUID = Field(description="The call in the record.")
    due: AwareDatetime = Field(
        description=(
            "When the bar it is about can first have closed: exact in a market that never "
            "closes, the earliest it can be otherwise. The worker resolves it then."
        )
    )
    new: bool = Field(
        description=(
            "`false` if this bar had been called before by the same model at the same horizon: "
            "the first call is the one kept."
        )
    )


class DirectionOut(ApiModel):
    """The direction model on a symbol: its call on the last bar and what it is worth."""

    symbol: str
    frequency: Frequency
    horizon: int = Field(description="Bars ahead.")
    first: date | datetime = Field(description="The first bar it was given.")
    last: date | datetime = Field(description="The last one: the bar it calls.")
    bars: int = Field(description="Bars it was given.")
    rows: int = Field(description="Rows with every feature and the outcome known.")
    adjusted: bool = Field(description="Whether its prices were adjusted for dividends and splits.")
    volume: bool = Field(description="Whether it read the volume (only when every bar has one).")
    features: list[str] = Field(description="The features it reads, in order.")
    refusal: RefusalCode | None = Field(description="Why it was not trained; `null` if it was.")
    call: CallCode | None = Field(
        description=(
            "What it says about the last bar: `up`, `down`, `both` or `neither` (its conformal "
            "set), `neutral` (within the band around a half); `null` if it could not call it."
        )
    )
    probability: float | None = Field(description="Its calibrated probability of a rise.")
    raw_probability: float | None = Field(description="The ensemble's, before the calibration.")
    rule: RuleCode | None = Field(description="What decided the call.")
    prediction_set: PredictionSetOut | None = Field(description="Under the conformal rule.")
    assessment: DirectionAssessmentOut | None = Field(description="`null` if nothing was judged.")
    walk_forward: DirectionWalkOut | None
    importance: list[FeatureImportanceOut] = Field(
        description="The groups that matter most, first."
    )
    drivers: list[DirectionDriverOut] = Field(
        description="The features that pushed the last call most."
    )
    kept: KeptCallOut | None = Field(
        default=None,
        description=(
            "Its call on the latest bar as the record keeps it, to be resolved when due "
            "(ADR-0070); `null` for a call on the past, without a call or without a database."
        ),
    )
