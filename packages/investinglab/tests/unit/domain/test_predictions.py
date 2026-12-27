"""Each call of the direction model, its resolution bars later, and the live record."""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta
from typing import Literal

import numpy as np
import pandas as pd
import pytest
from scipy.stats import binom

from investinglab.analytics.conformal import PredictionSet
from investinglab.analytics.direction import (
    FEATURES,
    Call,
    DecisionRule,
    DirectionModel,
    Verdict,
    assess,
    decide,
)
from investinglab.analytics.scoring import brier_skill
from investinglab.domain import EXCHANGES, AssetClass, PriceSeries
from investinglab.domain.errors import DomainError
from investinglab.domain.predictions import (
    GIVE_UP,
    RETRY_MAX,
    RETRY_MIN,
    DirectionForecast,
    DriftStatus,
    PredictionRecord,
    Resolution,
    Status,
    covered,
    forecast,
    hit,
    outcome_closes,
    record_call,
    resolve,
    retry_at,
    track_record,
)
from investinglab.domain.time import Frequency
from support.factories import SYNTHETIC_SOURCE, make_bars, make_instrument, make_series

type Unit = Literal["s", "ms", "us", "ns"]

START = datetime(2026, 2, 1, tzinfo=UTC)
"""After every bar of the tests has closed."""
HOURS = pd.date_range("2026-01-05", periods=40, freq="h", tz="UTC")
SESSIONS = pd.bdate_range("2026-01-05", periods=40)
"""Weekday sessions: a market that closes, whose next session is not a fixed period later."""


def _record(**changes: object) -> PredictionRecord:
    base = PredictionRecord(
        symbol="BTCUSDT",
        frequency=Frequency.HOUR_1,
        horizon=5,
        bar=HOURS[10],
        close=100.0,
        call=Call.UP,
        probability=0.62,
        verdict=Verdict.EDGE,
        promised=0.58,
        made_at=START,
        continuous=True,
    )
    return dataclasses.replace(base, **changes)  # type: ignore[arg-type]


def _closes(index: pd.DatetimeIndex, values: list[float] | None = None) -> pd.Series:
    return pd.Series(
        values if values is not None else np.linspace(90.0, 129.0, len(index)), index=index
    )


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"symbol": ""}, "symbol is empty"),
        ({"horizon": 0}, "one bar or more"),
        ({"close": 0.0}, "finite and positive"),
        ({"close": float("nan")}, "finite and positive"),
        ({"probability": 1.2}, "probability must be"),
        ({"promised": -0.1}, "promised must be"),
        ({"made_at": datetime(2026, 1, 5)}, "time zone"),  # noqa: DTZ001 - the error tested
        ({"made_at": HOURS[10].to_pydatetime()}, "before the bar called closed"),
        ({"bar": HOURS[10].tz_localize(None)}, "ADR-0007"),
        ({"frequency": Frequency.DAY_1, "bar": HOURS[0]}, "ADR-0007"),
        ({"prediction_set": PredictionSet(up=True, down=False)}, "goes with its alpha"),
        ({"alpha": 0.1}, "goes with its alpha"),
        (
            {"prediction_set": PredictionSet(up=True, down=False), "alpha": 1.0},
            "alpha must be",
        ),
        (
            {"prediction_set": PredictionSet(up=True, down=True), "alpha": 0.1},
            "not what its conformal set says",
        ),
    ],
)
def test_an_inconsistent_record_is_refused(changes: dict[str, object], message: str) -> None:
    with pytest.raises(DomainError, match=message):
        _record(**changes)


def test_a_record_knows_its_key_and_whether_it_decided() -> None:
    record = _record()

    assert record.key == ("BTCUSDT", Frequency.HOUR_1, 5, "direction", HOURS[10])
    assert record.series == ("BTCUSDT", Frequency.HOUR_1, 5, "direction")
    assert record.decided
    assert not _record(call=Call.NEUTRAL).decided


