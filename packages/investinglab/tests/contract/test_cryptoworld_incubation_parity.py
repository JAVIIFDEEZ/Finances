"""Parity with CryptoWorld: the same incubation gate and the same decay rule.

``fixtures/parity/cryptoworld_incubation.json`` holds what CryptoWorld's own ``incubation``
and the decay check of its paper accounts gave (``scripts/record_parity.py`` ran them) on
SYNTHETIC curves, returns and figures, recorded with them:

* the daily returns of four equity curves: snapshots every quarter of an hour with three days
  missing and one instant twice, hourly ones, hourly ones that touch zero and a single one;
* the statistical evidence of ten series of daily returns (too few, constant, noise, a clear
  edge, one at the edge of the probability, runways within and beyond the horizon, losing
  ones and fat tails) under four policies;
* the verdict on a grid of days, trades, results, decay and returns under the same policies;
* the decay check on a grid of trades, drawdowns and returns, decayed already or not.

Each gives the same figures within the rounding CryptoWorld publishes (four decimals for the
PSR, one for the days missing). Two differences are on purpose (ADR-0074):

* the PSR is compared with the probability asked for unrounded; CryptoWorld rounds it to four
  decimals first, so the two can disagree within 0.00005 of it;
* the runway is the one to reach the probability asked for; CryptoWorld's always reaches
  0.95, so the runways are compared where the policy asks for 0.95.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from investinglab.domain.incubation import (
    MIN_DAILY_OBSERVATIONS,
    RUNWAY_HORIZON_DAYS,
    DecayRule,
    IncubationFacts,
    IncubationPolicy,
    daily_returns,
    degraded,
    evaluate,
    statistical_evidence,
)

FIXTURE = (
    Path(__file__).resolve().parents[1] / "fixtures" / "parity" / "cryptoworld_incubation.json"
)
PARITY: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
RETURNS: dict[str, list[float]] = PARITY["returns"]
POLICIES = [IncubationPolicy(**changes) for changes in PARITY["policies"]]
PSR = 5e-5 + 1e-12
"""CryptoWorld rounds the PSR to four decimals."""
DAYS = 0.05 + 1e-9
"""And the days missing to one."""
DECAYED = pd.Timestamp("2026-01-01", tz="UTC")


def test_the_thresholds_and_defaults_are_cryptoworlds() -> None:
    constants, defaults = PARITY["constants"], PARITY["defaults"]
    rule, policy = DecayRule(), IncubationPolicy()

    assert constants["min_daily_observations"] == MIN_DAILY_OBSERVATIONS
    assert constants["runway_horizon_days"] == RUNWAY_HORIZON_DAYS
    assert rule.min_trades == constants["decay_min_trades"]
    assert rule.max_drawdown * 100 == pytest.approx(constants["decay_max_drawdown"])
    assert -rule.max_loss * 100 == pytest.approx(constants["decay_max_loss"])
    assert {name: getattr(policy, name) for name in defaults} == defaults


@pytest.mark.parametrize("curve", PARITY["curves"], ids=[c["name"] for c in PARITY["curves"]])
def test_a_curve_gives_the_same_daily_returns(curve: dict[str, Any]) -> None:
    equity = pd.Series(curve["equities"], index=pd.to_datetime(curve["times"], unit="ms", utc=True))

    found = daily_returns(equity)

    assert found.tolist() == pytest.approx(curve["daily_returns"], rel=1e-12, abs=1e-15)


@pytest.mark.parametrize(
    "case",
    PARITY["evidence"],
    ids=[f"{c['returns']}-policy{c['policy']}" for c in PARITY["evidence"]],
)
def test_the_same_evidence_of_an_edge(case: dict[str, Any]) -> None:
    policy = POLICIES[case["policy"]]

    found = statistical_evidence(RETURNS[case["returns"]], policy)

    assert found.observations == case["observations"]
    if case["psr"] is None:
        assert (found.psr, found.passes) == (None, False)
        return
    assert found.psr == pytest.approx(case["psr"], abs=PSR)
    if abs(found.psr - policy.min_psr) > PSR:
        assert found.passes is case["passes"]
    if policy.min_psr == 0.95:
        assert found.min_track_record == case["min_track_record_length"]
        assert found.days_remaining == case["days_remaining_estimate"]
        assert found.beyond_horizon is bool(case["runway_beyond_horizon"])


@pytest.mark.parametrize(
    "case",
    PARITY["verdicts"],
    ids=[
        f"{c['days']}d-{c['trades']}t-{c['pnl']}-{'decayed' if c['decayed'] else 'live'}-"
        f"{c['returns']}-policy{c['policy']}"
        for c in PARITY["verdicts"]
    ],
)
def test_the_same_verdict(case: dict[str, Any]) -> None:
    facts = IncubationFacts(
        days_running=case["days"],
        trades=case["trades"],
        realized_pnl=case["pnl"],
        decayed_at=DECAYED if case["decayed"] else None,
        daily_returns=tuple(RETURNS[case["returns"]]),
    )

    verdict = evaluate(facts, POLICIES[case["policy"]])

    assert {check.value: met for check, met in verdict.checks.items()} == case["checks"]
    assert [check.value for check in verdict.missing] == case["missing"]
    assert verdict.incubated is case["incubated"]
    assert verdict.statistical.passes is case["passes"]
    assert verdict.days_remaining == pytest.approx(case["days_remaining"], abs=DAYS)
    assert verdict.trades_remaining == case["trades_remaining"]
    assert verdict.policy.min_days == case["days_required"]


@pytest.mark.parametrize(
    "case",
    PARITY["decay"],
    ids=[
        f"{c['trades']}t-dd{c['drawdown_pct']}-r{c['total_return_pct']}-{c['already']}"
        for c in PARITY["decay"]
    ],
)
def test_the_same_decay(case: dict[str, Any]) -> None:
    rule = DecayRule()
    now = degraded(case["trades"], case["drawdown_pct"] / 100, case["total_return_pct"] / 100, rule)

    # once decayed it stays so: CryptoWorld only reports the change
    assert (case["already"] or now) is case["decayed"]
    assert (not case["already"] and now) is case["changed"]
