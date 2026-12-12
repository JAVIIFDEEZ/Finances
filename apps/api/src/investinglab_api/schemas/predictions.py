"""The prediction record over HTTP: each live call of the direction model and what they are worth.

A call is written down when it is made, before its outcome exists, and resolved by the
worker when the bar it is about has closed (ADR-0070, ADR-0071). The answer lists the
owner's calls with their outcomes and the track record of the resolved ones: hits against
what each call promised, conformal coverage and drift, on the calls that do not overlap.

What could not be measured is ``null``, never a zero.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from investinglab.domain.time import Frequency
from investinglab_api.schemas.common import ApiModel
from investinglab_api.schemas.direction import CallCode, DirectionVerdict, PredictionSetOut

__all__ = [
    "PredictionCallOut",
    "PredictionRecordOut",
    "PredictionStatusCode",
    "ShortfallOut",
    "TrackRecordOut",
    "TrackSplitOut",
    "TrackWindowOut",
]

type PredictionStatusCode = Literal["pending", "resolved", "gap", "lost"]
type DriftCode = Literal["insufficient", "ok", "watch", "drift"]


class PredictionCallOut(ApiModel):
    """A call as it was made, and how it turned out."""

    id: UUID
    symbol: str
    frequency: Frequency
    horizon: int = Field(description="Bars ahead.")
    model: str = Field(description="The model that called it.")
    bar: date | datetime = Field(description="The bar called: the last one it was fitted on.")
    close: float = Field(description="Its close when called (adjusted, if the series is).")
    call: CallCode = Field(description="What the model said, abstentions included.")
    probability: float = Field(description="Its calibrated probability of a rise.")
    verdict: DirectionVerdict = Field(description="What its out-of-sample hit rate said of it.")
    promised: float = Field(
        description="That out-of-sample hit rate: what its decided calls should hit."
    )
    prediction_set: PredictionSetOut | None = Field(description="Under the conformal rule.")
    alpha: float | None = Field(description="The conformal error rate of that set.")
    made_at: datetime = Field(description="When the call was made.")
    recorded_at: datetime = Field(description="When the record kept it.")
    status: PredictionStatusCode = Field(
        description=(
            "`pending` until the bar it is about closes; then `resolved`, or `gap` if that bar "
            "is missing, or `lost` if the bar called is no longer in its series."
        )
    )
    due: datetime | None = Field(
        description="Pending: the earliest moment the bar it is about can have closed."
    )
    target: date | datetime | None = Field(description="The bar it is about, once seen.")
    start: float | None = Field(description="Close of the bar called, when it was resolved.")
    end: float | None = Field(description="Close of the bar it is about.")
    change: float | None = Field(description="Return from one to the other.")
    revised: bool = Field(description="The bar called closes differently now than when called.")
    hit: bool | None = Field(description="Whether it was right; `null` if it abstained.")
    covered: bool | None = Field(
        description="Whether its conformal set held what happened; `null` without a set."
    )


class ShortfallOut(ApiModel):
    """Hits against what each call promised (an exact Poisson-binomial test)."""

    trials: int = Field(description="Calls measured: the decided ones that do not overlap.")
    successes: int = Field(description="Those that were right.")
    rate: float = Field(description="Share that were right.")
    low: float = Field(description="Lower end of its 95 % Wilson interval.")
    high: float = Field(description="Upper end.")
    expected: float = Field(description="The mean promise: the rate they should have shown.")
    gap: float = Field(description="The rate less the promise: below zero, it fell short.")
    p_value: float = Field(
        description="Chance of so few hits, or fewer, if each call kept its promise."
    )


class TrackSplitOut(ApiModel):
    """The hits of one group of calls."""

    key: str = Field(description="The verdict or the symbol.")
    hits: ShortfallOut


class TrackWindowOut(ApiModel):
    """The hits of the calls made in one stretch of time."""

    first: datetime = Field(description="When its first call was made.")
    last: datetime = Field(description="When its last one was.")
    hits: ShortfallOut


class TrackRecordOut(ApiModel):
    """What the live calls are worth, on the calls whose spans do not overlap."""

    recorded: int = Field(description="Calls recorded.")
    pending: int = Field(description="Waiting for the bar they are about.")
    resolved: int = Field(description="With an outcome.")
    gaps: int = Field(description="Whose bar is missing.")
    lost: int = Field(description="Whose bar called is no longer in its series.")
    revised: int = Field(description="Resolved calls whose bar called closes differently now.")
    decided: int = Field(description="Resolved calls up or down, overlapping included.")
    abstained: int = Field(description="Resolved calls that were not up or down.")
    hits: ShortfallOut | None = Field(description="`null` until a decided call is resolved.")
    coverage: ShortfallOut | None = Field(
        description="The conformal sets against `1 - alpha`; `null` until one is resolved."
    )
    drift: DriftCode = Field(
        description=(
            "`insufficient` below ten independent decided calls; `drift` if the hits fall "
            "short of the promise with p < 0.01, `watch` with p < 0.05, `ok` otherwise."
        )
    )
    undercovers: bool | None = Field(
        description="Whether the conformal sets miss more than `alpha` with p < 0.05."
    )
    by_verdict: list[TrackSplitOut]
    by_symbol: list[TrackSplitOut]
    windows: list[TrackWindowOut] = Field(description="The hits over time, oldest first.")


class PredictionRecordOut(ApiModel):
    """The owner's calls, in the order they were made, and their track record."""

    calls: list[PredictionCallOut]
    track_record: TrackRecordOut
