"""The record of predictions over HTTP: every call of the direction model and what it is worth.

A call on the latest bar is kept when a direction job makes it, and the worker resolves it on
the bar ``horizon`` bars later (ADR-0070, ADR-0071). Here the owner reads them back:

* the history: each call as it was made, with its outcome once final;
* the track record: the hits of the calls that do not overlap against what each promised,
  the coverage of their conformal sets and whether the model drifted.

What could not be measured is ``null``, never a zero.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from investinglab.domain.time import Frequency
from investinglab_api.schemas.common import ApiModel
from investinglab_api.schemas.direction import CallCode, DirectionVerdict, PredictionSetOut

__all__ = [
    "MAX_HISTORY",
    "DriftCode",
    "FollowedCallsOut",
    "LiveCoverageOut",
    "LiveHitsOut",
    "LiveSkillOut",
    "OutcomeCode",
    "PredictionCallOut",
    "PredictionHistoryOut",
    "PredictionOutcomeOut",
    "ReliabilityBandOut",
    "SymbolHitsOut",
    "TrackRecordOut",
    "TrackWindowOut",
    "VerdictHitsOut",
]

MAX_HISTORY = 500
"""Most calls one history answer lists."""

type OutcomeCode = Literal["pending", "resolved", "gap", "lost"]
type DriftCode = Literal["insufficient", "ok", "watch", "drift"]


class PredictionOutcomeOut(ApiModel):
    """How a call turned out, once its bar closed."""

    status: OutcomeCode = Field(
        description=(
            "`pending`: its bar has not closed yet, or the source has not served it; "
            "`resolved`: it has an outcome; `gap`: its bar is missing (a later bar's close is "
            "not it); `lost`: the series no longer holds the bar called."
        )
    )
    target: date | datetime | None = Field(description="The bar it is about, once seen.")
    start: float | None = Field(description="Close of the bar called, in the series resolved on.")
    end: float | None = Field(description="Close of the bar it is about.")
    change: float | None = Field(description="Return from one to the other.")
    up: bool | None = Field(description="Whether it rose (a tie is not a rise).")
    revised: bool = Field(description="The bar called closes differently now than when called.")
    hit: bool | None = Field(description="Whether an up or down call was right.")
    covered: bool | None = Field(description="Whether its conformal set held what happened.")


class PredictionCallOut(ApiModel):
    """A call of the direction model, as it was made, and its outcome."""

    id: UUID
    symbol: str
    frequency: Frequency
    horizon: int = Field(description="Bars ahead.")
    model: str = Field(description="Name of the model that called it.")
    bar: date | datetime = Field(description="The bar called: the latest when it was made.")
    close: float = Field(description="Its close when called.")
    call: CallCode = Field(description="What it said: up, down, or an abstention.")
    probability: float = Field(description="Its calibrated probability of a rise.")
    verdict: DirectionVerdict = Field(description="What its out-of-sample hit rate said of it.")
    promised: float = Field(description="That hit rate: what its up or down calls should hit.")
    prediction_set: PredictionSetOut | None = Field(description="Its conformal set, if any.")
    alpha: float | None = Field(description="The error rate of that set.")
    made_at: AwareDatetime = Field(description="When it was called.")
    recorded_at: AwareDatetime = Field(description="When the record received it.")
    due: AwareDatetime = Field(
        description="When the bar it is about can first have closed (exact if it never closes)."
    )
    outcome: PredictionOutcomeOut


class PredictionHistoryOut(ApiModel):
    """The owner's calls, the latest first."""

    total: int = Field(description="Calls in the record (of the symbol, if one was asked).")
    calls: list[PredictionCallOut] = Field(description="The latest of them, newest first.")


class LiveHitsOut(ApiModel):
    """The hits of the calls that do not overlap, against what each promised."""

    calls: int = Field(description="Independent up or down calls resolved.")
    hits: int = Field(description="Those that were right.")
    rate: float = Field(description="Share that were right.")
    low: float = Field(description="Lower end of its 95 % Wilson interval.")
    high: float = Field(description="Upper end.")
    promised: float = Field(description="Mean hit rate they promised.")
    gap: float = Field(description="The rate less the promise: below zero, it fell short.")
    p_value: float = Field(
        description="Chance of so few hits, or fewer, had each kept its promise."
    )


class LiveCoverageOut(ApiModel):
    """How often the conformal sets held the outcome, against ``1 - alpha``."""

    calls: int = Field(description="Independent calls with a set, resolved.")
    covered: int = Field(description="Those whose set held the outcome.")
    rate: float = Field(description="Share covered.")
    low: float = Field(description="Lower end of its 95 % Wilson interval.")
    high: float = Field(description="Upper end.")
    promised: float = Field(description="Mean coverage guaranteed (1 - alpha).")
    gap: float = Field(description="The rate less the guarantee.")
    p_value: float = Field(description="Chance of so few covered, or fewer, had each kept it.")