@pytest.mark.parametrize(
    ("frequency", "bar", "continuous", "target"),
    [
        (Frequency.HOUR_1, HOURS[10], True, HOURS[15]),
        (Frequency.DAY_1, pd.Timestamp("2026-01-05"), True, pd.Timestamp("2026-01-10")),
        (Frequency.WEEK_1, pd.Timestamp("2026-01-05"), True, pd.Timestamp("2026-02-09")),
        (Frequency.MONTH_1, pd.Timestamp("2026-01-01"), True, None),
        (Frequency.DAY_1, pd.Timestamp("2026-01-05"), False, None),
    ],
)
def test_in_a_market_that_never_closes_the_bar_it_is_about_is_known(
    frequency: Frequency, bar: pd.Timestamp, continuous: bool, target: pd.Timestamp | None
) -> None:
    record = _record(frequency=frequency, bar=bar, continuous=continuous)

    assert record.target == target


def _utc(text: str) -> datetime:
    return pd.Timestamp(text, tz="UTC").to_pydatetime()


@pytest.mark.parametrize(
    ("frequency", "bar", "continuous", "due"),
    [
        # Never closes: the close of the bar it is about, exactly.
        (Frequency.HOUR_1, HOURS[10], True, _utc("2026-01-05 16:00")),
        (Frequency.DAY_1, pd.Timestamp("2026-01-05"), True, _utc("2026-01-11")),
        (Frequency.WEEK_1, pd.Timestamp("2026-01-05"), True, _utc("2026-02-16")),
        # Closes: no sooner than the shortest gaps allow (a weekend only pushes it later).
        (Frequency.HOUR_1, HOURS[10], False, _utc("2026-01-05 16:00")),
        (Frequency.DAY_1, pd.Timestamp("2026-01-09"), False, _utc("2026-01-15")),
        (Frequency.MONTH_1, pd.Timestamp("2026-01-01"), True, _utc("2026-04-12")),
    ],
)
def test_a_call_falls_due_when_the_bar_it_is_about_can_have_closed(
    frequency: Frequency, bar: pd.Timestamp, continuous: bool, due: datetime
) -> None:
    record = _record(frequency=frequency, bar=bar, continuous=continuous)

    assert record.due == due
    assert record.due.tzinfo is not None


def test_a_call_still_pending_is_looked_at_again_less_often_the_later_it_is() -> None:
    hourly = _record()  # due 2026-01-05 16:00
    daily = _record(frequency=Frequency.DAY_1, bar=pd.Timestamp("2026-01-09"), continuous=False)
    minutes = _record(frequency=Frequency.MINUTE_1, bar=HOURS[10], continuous=False)

    assert retry_at([hourly], hourly.due - timedelta(minutes=1)) is None  # not due yet
    assert retry_at([hourly], hourly.due) == hourly.due + timedelta(hours=1)  # a bar
    late = hourly.due + timedelta(days=2)
    assert retry_at([hourly], late) == late + timedelta(hours=6)  # an eighth of the delay
    later = hourly.due + timedelta(days=30)
    assert retry_at([hourly], later) == later + RETRY_MAX
    assert retry_at([minutes], minutes.due) == minutes.due + RETRY_MIN
    assert retry_at([daily], daily.due) == daily.due + timedelta(days=1)
    assert retry_at([hourly], hourly.due + GIVE_UP + timedelta(seconds=1)) is None
    both = hourly.due + timedelta(hours=2)
    assert retry_at([daily, hourly], both) == both + timedelta(hours=1)  # the earliest
    assert retry_at([], both) is None


def test_the_closes_called_and_resolved_on_are_what_a_holder_earns() -> None:
    data = make_bars([100.0, 102.0, 101.0], ohlc=True)
    data["adj_close"] = [98.0, 100.0, 101.0]
    adjusted = PriceSeries(make_instrument(), Frequency.DAY_1, SYNTHETIC_SOURCE, data)
    plain = make_series([100.0, 102.0, 101.0])

    assert outcome_closes(adjusted).tolist() == [98.0, 100.0, 101.0]
    assert outcome_closes(plain).tolist() == [100.0, 102.0, 101.0]


def test_it_resolves_on_the_bar_horizon_bars_after_the_one_called() -> None:
    closes = _closes(HOURS)
    found = resolve(_record(), closes)

    assert found.status is Status.RESOLVED
    assert found.target == HOURS[15]
    assert (found.start, found.end) == (closes.iloc[10], closes.iloc[15])
    assert found.up is True
    assert found.change == pytest.approx(closes.iloc[15] / closes.iloc[10] - 1.0)
    assert not found.revised


def test_it_waits_while_the_bar_it_is_about_has_not_closed() -> None:
    found = resolve(_record(), _closes(HOURS[:15]))

    assert found.status is Status.PENDING
    assert found.up is None
    assert found.change is None


