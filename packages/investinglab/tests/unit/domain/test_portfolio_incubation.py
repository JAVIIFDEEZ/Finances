"""Incubating a portfolio of strategies (ADR-0090), on SYNTHETIC bars."""

from __future__ import annotations

import math
from typing import Any

import pandas as pd
import pytest

from investinglab.analytics.search import Block, Leg, Operator, Slope, StrategySpec
from investinglab.domain import (
    EXCHANGES,
    USD,
    BacktestResult,
    DecayRule,
    DomainError,
    IncubationCheck,
    IncubationPolicy,
    PortfolioIncubationPlan,
    PortfolioIncubationVerdict,
    PortfolioMember,
    backtest_strategy,
    family_psr,
    incubation_facts,
)
from investinglab.domain.incubation import closed_trades, decayed_at, first_bar_since
from investinglab.domain.portfolio_incubation import (
    judge_portfolio,
    portfolio_comparison,
    portfolio_facts,
)
from investinglab.domain.time import Frequency
from support.factories import gbm_prices, make_series

SMA_3 = Leg("SMA", {"window": 3})
MOMENTUM = StrategySpec(
    entry=Block((Slope(SMA_3, Operator.RISING, 1),)),
    exit=Block((Slope(SMA_3, Operator.FALLING, 1),)),
)
REVERSAL = StrategySpec(
    entry=Block((Slope(SMA_3, Operator.FALLING, 1),)),
    exit=Block((Slope(SMA_3, Operator.RISING, 1),)),
)
CAPITAL = 10_000.0
SESSIONS = pd.bdate_range("2025-06-02", periods=200)
FIXED = 120
"""The session on which the SYNTHETIC portfolio is fixed."""
MISSED = 150
"""A session of Madrid's that New York does not trade (a SYNTHETIC holiday)."""


def _member(symbol: str = "A.MC", weight: float = 0.5, **changes: Any) -> PortfolioMember:
    return PortfolioMember(symbol=symbol, strategy=MOMENTUM, weight=weight, **changes)


def _plan(**changes: Any) -> PortfolioIncubationPlan:
    members = (_member("A.MC", 0.6), _member("B", 0.4))
    return PortfolioIncubationPlan(members=changes.pop("members", members), **changes)


def _forward() -> tuple[pd.Timestamp, pd.Timestamp, list[BacktestResult]]:
    """A Spanish and an American SYNTHETIC stock, each traded from the session it was fixed."""
    spanish = make_series(gbm_prices(200, sigma=0.3, seed=4), index=SESSIONS, ohlc=True)
    american = make_series(
        gbm_prices(199, sigma=0.4, seed=9),
        symbol="SYNTH",
        index=SESSIONS.delete(MISSED),
        currency=USD,
        exchange=EXCHANGES["XNYS"],
        ohlc=True,
    )
    since = pd.Timestamp(SESSIONS[FIXED]).tz_localize("Europe/Madrid")  # both open later
    as_of = pd.Timestamp(SESSIONS[-1]).tz_localize("UTC") + pd.Timedelta(days=1)
    results = [
        backtest_strategy(
            series,
            spec,
            initial_capital=CAPITAL * weight,
            trade_from=first_bar_since(series.bars.index, since, series.instrument.timezone),
        )
        for series, spec, weight in ((spanish, MOMENTUM, 0.6), (american, REVERSAL, 0.4))
    ]
    return since, as_of, results


# --- the plan ------------------------------------------------------------------------


def test_a_plan_keeps_its_members_and_gives_each_its_share() -> None:
    plan = _plan(initial_capital=20_000.0)

    assert plan.weights == (0.6, 0.4)
    assert [p.initial_capital for p in plan.plans()] == pytest.approx([12_000.0, 8_000.0])
    assert [p.symbol for p in plan.plans()] == ["A.MC", "B"]
    assert all(p.policy is plan.policy for p in plan.plans())


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        ({"members": (_member(weight=1.0),)}, "2 to 8"),
        ({"members": tuple(_member(f"S{i}", 1 / 9) for i in range(9))}, "2 to 8"),
        ({"members": (_member("A.MC"), _member(" A.MC "))}, "once per market"),
        ({"members": (_member("A.MC", 0.5), _member("B", 0.4))}, "add up to one"),
        ({"initial_capital": 0.0}, "positive"),
        ({"initial_capital": math.inf}, "positive"),
        ({"policy": IncubationPolicy(min_days=7)}, "asks less"),
    ],
)
def test_a_plan_that_breaks_a_rule_or_asks_less_is_refused(
    changes: dict[str, Any], match: str
) -> None:
    with pytest.raises(DomainError, match=match):
        _plan(**changes)


def test_the_same_strategy_on_another_frequency_is_another_member() -> None:
    plan = _plan(members=(_member("A.MC"), _member("A.MC", frequency=Frequency.HOUR_1)))

    assert len(plan.members) == 2


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        ({"weight": 0.0}, "above zero"),
        ({"weight": -0.5}, "above zero"),
        ({"weight": math.nan}, "above zero"),
        ({"symbol": " "}, "symbol"),
        ({"frequency": Frequency.WEEK_1}, "daily equity"),
        ({"slippage_bps": -1.0}, "negative"),
    ],
)
def test_a_member_that_cannot_be_incubated_is_refused(changes: dict[str, Any], match: str) -> None:
    with pytest.raises(DomainError, match=match):
        _member(**changes)


