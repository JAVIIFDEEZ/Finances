"""Incubation: the forward record before real money, on SYNTHETIC data (ADR-0074)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.backtest import ExitReason, Side
from investinglab.analytics.search import Block, Leg, Operator, Slope, StrategySpec
from investinglab.domain import (
    BacktestResult,
    BacktestTrade,
    DecayRule,
    DomainError,
    ForwardComparison,
    IncubationCheck,
    IncubationFacts,
    IncubationPlan,
    IncubationPolicy,
    backtest_strategy,
    incubation_facts,
)
from investinglab.domain.incubation import (
    MIN_DAILY_OBSERVATIONS,
    RUNWAY_HORIZON_DAYS,
    closed_trades,
    daily_returns,
    decayed_at,
    degraded,
    evaluate,
    family_psr,
    first_bar_since,
    forward_comparison,
    statistical_evidence,
)
from investinglab.domain.time import Frequency
from support.factories import business_days, gbm_prices, make_series

SMA_3 = Leg("SMA", {"window": 3})
MOMENTUM = StrategySpec(
    entry=Block((Slope(SMA_3, Operator.RISING, 1),)),
    exit=Block((Slope(SMA_3, Operator.FALLING, 1),)),
)
CAPITAL = 10_000.0
MADRID = "Europe/Madrid"  # the zone of the factories' instruments
DAYS = pd.date_range("2026-01-01", periods=30, freq="D", tz="UTC")


def _trade(exit_time: pd.Timestamp, *, reason: ExitReason = ExitReason.SIGNAL) -> BacktestTrade:
    entry = exit_time - pd.Timedelta(days=1)
    return BacktestTrade(
        side=Side.LONG,
        entry_time=entry,
        exit_time=exit_time,
        entry_price=100.0,
        entry_fill=100.0,
        exit_fill=100.0,
        quantity=1.0,
        notional=100.0,
        pnl=0.0,
        commission=0.0,
        tax=0.0,
        slippage=0.0,
        carry=0.0,
        exit_reason=reason,
        bars=1,
    )


def _drift(mean: float, n: int, *, seed: int = 1) -> np.ndarray:
    return np.random.default_rng(seed).normal(mean, 0.01, n)


@pytest.mark.parametrize(
    "changes",
    [
        {"min_days": -1.0},
        {"min_days": math.inf},
        {"min_days": math.nan},
        {"min_trades": -1},
        {"min_psr": 0.0},
        {"min_psr": 1.0},
        {"benchmark_sharpe": math.inf},
    ],
)
def test_a_policy_that_asks_nothing_meaningful_is_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(DomainError):
        IncubationPolicy(**changes)


@pytest.mark.parametrize("changes", [{"min_trades": -1}, {"max_drawdown": 0.0}, {"max_loss": 1.5}])
def test_a_decay_rule_outside_the_capital_is_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(DomainError):
        DecayRule(**changes)


def test_cryptoworlds_gate_asks_no_less_than_itself() -> None:
    assert IncubationPolicy().looser_than() == ()


@pytest.mark.parametrize(
    ("policy", "looser"),
    [
        (IncubationPolicy(min_days=13.5), ("min_days",)),
        (IncubationPolicy(min_trades=4), ("min_trades",)),
        (IncubationPolicy(reject_decayed=False), ("reject_decayed",)),
        (IncubationPolicy(require_statistical=False), ("require_statistical",)),
        (IncubationPolicy(min_psr=0.9), ("min_psr",)),
        (IncubationPolicy(benchmark_sharpe=-0.5), ("benchmark_sharpe",)),
        (IncubationPolicy(decay=DecayRule(min_trades=6)), ("decay.min_trades",)),
        (IncubationPolicy(decay=DecayRule(max_drawdown=0.3)), ("decay.max_drawdown",)),
        (IncubationPolicy(decay=DecayRule(max_loss=0.2)), ("decay.max_loss",)),
        (
            IncubationPolicy(min_days=1, min_psr=0.5, decay=DecayRule(max_loss=1.0)),
            ("min_days", "min_psr", "decay.max_loss"),
        ),
    ],
)
def test_a_policy_says_where_it_asks_less_than_the_gate(
    policy: IncubationPolicy, looser: tuple[str, ...]
) -> None:
    assert policy.looser_than() == looser


def test_waiting_longer_or_tolerating_less_decay_asks_more() -> None:
    stricter = IncubationPolicy(
        min_days=60,
        min_trades=20,
        require_profitable=True,
        min_psr=0.99,
        benchmark_sharpe=1.0,
        decay=DecayRule(min_trades=0, max_drawdown=0.05, max_loss=0.02),
    )

    assert stricter.looser_than() == ()
    assert IncubationPolicy().looser_than(stricter) == (
        "min_days",
        "min_trades",
        "require_profitable",
        "min_psr",
        "benchmark_sharpe",
        "decay.min_trades",
        "decay.max_drawdown",
        "decay.max_loss",
    )


def test_a_plan_keeps_what_is_judged() -> None:
    plan = IncubationPlan("BTC/USDT", MOMENTUM, frequency=Frequency.HOUR_4, slippage_bps=0.0)

    assert (plan.symbol, plan.strategy, plan.frequency) == ("BTC/USDT", MOMENTUM, Frequency.HOUR_4)
    assert plan.policy == IncubationPolicy()
    assert plan.initial_capital == CAPITAL


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        ({"symbol": " "}, "symbol"),
        ({"frequency": Frequency.WEEK_1}, "daily equity"),
        ({"initial_capital": 0.0}, "initial_capital"),
        ({"initial_capital": math.nan}, "initial_capital"),
        ({"commission_bps": -1.0}, "commission_bps"),
        ({"minimum_commission": math.inf}, "minimum_commission"),
        ({"slippage_bps": -0.5}, "slippage_bps"),
        ({"policy": IncubationPolicy(min_trades=1, min_psr=0.8)}, "min_trades, min_psr"),
    ],
)
def test_a_plan_that_breaks_a_rule_or_asks_less_is_refused(
    changes: dict[str, Any], match: str
) -> None:
    fields: dict[str, Any] = {"symbol": "BTC/USDT", "strategy": MOMENTUM, **changes}

    with pytest.raises(DomainError, match=match):
        IncubationPlan(**fields)


def test_decay_waits_for_enough_trades_then_takes_either_threshold() -> None:
    rule = DecayRule()

    assert not degraded(4, 0.5, -0.5, rule)  # too soon to judge, however bad
    assert degraded(5, 0.20, 0.0, rule)  # a fall of a fifth from the peak
    assert degraded(5, 0.0, -0.10, rule)  # a tenth of the capital lost
    assert not degraded(5, 0.19, -0.09, rule)


def test_a_position_still_open_when_the_data_ends_is_not_a_closed_trade() -> None:
    kept = _trade(DAYS[3])
    open_ = _trade(DAYS[5], reason=ExitReason.END_OF_DATA)

    assert closed_trades([kept, open_]) == (kept,)


def test_decay_is_dated_at_the_first_bar_with_enough_trades_and_too_deep_a_fall() -> None:
    values = np.full(len(DAYS), CAPITAL)
    values[5] = 12_000.0  # the peak
    values[8:] = 9_500.0  # a fall of 21 % from it, but a loss of only 5 %
    equity = pd.Series(values, index=DAYS)
    trades = [_trade(DAYS[day]) for day in (2, 4, 6, 9, 12)]

    found = decayed_at(equity, trades, CAPITAL, DecayRule())

    assert found == DAYS[12]  # the fall began at bar 8; the fifth trade closed at bar 12


def test_the_peak_is_never_below_the_initial_capital() -> None:
    equity = pd.Series(np.full(len(DAYS), 8_500.0), index=DAYS)  # a fall of 15 % from day one
    trades = [_trade(DAYS[day]) for day in range(5)]

    assert decayed_at(equity, trades, CAPITAL, DecayRule(max_loss=0.5)) is None
    assert decayed_at(equity, trades, CAPITAL, DecayRule(max_drawdown=0.15)) == DAYS[4]


def test_a_position_closed_by_the_end_of_the_data_does_not_count_towards_decay() -> None:
    equity = pd.Series(np.full(len(DAYS), 7_000.0), index=DAYS)
    trades = [_trade(DAYS[day]) for day in range(4)]
    trades.append(_trade(DAYS[10], reason=ExitReason.END_OF_DATA))

    assert decayed_at(equity, trades, CAPITAL, DecayRule()) is None


def test_without_a_curve_or_a_capital_nothing_decays() -> None:
    trades = [_trade(DAYS[day]) for day in range(5)]

    assert decayed_at(pd.Series([], dtype=float), trades, CAPITAL, DecayRule()) is None
    equity = pd.Series(np.full(len(DAYS), 1.0), index=DAYS)
    assert decayed_at(equity, trades, 0.0, DecayRule()) is None


def test_the_daily_equity_is_the_last_value_of_each_utc_day() -> None:
    hours = pd.date_range("2026-03-02 22:00", periods=6, freq="h", tz="UTC")  # two UTC days
    equity = pd.Series([100.0, 101.0, 110.0, 111.0, 112.0, 120.0], index=hours)

    found = daily_returns(equity)

    np.testing.assert_allclose(found, [math.log(120.0 / 101.0)])


def test_a_day_without_equity_is_skipped_never_filled() -> None:
    index = pd.DatetimeIndex(["2026-03-02", "2026-03-03", "2026-03-06"], tz="UTC")
    equity = pd.Series([100.0, 110.0, 121.0], index=index)

    found = daily_returns(equity)

    np.testing.assert_allclose(found, [math.log(1.1), math.log(1.1)])  # two returns, not four


def test_the_daily_equity_ignores_gaps_order_zone_and_non_positive_levels() -> None:
    madrid = pd.DatetimeIndex(
        ["2026-03-04 00:30", "2026-03-02 12:00", "2026-03-03 12:00", "2026-03-05 12:00"],
        tz="Europe/Madrid",
    )
    equity = pd.Series([0.0, 100.0, np.nan, 130.0], index=madrid)

    found = daily_returns(equity)

    # 00:30 in Madrid is still the 3rd in UTC; the missing value is dropped; the zero has no log
    assert found.size == 0
    naive = pd.Series([100.0, 105.0], index=pd.DatetimeIndex(["2026-03-02", "2026-03-03"]))
    np.testing.assert_allclose(daily_returns(naive), [math.log(1.05)])


def test_too_few_daily_returns_never_pass() -> None:
    found = statistical_evidence(_drift(0.05, MIN_DAILY_OBSERVATIONS - 1))

    assert not found.passes
    assert found.psr is None
    assert found.short
    assert found.min_track_record is None


def test_moments_without_a_sharpe_ratio_never_pass() -> None:
    found = statistical_evidence(np.full(30, 0.01))  # no dispersion: no Sharpe ratio

    assert not found.passes
    assert found.psr is None
    assert not found.short


def test_a_clear_edge_passes_and_needs_no_more_days() -> None:
    returns = np.append(_drift(0.004, 60), [np.inf, np.nan])  # the non-finite are left out

    found = statistical_evidence(returns)

    assert found.passes
    assert found.observations == 60
    assert found.psr is not None
    assert found.psr >= found.min_psr
    assert found.days_remaining == 0
    assert not found.beyond_horizon


def test_a_faint_edge_is_told_how_many_days_it_still_needs() -> None:
    found = statistical_evidence(_drift(0.0015, 30))

    assert not found.passes
    assert found.min_track_record is not None
    assert found.days_remaining == found.min_track_record - 30
    assert 0 < found.days_remaining <= RUNWAY_HORIZON_DAYS


def test_the_runway_is_measured_at_the_probability_asked_for() -> None:
    returns = _drift(0.0015, 30)

    strict = statistical_evidence(returns)
    loose = statistical_evidence(returns, IncubationPolicy(min_psr=0.9))

    assert strict.min_track_record is not None
    assert loose.min_track_record is not None
    assert loose.min_track_record < strict.min_track_record


def test_a_losing_record_has_no_runway_and_says_it_will_not_converge() -> None:
    losing = statistical_evidence(_drift(-0.002, 30, seed=2))
    flat = statistical_evidence(_drift(0.0002, 30, seed=3))

    assert losing.min_track_record is None  # no excess over the benchmark: no number of days
    assert losing.days_remaining is None
    assert not losing.beyond_horizon
    assert flat.beyond_horizon  # a figure exists, but beyond a year
    assert flat.days_remaining is None


def test_one_record_asks_the_policys_probability_and_a_family_asks_more_of_each() -> None:
    assert family_psr(0.95, 1) == 0.95
    assert family_psr(0.95, 10) > family_psr(0.95, 2) > 0.95
    # Šidák: if none has an edge, the chance that none of the ten passes is still 0.95
    assert family_psr(0.95, 10) ** 10 == pytest.approx(0.95)


@pytest.mark.parametrize(("min_psr", "family"), [(0.0, 1), (1.0, 1), (0.95, 0)])
def test_a_family_needs_a_probability_and_one_record_or_more(min_psr: float, family: int) -> None:
    with pytest.raises(DomainError):
        family_psr(min_psr, family)


def test_a_record_chosen_among_many_must_reach_a_higher_psr() -> None:
    returns = _drift(0.003, 60, seed=1)  # PSR 0.98: enough alone, not among twenty

    alone = statistical_evidence(returns)
    chosen = statistical_evidence(returns, family=20)

    assert alone.psr == chosen.psr  # the same record, the same evidence
    assert alone.family == 1
    assert alone.required_psr == alone.min_psr
    assert chosen.family == 20
    assert chosen.min_psr == alone.min_psr
    assert chosen.required_psr == family_psr(alone.min_psr, 20)
    assert alone.psr is not None
    assert alone.min_psr <= alone.psr < chosen.required_psr
    assert alone.passes
    assert not chosen.passes
    assert alone.min_track_record is not None
    assert chosen.min_track_record is not None
    assert chosen.min_track_record > alone.min_track_record  # measured at the PSR it needs
    facts = IncubationFacts(
        days_running=60.0, trades=8, realized_pnl=150.0, daily_returns=tuple(returns)
    )
    assert evaluate(facts).incubated
    verdict = evaluate(facts, family=20)
    assert verdict.statistical == chosen
    assert verdict.missing == (IncubationCheck.STATISTICAL_EDGE,)


def test_a_record_without_returns_still_says_its_family() -> None:
    found = statistical_evidence(_drift(0.05, 3), family=4)

    assert not found.passes
    assert found.family == 4
    assert found.required_psr == family_psr(found.min_psr, 4)


def test_a_verdict_lists_every_check_and_what_is_missing_for_each() -> None:
    facts = IncubationFacts(days_running=10.0, trades=3, realized_pnl=-5.0)

    verdict = evaluate(facts, IncubationPolicy(require_profitable=True))

    assert list(verdict.checks) == list(IncubationCheck)
    assert verdict.missing == (
        IncubationCheck.MIN_DAYS,
        IncubationCheck.MIN_TRADES,
        IncubationCheck.PROFITABLE,
        IncubationCheck.STATISTICAL_EDGE,
    )
    assert not verdict.incubated
    assert verdict.days_remaining == pytest.approx(4.0)
    assert verdict.trades_remaining == 2


def test_a_strategy_incubates_when_every_check_is_met() -> None:
    facts = IncubationFacts(
        days_running=60.0,
        trades=8,
        realized_pnl=150.0,
        daily_returns=tuple(_drift(0.004, 60)),
    )

    verdict = evaluate(facts, IncubationPolicy(require_profitable=True))

    assert verdict.incubated
    assert verdict.missing == ()
    assert verdict.days_remaining == 0.0
    assert verdict.trades_remaining == 0


def test_what_the_policy_does_not_ask_for_is_met() -> None:
    decayed = IncubationFacts(days_running=20.0, trades=5, realized_pnl=-50.0, decayed_at=DAYS[3])

    strict = evaluate(decayed)
    lenient = evaluate(decayed, IncubationPolicy(reject_decayed=False, require_statistical=False))

    assert decayed.decayed
    assert strict.missing == (IncubationCheck.NOT_DECAYED, IncubationCheck.STATISTICAL_EDGE)
    assert lenient.incubated  # neither the decay nor the evidence was asked for


def test_the_first_bar_since_is_one_that_opens_then_or_later() -> None:
    sessions = business_days(5, start="2026-03-02")  # naive daily labels: midnight UTC

    assert first_bar_since(sessions, pd.Timestamp("2026-03-03", tz="UTC")) == sessions[1]
    later = pd.Timestamp("2026-03-03 15:00", tz="UTC")  # the session had opened already
    assert first_bar_since(sessions, later) == sessions[2]
    assert first_bar_since(sessions, pd.Timestamp("2026-03-10", tz="UTC")) is None


def test_a_session_is_read_as_opening_at_midnight_in_its_markets_zone() -> None:
    sessions = business_days(3, start="2026-03-02")
    since = pd.Timestamp("2026-03-02 03:00", tz="UTC")

    # midnight in New York is 05:00 UTC, after the strategy was fixed: its session counts
    assert first_bar_since(sessions, since, "America/New_York") == sessions[0]
    # midnight in Madrid was 23:00 UTC the day before: a session late, never early
    assert first_bar_since(sessions, since, MADRID) == sessions[1]


def test_the_first_bar_since_needs_an_aware_moment() -> None:
    with pytest.raises(DomainError, match="time zone"):
        first_bar_since(business_days(3), pd.Timestamp("2024-01-03"))


def test_the_first_bar_since_keeps_the_bars_own_label() -> None:
    madrid = pd.date_range("2026-03-02 09:00", periods=4, freq="h", tz="Europe/Madrid")

    found = first_bar_since(madrid, pd.Timestamp("2026-03-02 08:30", tz="UTC"))

    assert found == madrid[1]  # 10:00 in Madrid is 09:00 UTC, the first at or after 08:30
    assert found is not None
    assert str(found.tz) == "Europe/Madrid"


def _forward(since_bar: int = 60, *, n: int = 160) -> tuple[pd.DatetimeIndex, BacktestResult]:
    index = business_days(n, start="2025-06-02")
    series = make_series(gbm_prices(n, seed=11), index=index, ohlc=True)
    result = backtest_strategy(
        series, MOMENTUM, initial_capital=CAPITAL, trade_from=index[since_bar]
    )
    return index, result


def test_the_forward_record_starts_from_the_capital_on_the_day_it_was_fixed() -> None:
    index, result = _forward()
    since = pd.Timestamp(index[60]).tz_localize(MADRID)
    as_of = pd.Timestamp(index[-1]).tz_localize(MADRID) + pd.Timedelta(hours=18)

    facts = incubation_facts(result, since=since, as_of=as_of)

    equity = result.equity
    assert len(facts.daily_returns) == len(equity)  # one per bar: the first from the capital
    assert facts.daily_returns[0] == pytest.approx(math.log(equity.iloc[0] / CAPITAL))
    assert facts.days_running == pytest.approx((as_of - since) / pd.Timedelta(days=1))
    closed = closed_trades(result.trades)
    assert facts.trades == len(closed)
    assert facts.realized_pnl == pytest.approx(sum(trade.pnl for trade in closed))
    assert facts.last_bar == index[-1]  # however later it is judged
    assert facts.currency == str(result.instrument.currency)  # the result's


def test_the_forward_record_ignores_what_happened_before_it_was_fixed() -> None:
    index, result = _forward(since_bar=0)
    since = pd.Timestamp(index[100]).tz_localize(MADRID)
    as_of = pd.Timestamp(index[-1]).tz_localize(MADRID)

    facts = incubation_facts(result, since=since, as_of=as_of)

    later = [
        trade
        for trade in closed_trades(result.trades)
        if trade.entry_time.tz_localize(MADRID) >= since
    ]
    assert facts.trades == len(later)
    assert len(facts.daily_returns) == len(index) - 100


def test_the_first_day_counts_whatever_the_hour_of_its_first_bar() -> None:
    hours = pd.date_range("2026-03-02 15:00", periods=60, freq="h", tz="UTC")
    series = make_series(gbm_prices(60, seed=5), index=hours, ohlc=True, frequency=Frequency.HOUR_1)
    result = backtest_strategy(series, MOMENTUM, initial_capital=CAPITAL)

    facts = incubation_facts(result, since=hours[0], as_of=hours[-1])

    first_day = result.equity[result.equity.index < pd.Timestamp("2026-03-03", tz="UTC")]
    assert facts.daily_returns[0] == pytest.approx(math.log(first_day.iloc[-1] / CAPITAL))
    assert len(facts.daily_returns) == 4  # the 2nd (from 15:00) to the 5th (to 02:00)


def test_a_forward_record_needs_aware_moments_in_order() -> None:
    index, result = _forward()
    since = pd.Timestamp(index[60]).tz_localize(MADRID)

    with pytest.raises(DomainError, match="time zone"):
        incubation_facts(result, since=pd.Timestamp(index[60]), as_of=since)
    with pytest.raises(DomainError, match="before"):
        incubation_facts(result, since=since, as_of=since - pd.Timedelta(days=1))


def test_a_record_with_nothing_to_compare_is_compared_with_nothing() -> None:
    facts = IncubationFacts(
        days_running=40.0, trades=3, realized_pnl=12.0, daily_returns=(0.01,) * 30
    )

    found = forward_comparison(
        facts, backtest=None, forward=None, trade_from=None, periods_per_year=252.0
    )

    assert found == ForwardComparison()