def test_a_missing_bar_in_a_market_that_never_closes_is_a_gap_not_the_next_bar() -> None:
    hours = HOURS.delete(15)

    found = resolve(_record(), _closes(hours))

    assert found.status is Status.GAP
    assert found.target == HOURS[15]
    assert found.end is None


def test_a_missing_bar_on_the_way_leaves_the_one_it_is_about() -> None:
    closes = _closes(HOURS.delete(12))

    found = resolve(_record(), closes)

    assert found.status is Status.RESOLVED
    assert found.target == HOURS[15]
    assert found.end == closes.loc[HOURS[15]]


def test_the_bar_it_is_about_without_a_close_is_a_gap() -> None:
    closes = _closes(HOURS)
    closes.iloc[15] = np.nan

    assert resolve(_record(), closes).status is Status.GAP


def test_a_market_that_closes_counts_its_own_sessions() -> None:
    record = _record(frequency=Frequency.DAY_1, bar=SESSIONS[3], continuous=False)
    closes = _closes(SESSIONS)

    found = resolve(record, closes)

    assert found.target == SESSIONS[8]
    assert found.target - SESSIONS[3] == timedelta(days=7)
    assert resolve(record, closes.iloc[:8]).status is Status.PENDING


def test_a_tie_is_not_a_rise_as_in_the_label_it_learnt() -> None:
    closes = _closes(HOURS, [100.0] * len(HOURS))

    found = resolve(_record(), closes)

    assert found.up is False
    assert hit(_record(), found) is False
    assert hit(_record(call=Call.DOWN), found) is True


def test_both_closes_come_from_the_series_it_is_resolved_on() -> None:
    closes = _closes(HOURS) * 0.5

    found = resolve(_record(close=float(_closes(HOURS).iloc[10])), closes)

    assert found.start == closes.iloc[10]
    assert found.revised


@pytest.mark.parametrize(
    "closes",
    [
        _closes(HOURS[11:]),
        _closes(HOURS).where(lambda series: series.index != HOURS[10]),
    ],
    ids=["no longer there", "without a close"],
)
def test_a_bar_called_that_is_gone_is_lost(closes: pd.Series) -> None:
    assert resolve(_record(), closes).status is Status.LOST


def test_closes_out_of_order_are_refused() -> None:
    with pytest.raises(DomainError, match="in time order"):
        resolve(_record(), _closes(HOURS[::-1]))


def test_abstentions_have_no_hit_but_their_set_is_checked() -> None:
    resolved = resolve(_record(), _closes(HOURS))
    both = _record(call=Call.BOTH, prediction_set=PredictionSet(up=True, down=True), alpha=0.1)
    neither = _record(
        call=Call.NEITHER, prediction_set=PredictionSet(up=False, down=False), alpha=0.1
    )
    down = _record(call=Call.DOWN, prediction_set=PredictionSet(up=False, down=True), alpha=0.1)

    assert hit(both, resolved) is None
    assert covered(both, resolved) is True
    assert covered(neither, resolved) is False
    assert (hit(down, resolved), covered(down, resolved)) == (False, False)
    assert covered(_record(), resolved) is None
    assert covered(both, Resolution(Status.PENDING)) is None


def _model(*, threshold: bool = True, call: bool = True) -> DirectionModel:
    rng = np.random.default_rng(7)
    truth = rng.integers(0, 2, 200)
    probabilities = np.clip(0.5 + (truth - 0.5) * 0.3 + rng.normal(0, 0.15, 200), 0.01, 0.99)
    assessment = assess(truth, probabilities, naive=rng.integers(0, 2, 200), alpha=0.1)
    if not threshold:
        assessment = dataclasses.replace(assessment, threshold=None)
    rule, decided, found = decide(0.9, assessment.threshold)
    return DirectionModel(
        horizon=5,
        features=("rsi",),
        rows=200,
        assessment=assessment,
        raw_probability=0.9,
        probability=0.85,
        rule=rule,
        prediction_set=found,
        call=decided if call else None,
    )