def test_the_portfolio_is_identified_by_its_members_and_weights_in_any_order() -> None:
    plan = _plan()
    shuffled = _plan(members=tuple(reversed(plan.members)))
    costlier = _plan(
        members=(_member("A.MC", 0.6, slippage_bps=5.0), _member("B", 0.4)),
        initial_capital=50_000.0,
    )
    reweighted = _plan(members=(_member("A.MC", 0.5), _member("B", 0.5)))

    assert len(plan.definition_hash) == 12
    assert shuffled.definition_hash == plan.definition_hash
    assert costlier.definition_hash == plan.definition_hash  # costs do not reset the clock
    assert reweighted.definition_hash != plan.definition_hash


# --- the joint record --------------------------------------------------------------


def test_the_portfolio_is_its_members_added_up_on_the_sessions_they_shared() -> None:
    since, as_of, results = _forward()

    facts, value = portfolio_facts(results, since=since, as_of=as_of)

    shared = pd.DatetimeIndex(SESSIONS[FIXED:].delete(MISSED - FIXED)).tz_localize("UTC")
    assert value.index.equals(shared)  # New York's holiday is skipped, never filled
    joint = sum(r.equity.reindex(shared.tz_localize(None)).to_numpy() for r in results)
    assert value.to_numpy() == pytest.approx(joint / CAPITAL)
    assert len(facts.daily_returns) == len(shared)
    assert facts.daily_returns[0] == pytest.approx(math.log(value.iloc[0]))  # from the capital
    assert math.fsum(facts.daily_returns) == pytest.approx(math.log(value.iloc[-1]))
    assert facts.last_bar == shared[-1]
    assert facts.currency is None  # euros and dollars: no single currency
    assert facts.days_running == pytest.approx((as_of - since) / pd.Timedelta(days=1))


def test_the_trades_are_every_members_closed_since_it_was_fixed() -> None:
    since, as_of, results = _forward()

    facts, _ = portfolio_facts(results, since=since, as_of=as_of)

    closed = [trade for result in results for trade in closed_trades(result.trades)]
    assert facts.trades == len(closed) > 0
    assert facts.realized_pnl == pytest.approx(math.fsum(trade.pnl for trade in closed))


def test_what_a_member_did_before_the_portfolio_was_fixed_is_not_its_record() -> None:
    _, as_of, results = _forward()
    later = pd.Timestamp(SESSIONS[FIXED + 20]).tz_localize("Europe/Madrid")

    facts, value = portfolio_facts(results, since=later, as_of=as_of)

    assert value.index[0] == later.tz_localize(None).tz_localize("UTC")  # its session date
    alone = [incubation_facts(r, since=later, as_of=as_of) for r in results]
    assert facts.trades == sum(member.trades for member in alone)
    assert facts.trades < sum(len(closed_trades(r.trades)) for r in results)


def test_decay_is_judged_on_the_joint_value_with_every_members_trades() -> None:
    since, as_of, results = _forward()
    tight = DecayRule(min_trades=1, max_drawdown=0.001, max_loss=0.001)

    facts, value = portfolio_facts(results, since=since, as_of=as_of, rule=tight)

    trades = [trade for result in results for trade in closed_trades(result.trades)]
    at_close = pd.Series(
        (value * CAPITAL).to_numpy(),
        index=pd.DatetimeIndex(value.index) + pd.Timedelta(pd.Timedelta(days=1).value - 1, "ns"),
    )
    assert facts.decayed_at is not None
    assert facts.decayed_at == decayed_at(at_close, trades, CAPITAL, tight)


def test_a_portfolio_in_one_currency_says_which() -> None:
    since, as_of, results = _forward()
    spanish = results[0]
    other = backtest_strategy(
        make_series(gbm_prices(200, seed=2), symbol="C.MC", index=SESSIONS, ohlc=True),
        REVERSAL,
        initial_capital=CAPITAL * 0.4,
        trade_from=SESSIONS[FIXED],
    )

    facts, _ = portfolio_facts([spanish, other], since=since, as_of=as_of)

    assert facts.currency == "EUR"


def test_a_joint_record_needs_aware_moments_in_order_and_daily_equities() -> None:
    since, as_of, results = _forward()

    with pytest.raises(DomainError, match="time zone"):
        portfolio_facts(results, since=since.tz_localize(None), as_of=as_of)
    with pytest.raises(DomainError, match="before"):
        portfolio_facts(results, since=as_of, as_of=since)
    weekly = backtest_strategy(
        make_series(
            gbm_prices(60, seed=3),
            index=pd.date_range("2024-01-05", periods=60, freq="W-FRI"),
            frequency=Frequency.WEEK_1,
            ohlc=True,
        ),
        MOMENTUM,
    )
    with pytest.raises(DomainError, match="daily equity"):
        portfolio_facts([results[0], weekly], since=since, as_of=as_of)