class VerdictHitsOut(ApiModel):
    """The live hits of the calls made under one verdict."""

    verdict: DirectionVerdict
    hits: LiveHitsOut


class SymbolHitsOut(ApiModel):
    """The live hits of one symbol's calls."""

    symbol: str
    hits: LiveHitsOut


class TrackWindowOut(ApiModel):
    """The live hits in a stretch of consecutive calls."""

    first: AwareDatetime = Field(description="When its first call was made.")
    last: AwareDatetime = Field(description="When its last one was.")
    hits: LiveHitsOut


class LiveSkillOut(ApiModel):
    """The probabilities of the live calls against the base rate their market had shown."""

    calls: int = Field(description="Resolved calls that do not overlap, abstentions included.")
    brier: float = Field(description="Mean squared error of their probabilities: 0.25 is a coin.")
    reference: float = Field(
        description="The same of the base rate of rises each market had shown before the call "
        "(Laplace's rule: one half before the first)."
    )
    skill: float | None = Field(
        description="`1 - brier / reference`: the share of the reference's error removed; "
        "negative when worse; `null` when the reference made no error."
    )
    mean_difference: float = Field(
        description="Mean of the reference's squared error minus the model's."
    )
    statistic: float | None = Field(
        description="Diebold-Mariano's statistic of that mean (Student-t); `null` with fewer "
        "than two calls or no variation."
    )
    p_value: float | None = Field(
        description="One-sided: the chance of so large a mean if the model were no better than "
        "the reference."
    )


class ReliabilityBandOut(ApiModel):
    """The calls whose probability of a rise fell in one band, and how often the bar rose."""

    low: float = Field(description="Lower edge of the band (included).")
    high: float = Field(description="Upper edge (excluded, but for the last band).")
    calls: int = Field(description="Calls in it.")
    mean_probability: float = Field(description="Their mean probability of a rise.")
    frequency: float = Field(description="How often the bar rose.")
    frequency_low: float = Field(description="Lower end of its Wilson 95 % interval.")
    frequency_high: float = Field(description="Upper end.")


class FollowedCallsOut(ApiModel):
    """What following the decided calls returned, gross, against holding long."""

    calls: int = Field(description="Decided calls that do not overlap.")
    followed: float = Field(
        description="Mean return per call of following them: long on up, short on down."
    )
    followed_statistic: float | None = Field(description="Student-t of that mean against 0.")
    followed_p_value: float | None = Field(description="One-sided: the chance of so large a mean.")
    held: float = Field(description="Mean return per call of holding long over the same spans.")
    excess: float = Field(description="Mean of following minus holding.")
    excess_statistic: float | None = Field(description="Paired Student-t of that mean against 0.")
    excess_p_value: float | None = Field(description="One-sided: the chance of so large a mean.")
    break_even: float | None = Field(
        description="Cost per call, as a fraction of the position, at which following returns "
        "nothing; `null` when it does not pay before costs."
    )


class TrackRecordOut(ApiModel):
    """What the owner's live calls are worth."""

    symbol: str | None = Field(description="The symbol asked for; `null` for every call.")
    recorded: int = Field(description="Calls recorded.")
    pending: int = Field(description="Waiting for the bar they are about.")
    resolved: int = Field(description="With an outcome.")
    gaps: int = Field(description="Whose bar is missing.")
    lost: int = Field(description="Whose bar called is no longer in its series.")
    revised: int = Field(description="Resolved calls whose bar called closes differently now.")
    decided: int = Field(description="Resolved calls up or down, overlapping included.")
    abstained: int = Field(description="Resolved calls that were neither up nor down.")
    hits: LiveHitsOut | None = Field(description="`null` until an up or down call is resolved.")
    coverage: LiveCoverageOut | None = Field(
        description="`null` until a call with a conformal set is resolved."
    )
    drift: DriftCode = Field(
        description=(
            "`insufficient`: fewer than `min_calls` independent calls; `ok`: within chance of "
            "the promise; `watch`: below it beyond chance at `watch_level`; `drift`: at "
            "`drift_level`."
        )
    )
    undercovers: bool | None = Field(
        description="Whether the sets cover less than promised beyond chance at `watch_level`."
    )
    min_calls: int = Field(description="Independent calls needed before judging the drift.")
    watch_level: float = Field(description="Significance of `watch`.")
    drift_level: float = Field(description="Significance of `drift`.")
    by_verdict: list[VerdictHitsOut] = Field(description="The hits by the verdict when called.")
    by_symbol: list[SymbolHitsOut] = Field(description="The hits by symbol, most calls first.")
    windows: list[TrackWindowOut] = Field(description="The hits over time.")
    skill: LiveSkillOut | None = Field(description="`null` until a call is resolved.")
    reliability: list[ReliabilityBandOut] = Field(
        description="The probabilities by band of a fifth, empty bands left out."
    )
    followed: FollowedCallsOut | None = Field(
        description="`null` until an up or down call is resolved."
    )