def test_a_call_is_written_down_from_the_model_and_the_closes_it_was_fitted_on() -> None:
    model = _model()
    closes = _closes(HOURS[:20])

    record = record_call(
        model, closes, symbol="BTCUSDT", frequency=Frequency.HOUR_1, made_at=START, continuous=True
    )

    assert record is not None
    assert model.assessment is not None
    assert model.assessment.threshold is not None
    assert model.rule is DecisionRule.CONFORMAL
    assert record.bar == HOURS[19]
    assert record.close == closes.iloc[-1]
    assert record.call is model.call
    assert record.probability == 0.85
    assert record.verdict is model.assessment.verdict
    assert record.promised == model.assessment.accuracy
    assert record.prediction_set == model.prediction_set
    assert record.alpha == model.assessment.threshold.alpha
    assert record.horizon == 5


def test_under_the_fixed_band_there_is_no_set_to_check() -> None:
    record = record_call(
        _model(threshold=False),
        _closes(HOURS[:20]),
        symbol="BTCUSDT",
        frequency=Frequency.HOUR_1,
        made_at=START,
    )

    assert record is not None
    assert record.call is Call.UP
    assert (record.prediction_set, record.alpha) == (None, None)


def test_no_call_is_no_record() -> None:
    found = record_call(
        _model(call=False),
        _closes(HOURS[:20]),
        symbol="BTCUSDT",
        frequency=Frequency.HOUR_1,
        made_at=START,
    )

    assert found is None


def _daily(
    hits: list[bool], *, promised: float = 0.6, **changes: object
) -> list[tuple[PredictionRecord, Resolution]]:
    """Calls one day ahead on consecutive days: touching spans, all independent."""
    days = pd.date_range("2025-01-01", periods=len(hits) + 1, freq="D")
    entries = []
    for position, right in enumerate(hits):
        record = _record(
            frequency=Frequency.DAY_1,
            horizon=1,
            bar=days[position],
            promised=promised,
            made_at=START + timedelta(days=position),
            **changes,
        )
        resolution = Resolution(
            Status.RESOLVED, target=days[position + 1], start=100.0, end=101.0 if right else 99.0
        )
        entries.append((record, resolution))
    return entries


def test_the_record_counts_every_call_and_tests_the_decided_ones() -> None:
    entries = _daily([True, False, True, True])
    entries.append((_record(bar=HOURS[30]), Resolution(Status.PENDING)))
    entries.append((_record(bar=HOURS[31]), Resolution(Status.GAP, target=HOURS[36])))
    entries.append((_record(bar=HOURS[32]), Resolution(Status.LOST)))
    entries.append(
        (
            _record(bar=HOURS[2], call=Call.NEUTRAL),
            Resolution(Status.RESOLVED, target=HOURS[7], start=1.0, end=2.0, revised=True),
        )
    )

    found = track_record(entries)

    assert (found.recorded, found.pending, found.gaps, found.lost) == (8, 1, 1, 1)
    assert (found.resolved, found.decided, found.abstained, found.revised) == (5, 4, 1, 1)
    assert found.hits is not None
    assert (found.hits.trials, found.hits.successes) == (4, 3)
    assert found.coverage is None
    assert found.undercovers is None
    assert found.drift is DriftStatus.INSUFFICIENT


def test_calls_that_overlap_count_once() -> None:
    entries = []
    closes = _closes(HOURS)
    for position in range(30):
        record = _record(bar=HOURS[position], made_at=START + timedelta(hours=position))
        entries.append((record, resolve(record, closes)))

    found = track_record(entries)

    assert found.decided == 30
    assert found.hits is not None
    assert found.hits.trials == 6  # bars 0, 5, 10, 15, 20 and 25: five bars ahead each


@pytest.mark.parametrize(("stored", "fresh"), [("us", "ns"), ("ns", "us"), ("s", "ns")])
def test_calls_overlap_whatever_unit_their_bars_were_kept_in(stored: Unit, fresh: Unit) -> None:
    closes = _closes(SESSIONS.as_unit(fresh))  # a series downloaded afresh
    entries = []
    for position in range(30):
        record = _record(
            frequency=Frequency.DAY_1,
            bar=SESSIONS.as_unit(stored)[position],  # a call read back from storage
            made_at=START + timedelta(hours=position),
            continuous=False,
        )
        entries.append((record, resolve(record, closes)))

    found = track_record(entries)

    assert found.hits is not None
    assert found.hits.trials == 6  # as in one unit: bars 0, 5, 10, 15, 20 and 25