# --- the verdict -------------------------------------------------------------------


def _plan_of(results: list[BacktestResult], **changes: Any) -> PortfolioIncubationPlan:
    members = (
        PortfolioMember("TEST.MC", MOMENTUM, 0.6),
        PortfolioMember("SYNTH", REVERSAL, 0.4),
    )
    return PortfolioIncubationPlan(members=members, initial_capital=CAPITAL, **changes)


def test_the_gate_judges_the_portfolio_and_reports_each_member_alone() -> None:
    since, as_of, results = _forward()
    plan = _plan_of(results)

    found = judge_portfolio(
        results,
        plan,
        since=since,
        as_of=as_of,
        periods_per_year=[252.0, 250.0],
        currencies=["EUR", "USD"],
    )

    facts, value = portfolio_facts(results, since=since, as_of=as_of, rule=plan.policy.decay)
    assert found.verdict.facts == facts
    assert found.value.equals(value)
    assert found.sessions == len(value)
    assert found.periods_per_year == 250.0  # the fewest sessions of its markets
    assert found.weights == (0.6, 0.4)
    assert found.members == tuple(
        incubation_facts(r, since=since, as_of=as_of, rule=plan.policy.decay) for r in results
    )
    assert found.incubated == found.verdict.incubated
    assert found.verdict.statistical.observations == len(value)


def test_a_portfolio_is_judged_against_every_portfolio_its_owner_fixed() -> None:
    since, as_of, results = _forward()
    plan = _plan_of(results)

    def judged(family: int) -> PortfolioIncubationVerdict:
        return judge_portfolio(
            results,
            plan,
            since=since,
            as_of=as_of,
            periods_per_year=[252.0, 252.0],
            currencies=["EUR", "USD"],
            family=family,
        )

    alone, among = judged(1), judged(7)

    assert alone.verdict.statistical.family == 1
    assert among.verdict.statistical.family == 7
    assert among.verdict.statistical.psr == alone.verdict.statistical.psr
    assert among.verdict.statistical.required_psr == family_psr(plan.policy.min_psr, 7)
    assert among.members == alone.members  # each member's own record is not gated


def test_a_portfolio_with_a_member_still_waiting_for_its_first_bar_has_no_record() -> None:
    since, as_of, results = _forward()

    found = judge_portfolio(
        [results[0], None],
        _plan_of(results),
        since=since,
        as_of=as_of,
        periods_per_year=[252.0, 252.0],
        currencies=["EUR", "USD"],
    )

    assert found.sessions == 0
    assert found.verdict.facts.daily_returns == ()
    assert found.members[1].trades == 0
    assert found.members[1].currency == "USD"
    assert found.verdict.facts.trades == found.members[0].trades
    assert found.verdict.facts.currency is None
    assert IncubationCheck.STATISTICAL_EDGE in found.verdict.missing
    assert not found.incubated


def test_a_portfolio_whose_members_shared_no_session_yet_has_no_record() -> None:
    since, _, results = _forward()
    before = since + pd.Timedelta(hours=1)  # the first shared session has not closed

    found = judge_portfolio(
        [None, None],
        _plan_of(results),
        since=since,
        as_of=before,
        periods_per_year=[252.0, 252.0],
        currencies=["EUR", "EUR"],
    )

    assert found.verdict.facts.currency == "EUR"
    assert found.verdict.facts.days_running == pytest.approx(1 / 24)
    assert found.value.empty
    assert found.verdict.statistical.observations == 0
    assert not found.verdict.statistical.passes


def test_a_portfolio_waiting_for_a_member_is_compared_with_nothing_it_lacks() -> None:
    since, as_of, results = _forward()
    found = judge_portfolio(
        [results[0], None],
        _plan_of(results),
        since=since,
        as_of=as_of,
        periods_per_year=[252.0, 252.0],
        currencies=["EUR", "USD"],
    )

    compared = portfolio_comparison(found, forward=[results[0], None], promised=None, since=since)

    comparison = compared.verdict.comparison
    assert comparison is not None
    assert (comparison.promise, comparison.relative, comparison.backtest_start) == (
        None,
        None,
        None,
    )
    assert compared.verdict.checks == found.verdict.checks  # the gate is untouched


def test_a_portfolio_is_held_against_the_basket_of_its_instruments() -> None:
    since, as_of, results = _forward()
    found = judge_portfolio(
        results,
        _plan_of(results),
        since=since,
        as_of=as_of,
        periods_per_year=[252.0, 250.0],
        currencies=["EUR", "USD"],
    )

    compared = portfolio_comparison(found, forward=results, promised=None, since=since)

    comparison = compared.verdict.comparison
    assert comparison is not None
    assert comparison.promise is None  # nothing before it was fixed was given
    assert comparison.relative is not None
    assert comparison.relative.bars == found.sessions - 1
    assert compared.verdict.incubated is found.verdict.incubated
