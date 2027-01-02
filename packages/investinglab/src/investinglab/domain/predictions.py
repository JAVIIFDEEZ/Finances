"""Each call of the direction model, how it turned out bars later, and the live record (ADR-0070).

CryptoWorld's ``track_predictions``. Out of sample, a model is judged on bars it did not train
on, but chosen by someone who could see them all. The only measure free of that is the live
one: the call is written down when it is made, before its outcome exists, and resolved when
the bar it is about has closed (delayed labelling). Then the record says whether the model
hits as often as it promised.

* :class:`PredictionRecord`: a call, immutable from the moment it is made: the bar, its
  close, what the model said (abstentions included), what it promised and the conformal set.
  :func:`record_call` writes it from a :class:`~investinglab.analytics.direction.DirectionModel`
  and the closes it was fitted on; :func:`forecast` fits that model on a price series and
  writes down its call on the last bar (:class:`DirectionForecast`).
* :func:`resolve`: the outcome **exactly** ``horizon`` bars after the bar called, with both
  closes taken from the same series (:func:`outcome_closes`): the label the model learnt to
  call (``close[t + h] > close[t]``). A bar that is not there yet leaves the call pending; one
  that is missing leaves it with a gap, never with the close of a later bar.
  :attr:`PredictionRecord.due` says when to look first and :func:`retry_at` when to look
  again at the calls still pending after it.
* :func:`track_record`: what the resolved calls are worth, on the calls whose spans do not
  overlap: the hit rate of the decided calls against what each promised, by verdict and by
  symbol, the coverage of the conformal sets against ``1 - alpha``, a drift status from an
  exact test and the hit rate over time.

What Finances does differently:

* **The bar it resolves on is the one the call is about.** CryptoWorld resolves at the moment
  of the call plus ``horizon`` intervals and takes the first bar that **opens** at or after it:
  any call made after a bar opened is resolved ``horizon + 1`` bars later, on a bar the model
  was not asked about, and often on a bar still in progress. Here the target is the bar
  ``horizon`` bars after the one called (in a market that never closes, the one
  ``horizon`` periods later, or a gap), and only finished bars are called and resolved: a
  call made before its bar closed is refused.
* **Both closes come from the same series.** CryptoWorld compares a close fetched when it
  resolves with one fetched when it called: a price adjusted in between (a dividend, a
  split) becomes a return that never happened. The close called on is kept to flag revisions.
* **Every call is recorded, abstentions included.** CryptoWorld keeps only calls up or down,
  and only one pending per symbol: the conformal sets cannot be checked, and which calls make
  it to the record depends on when someone looked. Here each bar has at most one record per
  model and horizon, and its key says so.
* **Drift is a test, not a gap.** Fixed gaps from ten outcomes on flag luck as drift with few
  outcomes and miss real drift with many: the hits are tested against what each call promised
  (an exact Poisson-binomial), on calls that do not overlap.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Final

import numpy as np
import pandas as pd

from investinglab.analytics.conformal import DEFAULT_ALPHA
from investinglab.analytics.direction import (
    DEFAULT_HORIZON,
    DEFAULT_SEED,
    Call,
    Verdict,
    fit_direction,
)
from investinglab.analytics.monitoring import Shortfall, independent, shortfall
from investinglab.analytics.scoring import (
    BrierSkill,
    FollowedCalls,
    ReliabilityBin,
    base_rates,
    brier_skill,
    follow,
    reliability,
)
from investinglab.domain.errors import DomainError
from investinglab.domain.time import Frequency

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence
    from datetime import datetime

    from investinglab.analytics.conformal import PredictionSet
    from investinglab.analytics.direction import DirectionModel
    from investinglab.domain.series import PriceSeries

__all__ = [
    "DRIFT_LEVEL",
    "GIVE_UP",
    "MIN_CALLS",
    "RETRY_MAX",
    "RETRY_MIN",
    "WATCH_LEVEL",
    "WINDOWS",
    "DirectionForecast",
    "DriftStatus",
    "PredictionRecord",
    "Resolution",
    "Status",
    "TrackRecord",
    "Window",
    "covered",
    "forecast",
    "hit",
    "outcome_closes",
    "record_call",
    "resolve",
    "retry_at",
    "track_record",
]

MIN_CALLS: Final = 10
"""Independent decided calls below which there is no drift status: too few to tell."""
WATCH_LEVEL: Final = 0.05
"""One-sided p-value below which the hits fall short of the promise: watch it."""
DRIFT_LEVEL: Final = 0.01
"""Below this, they fall short beyond doubt: the model no longer does what it promised."""
WINDOWS: Final = 8
"""Stretches the hit rate over time is cut into."""
RETRY_MIN: Final = timedelta(minutes=15)
"""Shortest wait before looking again at a call still pending after it was due."""
RETRY_MAX: Final = timedelta(days=1)
"""Longest one: a call overdue for days is looked at once a day."""
GIVE_UP: Final = timedelta(days=90)
"""Overdue for longer, a call is no longer looked at by itself: the next call of its owner
looks at it again. Its source has not served the bar it is about for three months."""
_REVISION: Final = 1e-9
"""Relative difference between two closes of the same bar above which it was revised."""


class Status(StrEnum):
    """Where a call stands."""

    PENDING = "pending"
    """The series does not reach the bar it is about yet."""
    RESOLVED = "resolved"
    """The bar it is about has closed: the call has an outcome."""
    GAP = "gap"
    """The bar it is about is missing, or has no close: it has no outcome, and a later bar's
    close is not it."""
    LOST = "lost"
    """The series no longer holds the bar called, or its close."""


class DriftStatus(StrEnum):
    """What the live hits say of the promise."""

    INSUFFICIENT = "insufficient"
    """Fewer than :data:`MIN_CALLS` independent decided calls resolved."""
    OK = "ok"
    """The hits are within what chance allows below the promise."""
    WATCH = "watch"
    """Below the promise beyond chance at 5 %."""
    DRIFT = "drift"
    """Below the promise beyond chance at 1 %."""


@dataclass(frozen=True, slots=True)
class PredictionRecord:
    """A call of the direction model, as it was made.

    Attributes:
        symbol: What was called.
        frequency: Its bars.
        horizon: Bars ahead.
        bar: Label of the bar called (its open time, or its session), as in its series.
        close: Its close when called.
        call: What the model said: up, down, or an abstention.
        probability: Its calibrated probability of a rise.
        verdict: What its out-of-sample hit rate said of it.
        promised: That out-of-sample hit rate: what its decided calls should hit.
        made_at: When the call was made (with time zone); for a bar with a time, after it
            closed.
        continuous: Whether the market never closes: then the bar it is about is exactly
            ``horizon`` periods later, and a missing one is a gap.
        prediction_set: Its conformal set, under the conformal rule.
        alpha: The conformal error rate of that set.
        model: Name of the model, to keep calls of different models apart.
    """

    symbol: str
    frequency: Frequency
    horizon: int
    bar: pd.Timestamp
    close: float
    call: Call
    probability: float
    verdict: Verdict
    promised: float
    made_at: datetime
    continuous: bool = False
    prediction_set: PredictionSet | None = None
    alpha: float | None = None
    model: str = "direction"

    def __post_init__(self) -> None:
        problems = []
        if not self.symbol:
            problems.append("the symbol is empty")
        if self.horizon < 1:
            problems.append(f"the horizon must be one bar or more, got {self.horizon}")
        if not (math.isfinite(self.close) and self.close > 0):
            problems.append(f"the close must be finite and positive, got {self.close}")
        for name, value in (("probability", self.probability), ("promised", self.promised)):
            if not (math.isfinite(value) and 0.0 <= value <= 1.0):
                problems.append(f"the {name} must be in [0, 1], got {value}")
        if self.frequency.is_intraday != (self.bar.tzinfo is not None):
            problems.append(
                "an intraday bar is labelled by its open time with a time zone, a longer one "
                "by its session without one (ADR-0007)"
            )
        if self.made_at.tzinfo is None or self.made_at.utcoffset() is None:
            problems.append("made_at must have a time zone")
        elif self.bar.tzinfo is not None and self.made_at < self.bar + (
            _period(self.frequency) or pd.Timedelta(0)
        ):
            problems.append("the call was made before the bar called closed")
        if (self.prediction_set is None) != (self.alpha is None):
            problems.append("a conformal set goes with its alpha, and only with it")
        if self.alpha is not None and not 0.0 < self.alpha < 1.0:
            problems.append(f"alpha must be in (0, 1), got {self.alpha}")
        if self.prediction_set is not None and _set_call(self.prediction_set) is not self.call:
            problems.append(f"the call {self.call} is not what its conformal set says")
        if problems:
            raise DomainError(f"invalid prediction record: {'; '.join(problems)}")

    @property
    def key(self) -> tuple[str, Frequency, int, str, pd.Timestamp]:
        """What makes it unique: one call per bar, model and horizon."""
        return (self.symbol, self.frequency, self.horizon, self.model, self.bar)

    @property
    def series(self) -> tuple[str, Frequency, int, str]:
        """The calls it is compared with when they overlap: same symbol, bars and horizon."""
        return (self.symbol, self.frequency, self.horizon, self.model)

    @property
    def decided(self) -> bool:
        """Whether it said up or down."""
        return self.call in (Call.UP, Call.DOWN)

    @property
    def target(self) -> pd.Timestamp | None:
        """The bar it is about, if the market never closes and its bars are evenly spaced."""
        period = _period(self.frequency)
        if not self.continuous or period is None:
            return None
        return self.bar + self.horizon * period

    @property
    def due(self) -> datetime:
        """When the bar it is about can first have closed, in UTC.

        Exact when the market never closes and its bars are evenly spaced: the close of
        :attr:`target`. Otherwise a lower bound: ``horizon`` of the shortest gaps its bars can
        have after the bar called (a weekend or a holiday only pushes the bar later). A daily
        or longer bar is taken to close when its day ends in UTC, when every market's session
        of that day is over.
        """
        target = self.target
        period = _period(self.frequency)
        if target is not None and period is not None:
            end = target + period
        else:
            spacing = self.frequency.min_spacing
            earliest = self.bar + self.horizon * spacing
            end = earliest + (spacing if self.frequency.is_intraday else pd.Timedelta(days=1))
        if end.tzinfo is None:
            end = end.tz_localize(UTC)
        return end.to_pydatetime()


@dataclass(frozen=True, slots=True)
class Resolution:
    """How a call turned out.

    Attributes:
        status: Pending, resolved, a gap, or lost.
        target: The bar it is about, once seen.
        start: Close of the bar called, in the series it was resolved on.
        end: Close of the bar it is about.
        revised: The bar called closes differently now than when it was called.
    """

    status: Status
    target: pd.Timestamp | None = None
    start: float | None = None
    end: float | None = None
    revised: bool = False

    @property
    def up(self) -> bool | None:
        """Whether it went up, as the label the model learnt (a tie is not a rise)."""
        if self.start is None or self.end is None:
            return None
        return self.end > self.start

    @property
    def change(self) -> float | None:
        """Return from the bar called to the bar it is about."""
        if self.start is None or self.end is None:
            return None
        return self.end / self.start - 1.0


@dataclass(frozen=True, slots=True)
class Window:
    """The decided calls made in a stretch of time, and how many hit.

    Attributes:
        first: When its first call was made.
        last: When its last one was.
        result: Its hits against what they promised.
    """

    first: datetime
    last: datetime
    result: Shortfall


@dataclass(frozen=True, slots=True)
class TrackRecord:
    """What the live calls are worth.

    Every rate is measured on the calls whose spans do not overlap within their series:
    calls on consecutive bars share most of their returns and are not independent trials.

    Attributes:
        recorded: Calls recorded.
        pending: Waiting for the bar they are about.
        resolved: With an outcome.
        gaps: Whose bar is missing.
        lost: Whose bar called is no longer in its series.
        revised: Resolved calls whose bar called closes differently now.
        decided: Resolved calls up or down, overlapping included.
        abstained: Resolved calls that were not up or down.
        hits: The decided calls that do not overlap, against what each promised.
        coverage: The conformal calls that do not overlap, against ``1 - alpha``.
        by_verdict: ``hits`` split by the verdict of the model when it called.
        by_symbol: ``hits`` split by symbol.
        windows: ``hits`` over time, in stretches of as many calls each.
        skill: The probabilities of the resolved calls that do not overlap, abstentions
            included, against the base rate of rises their market had shown before each
            (:func:`~investinglab.analytics.scoring.base_rates`); ``None`` without them.
        reliability: Those probabilities by band, against how often the bar rose.
        followed: What following the decided calls that do not overlap returned, gross,
            against holding long over the same spans; ``None`` without them.
    """

    recorded: int
    pending: int
    resolved: int
    gaps: int
    lost: int
    revised: int
    decided: int
    abstained: int
    hits: Shortfall | None
    coverage: Shortfall | None
    by_verdict: tuple[tuple[Verdict, Shortfall], ...]
    by_symbol: tuple[tuple[str, Shortfall], ...]
    windows: tuple[Window, ...]
    skill: BrierSkill | None = None
    reliability: tuple[ReliabilityBin, ...] = ()
    followed: FollowedCalls | None = None

    @property
    def drift(self) -> DriftStatus:
        """Whether the hits fall short of the promise beyond chance."""
        if self.hits is None or self.hits.trials < MIN_CALLS:
            return DriftStatus.INSUFFICIENT
        if self.hits.below(DRIFT_LEVEL):
            return DriftStatus.DRIFT
        if self.hits.below(WATCH_LEVEL):
            return DriftStatus.WATCH
        return DriftStatus.OK

    @property
    def undercovers(self) -> bool | None:
        """Whether the conformal sets miss more than ``alpha`` beyond chance at 5 %."""
        return None if self.coverage is None else self.coverage.below(WATCH_LEVEL)


@dataclass(frozen=True, slots=True)
class DirectionForecast:
    """A direction model fitted on a symbol's bars, and its call on the last one (ADR-0069).

    Attributes:
        symbol: What it was fitted on.
        frequency: Its bars.
        first: The first bar it was given.
        last: The last one: the bar it calls.
        bars: Bars it was given.
        adjusted: Whether its prices were adjusted for dividends and splits.
        volume: Whether it read the volume (only when every bar has one).
        model: The model, what it is worth and its call, or why there is none.
        record: The call as the record keeps it; ``None`` if the model made none, or if the
            bars stop before the last one available: a call on the past is a backtest.
    """

    symbol: str
    frequency: Frequency
    first: pd.Timestamp
    last: pd.Timestamp
    bars: int
    adjusted: bool
    volume: bool
    model: DirectionModel
    record: PredictionRecord | None


def forecast(
    series: PriceSeries,
    *,
    horizon: int = DEFAULT_HORIZON,
    alpha: float = DEFAULT_ALPHA,
    seed: int = DEFAULT_SEED,
    made_at: datetime | None = None,
    name: str = "direction",
) -> DirectionForecast:
    """Fit the direction model on a price series and write down its call on the last bar.

    The prices are those a holder earns: adjusted, like the backtest's, when the series has
    adjusted closes, so that a dividend is not a fall. The volume is read only when every
    bar has one: a volume missing on some bars would leave their rows out, not inform them.

    Args:
        series: The bars, finished ones only, with highs and lows.
        horizon: Bars ahead.
        alpha: The conformal error rate.
        seed: Seed of every model and shuffle.
        made_at: When the call is made, if the last bar is the latest one finished; without
            it nothing is recorded.
        name: Name of the model in the record.

    Returns:
        The model, its call and the call as the record keeps it.

    Raises:
        DomainError: A series without highs or lows, a horizon below one or an ``alpha``
            outside (0, 1).
        ImportError: Without scikit-learn (the ``ml`` extra).
    """
    bars = series.adjusted_bars()
    problems = [f"no {column}s" for column in ("high", "low") if column not in bars.columns]
    if horizon < 1:
        problems.append(f"a horizon of {horizon} bars (one or more)")
    if not (math.isfinite(alpha) and 0.0 < alpha < 1.0):
        problems.append(f"an alpha of {alpha} (between 0 and 1)")
    if problems:
        raise DomainError(f"the direction model cannot be fitted: {'; '.join(problems)}")
    close = outcome_closes(series)
    volume = bars["volume"] if "volume" in bars.columns else None
    if volume is not None and not bool((volume > 0).all()):
        volume = None
    model = fit_direction(
        close, bars["high"], bars["low"], volume, horizon=horizon, alpha=alpha, seed=seed
    )
    record = (
        None
        if made_at is None
        else record_call(
            model,
            close,
            symbol=series.symbol,
            frequency=series.frequency,
            made_at=made_at,
            continuous=series.instrument.schedule.never_closes,
            name=name,
        )
    )
    return DirectionForecast(
        symbol=series.symbol,
        frequency=series.frequency,
        first=pd.Timestamp(bars.index[0]),
        last=pd.Timestamp(bars.index[-1]),
        bars=len(bars),
        adjusted="adj_close" in bars.columns,
        volume=volume is not None,
        model=model,
        record=record,
    )


def record_call(
    model: DirectionModel,
    close: pd.Series,
    *,
    symbol: str,
    frequency: Frequency,
    made_at: datetime,
    continuous: bool = False,
    name: str = "direction",
) -> PredictionRecord | None:
    """Write down the call of a direction model on the last bar it was fitted on.

    Args:
        model: The model, fitted on ``close``.
        close: The closes it was fitted on: the last one is the bar called.
        symbol: What was called.
        frequency: Its bars.
        made_at: When.
        continuous: Whether the market never closes.
        name: Name of the model.

    Returns:
        The record; ``None`` if the model made no call.
    """
    assessment = model.assessment
    if model.call is None or model.probability is None or assessment is None or close.empty:
        return None
    threshold = assessment.threshold
    found, alpha = (
        (model.prediction_set, threshold.alpha)
        if model.prediction_set is not None and threshold is not None
        else (None, None)
    )
    return PredictionRecord(
        symbol=symbol,
        frequency=frequency,
        horizon=model.horizon,
        bar=pd.Timestamp(close.index[-1]),
        close=float(close.iloc[-1]),
        call=model.call,
        probability=model.probability,
        verdict=assessment.verdict,
        promised=assessment.accuracy,
        made_at=made_at,
        continuous=continuous,
        prediction_set=found,
        alpha=alpha,
        model=name,
    )


def outcome_closes(series: PriceSeries) -> pd.Series:
    """The closes a call is made and resolved on: those a holder earns.

    Adjusted for dividends and splits when the series has adjusted closes, like the bars
    :func:`forecast` fits the model on, so that the outcome is the label it learnt.
    """
    return series.adjusted_bars()["close"]


def retry_at(records: Iterable[PredictionRecord], now: datetime) -> datetime | None:
    """When to look again at calls that were due and are still pending.

    Each waits a bar, and longer the longer it is overdue (an eighth of the delay so far),
    between :data:`RETRY_MIN` and :data:`RETRY_MAX`: a market closed for the weekend costs a
    few looks, not one per minute. A call overdue for longer than :data:`GIVE_UP` is left out.

    Args:
        records: The calls still pending.
        now: When they were looked at (with time zone).

    Returns:
        The earliest instant one of them should be looked at again; ``None`` if none should.
    """
    found: list[datetime] = []
    for record in records:
        overdue = now - record.due
        if overdue < timedelta(0) or overdue > GIVE_UP:
            continue
        spacing = record.frequency.min_spacing.to_pytimedelta()
        found.append(now + min(max(spacing, overdue / 8, RETRY_MIN), RETRY_MAX))
    return min(found, default=None)


def resolve(record: PredictionRecord, close: pd.Series) -> Resolution:
    """The outcome of a call, from finished bars only.

    Args:
        record: The call.
        close: Closes of its symbol on its bars, finished ones only, from the bar called on.

    Returns:
        Pending until the bar it is about is in ``close``; then resolved, or a gap if that
        bar is missing or has no close; lost if ``close`` no longer holds the bar called.

    Raises:
        DomainError: An index that is not increasing or has duplicates.
    """
    index = pd.DatetimeIndex(close.index)
    if not (index.is_monotonic_increasing and index.is_unique):
        raise DomainError("the closes must be in time order, without repeated bars")
    values = close.to_numpy(dtype=np.float64)
    called = _position(index, record.bar)
    if called < 0 or not math.isfinite(values[called]):
        return Resolution(Status.LOST)
    status, target, position = _locate(record, index, called)
    if position is None:
        return Resolution(status, target=target)
    start, end = float(values[called]), float(values[position])
    if not math.isfinite(end):
        return Resolution(Status.GAP, target=target)
    return Resolution(
        Status.RESOLVED,
        target=target,
        start=start,
        end=end,
        revised=abs(start - record.close) > _REVISION * record.close,
    )


def _locate(
    record: PredictionRecord, index: pd.DatetimeIndex, called: int
) -> tuple[Status, pd.Timestamp | None, int | None]:
    """The bar a call is about and its position, or why it has none."""
    expected = record.target
    if expected is None:
        position = called + record.horizon
        if position >= len(index):
            return Status.PENDING, None, None
        return Status.RESOLVED, pd.Timestamp(index[position]), position
    position = _position(index, expected)
    if position >= 0:
        return Status.RESOLVED, expected, position
    if index[-1] > expected:
        return Status.GAP, expected, None
    return Status.PENDING, None, None


def hit(record: PredictionRecord, resolution: Resolution) -> bool | None:
    """Whether a decided call was right; ``None`` if it abstained or is not resolved."""
    up = resolution.up
    if not record.decided or up is None:
        return None
    return (record.call is Call.UP) == up


def covered(record: PredictionRecord, resolution: Resolution) -> bool | None:
    """Whether its conformal set held what happened; ``None`` without a set or an outcome."""
    up = resolution.up
    if record.prediction_set is None or up is None:
        return None
    return record.prediction_set.up if up else record.prediction_set.down


def track_record(
    entries: Iterable[tuple[PredictionRecord, Resolution]], *, windows: int = WINDOWS
) -> TrackRecord:
    """What the live calls are worth.

    Args:
        entries: Each call with its resolution.
        windows: Stretches the hit rate over time is cut into.

    Raises:
        DomainError: Two records of the same bar, model and horizon, or fewer than one
            window.
    """
    if windows < 1:
        raise DomainError(f"windows must be one or more, got {windows}")
    pairs = list(entries)
    keys = [record.key for record, _ in pairs]
    if len(set(keys)) != len(keys):
        raise DomainError("two records of the same bar, model and horizon")
    resolved = [(r, s) for r, s in pairs if s.status is Status.RESOLVED]
    decided = _independent([(r, s) for r, s in resolved if r.decided])
    scored = _independent(resolved)
    probabilities = [record.probability for record, _ in scored]
    rose = [resolution.up is True for _, resolution in scored]
    conformal = _independent([(r, s) for r, s in resolved if r.prediction_set is not None])
    return TrackRecord(
        recorded=len(pairs),
        pending=sum(s.status is Status.PENDING for _, s in pairs),
        resolved=len(resolved),
        gaps=sum(s.status is Status.GAP for _, s in pairs),
        lost=sum(s.status is Status.LOST for _, s in pairs),
        revised=sum(s.revised for _, s in resolved),
        decided=sum(r.decided for r, _ in resolved),
        abstained=sum(not r.decided for r, _ in resolved),
        hits=_hits(decided) if decided else None,
        coverage=shortfall(
            [covered(r, s) is True for r, s in conformal],
            [1.0 - (r.alpha or 0.0) for r, _ in conformal],
        ),
        by_verdict=_split(decided, lambda record: record.verdict, order=tuple(Verdict)),
        by_symbol=_split(decided, lambda record: record.symbol),
        windows=_windows(decided, windows),
        skill=brier_skill(probabilities, rose, _base_rates(scored)),
        reliability=reliability(probabilities, rose),
        followed=follow(
            [1 if record.call is Call.UP else -1 for record, _ in decided],
            [resolution.change or 0.0 for _, resolution in decided],
        ),
    )


def _base_rates(pairs: Sequence[tuple[PredictionRecord, Resolution]]) -> list[float]:
    """The base rate of rises each call's market had shown before it, in ``pairs``' order.

    Within a series, the calls kept do not overlap: each earlier one had resolved when the
    next was made, so its outcome was known. Another market's were not, and do not count.
    """
    positions: dict[tuple[str, Frequency, int, str], list[int]] = {}
    for position, (record, _) in enumerate(pairs):
        positions.setdefault(record.series, []).append(position)
    rates = [0.0] * len(pairs)
    for kept in positions.values():
        ordered = sorted(kept, key=lambda position: pairs[position][0].bar)
        found = base_rates([pairs[position][1].up is True for position in ordered])
        for position, rate in zip(ordered, found.tolist(), strict=True):
            rates[position] = rate
    return rates


def _independent(
    pairs: Sequence[tuple[PredictionRecord, Resolution]],
) -> list[tuple[PredictionRecord, Resolution]]:
    """The calls whose spans do not overlap within their series, in time of call."""
    groups: dict[tuple[str, Frequency, int, str], list[tuple[PredictionRecord, Resolution]]] = {}
    for pair in pairs:
        groups.setdefault(pair[0].series, []).append(pair)
    kept: list[tuple[PredictionRecord, Resolution]] = []
    for group in groups.values():
        # in one unit: a call kept in storage and a series downloaded afresh may not share it
        starts = pd.DatetimeIndex([record.bar for record, _ in group]).as_unit("ns").asi8
        ends = pd.DatetimeIndex([r.target for _, r in group]).as_unit("ns").asi8
        kept.extend(group[position] for position in independent(starts, ends).tolist())
    return sorted(kept, key=lambda pair: (pair[0].made_at, pair[0].key[:4]))


def _hits(pairs: Sequence[tuple[PredictionRecord, Resolution]]) -> Shortfall:
    """Hits of some decided calls (one or more) against what each promised."""
    found = shortfall([hit(r, s) is True for r, s in pairs], [r.promised for r, _ in pairs])
    if found is None:  # pragma: no cover - every group measured has calls
        raise AssertionError("hits are measured on calls")
    return found


def _split[K](
    pairs: Sequence[tuple[PredictionRecord, Resolution]],
    by: Callable[[PredictionRecord], K],
    *,
    order: Sequence[K] | None = None,
) -> tuple[tuple[K, Shortfall], ...]:
    """Hits of each group of calls, in ``order`` or by most calls first."""
    groups: dict[K, list[tuple[PredictionRecord, Resolution]]] = {}
    for pair in pairs:
        groups.setdefault(by(pair[0]), []).append(pair)
    keys = (
        [key for key in order if key in groups]
        if order is not None
        else sorted(groups, key=lambda key: (-len(groups[key]), str(key)))
    )
    return tuple((key, _hits(groups[key])) for key in keys)


def _windows(
    pairs: Sequence[tuple[PredictionRecord, Resolution]], count: int
) -> tuple[Window, ...]:
    """Hits in ``count`` stretches of consecutive calls, as equal in size as they can be."""
    if not pairs:
        return ()
    found = []
    for chunk in np.array_split(np.arange(len(pairs)), min(count, len(pairs))):
        part = [pairs[position] for position in chunk.tolist()]
        found.append(Window(part[0][0].made_at, part[-1][0].made_at, _hits(part)))
    return tuple(found)


def _position(index: pd.DatetimeIndex, stamp: pd.Timestamp) -> int:
    """Where a bar is in an index; ``-1`` if it is not there."""
    return int(index.get_indexer(pd.DatetimeIndex([stamp]))[0])


def _period(frequency: Frequency) -> pd.Timedelta | None:
    """Length of one bar, if every bar lasts the same."""
    minutes = frequency.minutes
    if minutes is not None:
        return pd.Timedelta(minutes=minutes)
    return _CALENDAR_PERIODS.get(frequency)


_CALENDAR_PERIODS: Final = {
    Frequency.DAY_1: pd.Timedelta(days=1),
    Frequency.WEEK_1: pd.Timedelta(weeks=1),
}


def _set_call(found: PredictionSet) -> Call:
    """The call a conformal set makes."""
    if found.up and found.down:
        return Call.BOTH
    if found.up:
        return Call.UP
    return Call.DOWN if found.down else Call.NEITHER