@pytest.mark.parametrize(
    ("hits", "status"),
    [(24, DriftStatus.OK), (17, DriftStatus.WATCH), (13, DriftStatus.DRIFT)],
)
def test_drift_is_a_shortfall_beyond_chance(hits: int, status: DriftStatus) -> None:
    found = track_record(_daily([True] * hits + [False] * (40 - hits)))

    assert found.hits is not None
    assert found.hits.p_value == pytest.approx(float(binom.cdf(hits, 40, 0.6)))
    assert found.drift is status


def test_the_hits_are_split_by_verdict_and_by_symbol() -> None:
    entries = (
        _daily([True, True, False], verdict=Verdict.WEAK)
        + _daily([True, False], verdict=Verdict.EDGE, symbol="ETHUSDT")
        + _daily([False], verdict=Verdict.NO_EDGE, symbol="SOLUSDT")
    )

    found = track_record(entries)

    assert [(verdict, result.trials) for verdict, result in found.by_verdict] == [
        (Verdict.EDGE, 2),
        (Verdict.WEAK, 3),
        (Verdict.NO_EDGE, 1),
    ]
    assert [(symbol, result.successes) for symbol, result in found.by_symbol] == [
        ("BTCUSDT", 2),
        ("ETHUSDT", 1),
        ("SOLUSDT", 0),
    ]


def test_the_hits_over_time_come_in_stretches_of_consecutive_calls() -> None:
    entries = _daily([True] * 5 + [False] * 5)

    found = track_record(entries, windows=2)

    assert [window.result.successes for window in found.windows] == [5, 0]
    assert found.windows[0].first == START
    assert found.windows[1].last == START + timedelta(days=9)
    assert len(track_record(entries[:3], windows=8).windows) == 3


def test_the_conformal_sets_are_checked_against_what_they_promised() -> None:
    entries = _daily(
        [True] * 6 + [False] * 4,
        call=Call.UP,
        prediction_set=PredictionSet(up=True, down=False),
        alpha=0.1,
    )

    found = track_record(entries)

    assert found.coverage is not None
    assert (found.coverage.trials, found.coverage.successes) == (10, 6)
    assert found.coverage.expected == pytest.approx(0.9)
    assert found.undercovers is True


def test_the_probabilities_are_scored_against_the_base_rate_their_market_had_shown() -> None:
    entries = _daily([True, False, True, True])
    neutral = _record(
        frequency=Frequency.DAY_1,
        horizon=1,
        bar=pd.Timestamp("2025-01-05"),
        call=Call.NEUTRAL,
        probability=0.5,
        made_at=START + timedelta(days=4),
    )
    fell = Resolution(Status.RESOLVED, target=pd.Timestamp("2025-01-06"), start=100.0, end=99.0)
    entries.append((neutral, fell))

    found = track_record(entries)

    rose = [True, False, True, True, False]
    # Laplace's rule on the rises seen before each call: 1/2, 2/3, 2/4, 3/5, 4/6
    expected = brier_skill([0.62] * 4 + [0.5], rose, [1 / 2, 2 / 3, 2 / 4, 3 / 5, 4 / 6])
    assert found.skill == expected  # the abstention is scored: it has a probability too
    assert sum(band.calls for band in found.reliability) == 5
    assert [band.calls for band in found.reliability] == [1, 4]  # [0.4, 0.6) and [0.6, 0.8)
    assert found.followed is not None
    assert found.followed.calls == 4  # only the decided calls are followed
    assert found.followed.followed.mean == pytest.approx(0.005)  # three rises of 1 %, one fall
    assert found.followed.held == pytest.approx(0.005)  # long on "up" is holding long
    assert found.followed.break_even == pytest.approx(0.005)


def test_a_call_down_is_followed_short() -> None:
    entries = _daily([False, False], call=Call.DOWN, probability=0.3)  # it fell: right

    found = track_record(entries)

    assert found.followed is not None
    assert found.followed.followed.mean == pytest.approx(0.01)
    assert found.followed.held == pytest.approx(-0.01)
    assert found.followed.excess.mean == pytest.approx(0.02)


def test_another_markets_outcomes_never_inform_a_base_rate() -> None:
    first = _daily([True, True, True])
    other = _daily([False, False], symbol="ETHUSDT")

    found = track_record(first + other)
    alone = track_record(other)

    assert found.skill is not None
    assert alone.skill is not None
    # Each market starts at one half: ETHUSDT's two calls are scored as if alone
    rates = [1 / 2, 2 / 3, 3 / 4, 1 / 2, 1 / 3]
    together = brier_skill([0.62] * 5, [True] * 3 + [False] * 2, rates)
    assert together is not None
    assert found.skill.reference == pytest.approx(together.reference)
    assert alone.skill.reference == pytest.approx(((0.5 - 0) ** 2 + (1 / 3) ** 2) / 2)


def test_two_records_of_one_bar_are_refused() -> None:
    entries = _daily([True])
    with pytest.raises(DomainError, match="same bar"):
        track_record(entries + entries)


def test_fewer_than_one_window_is_refused() -> None:
    with pytest.raises(DomainError, match="windows"):
        track_record([], windows=0)


def test_an_empty_record_has_nothing_to_say() -> None:
    found = track_record([])

    assert found.recorded == 0
    assert found.hits is None
    assert found.windows == ()
    assert found.drift is DriftStatus.INSUFFICIENT
    assert found.skill is None
    assert found.reliability == ()
    assert found.followed is None


# ── Fitting the model on a price series ──────────────────────────────

BARS = 300


def _predictable(seed: int = 7) -> np.ndarray:
    """SYNTHETIC closes whose direction can be told: each return undoes most of the last."""
    noise = np.random.default_rng(seed).normal(0, 0.01, BARS)
    returns = np.zeros(BARS)
    for t in range(1, BARS):
        returns[t] = -0.8 * returns[t - 1] + noise[t]
    return 100.0 * np.exp(np.cumsum(returns))


def _crypto() -> PriceSeries:
    return make_series(
        _predictable(),
        symbol="SYNTH/USDT",
        index=pd.date_range("2025-01-01", periods=BARS, freq="D"),
        asset_class=AssetClass.CRYPTO,
        exchange=EXCHANGES["CRYPTO"],
        ohlc=True,
        volume=[1000.0] * BARS,
    )


@pytest.fixture(scope="module")
def made() -> DirectionForecast:
    return forecast(_crypto(), horizon=1, made_at=START)


def test_a_forecast_calls_the_last_bar_and_writes_the_call_down(made: DirectionForecast) -> None:
    series = _crypto()

    assert made.model.assessment is not None
    assert made.record is not None
    assert made.record.bar == made.last == series.end
    assert made.record.close == series.prices.iloc[-1]
    assert made.record.call is made.model.call
    assert made.record.horizon == 1
    assert made.record.continuous  # a crypto-asset never closes
    assert made.record.made_at == START
    assert (made.symbol, made.frequency, made.bars) == ("SYNTH/USDT", Frequency.DAY_1, BARS)
    assert made.first == series.start
    assert made.volume
    assert not made.adjusted


def test_a_forecast_on_the_past_writes_nothing_down(made: DirectionForecast) -> None:
    past = forecast(_crypto(), horizon=1)

    assert past.record is None
    assert past.model.call is made.model.call
    assert past.model.probability == made.model.probability


def test_it_reads_what_a_holder_earns_and_no_patchy_volume() -> None:
    closes = _predictable(3)
    data = make_bars(closes, ohlc=True, volume=np.r_[0.0, np.full(BARS - 1, 500.0)])
    data["adj_close"] = closes * np.linspace(0.9, 1.0, BARS)  # dividends paid on the way
    series = PriceSeries(make_instrument(), Frequency.DAY_1, SYNTHETIC_SOURCE, data)

    found = forecast(series, horizon=1, made_at=START)

    assert found.adjusted
    assert not found.volume  # one bar without volume: no volume feature at all
    assert found.model.features == FEATURES[:-1]
    assert found.record is not None
    assert found.record.close == pytest.approx(data["adj_close"].iloc[-1])
    assert not found.record.continuous  # a stock market closes


@pytest.mark.parametrize(
    ("series", "changes", "message"),
    [
        (make_series(_predictable()), {}, "no highs; no lows"),
        (_crypto(), {"horizon": 0}, "a horizon of 0 bars"),
        (_crypto(), {"alpha": 1.0}, "an alpha of 1.0"),
    ],
)
def test_a_forecast_it_cannot_make_is_refused(
    series: PriceSeries, changes: dict[str, float], message: str
) -> None:
    with pytest.raises(DomainError, match=message):
        forecast(series, **changes)  # type: ignore[arg-type]
