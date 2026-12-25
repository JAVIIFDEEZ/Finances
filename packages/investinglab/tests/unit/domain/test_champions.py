"""Saved strategies of several markets held together (ADR-0089)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.backtest import CostModel
from investinglab.analytics.search import (
    Block,
    Leg,
    Operator,
    SearchDirection,
    Slope,
    StrategySpec,
    Threshold,
)
from investinglab.domain import (
    AssetClass,
    Currency,
    ForwardEvidence,
    Frequency,
    KeptStrategy,
    PriceSeries,
    SearchRecord,
    Standing,
    backtest_strategy,
    champion_portfolio,
    champions,
    forward_evidence,
    strategy_dossier,
)
from investinglab.domain.champions import MAX_MEMBERS, MIN_ESTIMATION
from investinglab.domain.errors import DomainError
from support.factories import business_days, make_series

if TYPE_CHECKING:
    from investinglab.domain.dossier import StrategyDossier

SMA_3 = Leg("SMA", {"window": 3})
MOMENTUM = StrategySpec(
    entry=Block((Slope(SMA_3, Operator.RISING, 1),)),
    exit=Block((Slope(SMA_3, Operator.FALLING, 1),)),
)
SLOWER = StrategySpec(
    entry=Block((Slope(Leg("SMA", {"window": 5}), Operator.RISING, 1),)),
    exit=Block((Slope(Leg("SMA", {"window": 5}), Operator.FALLING, 1),)),
)
NEVER = StrategySpec(
    entry=Block((Threshold(Leg("RSI", {"window": 14}), Operator.LT, -1.0),)),
    exit=MOMENTUM.exit,
)
COSTS = CostModel(commission_bps=10.0, slippage_bps=5.0)
USDT = Currency("USDT")

SESSIONS = business_days(600, start="2023-01-02")
CALENDAR = pd.date_range(SESSIONS[0], SESSIONS[-1], freq="D")
HOLDOUT, END = SESSIONS[300], SESSIONS[399]


def _autocorrelated(
    index: pd.DatetimeIndex,
    phi: float,
    *,
    seed: int,
    symbol: str = "AAA.MC",
    crypto: bool = False,
    frequency: Frequency = Frequency.DAY_1,
) -> PriceSeries:
    """SYNTHETIC bars whose returns follow an AR(1): momentum earns while ``phi`` > 0."""
    n = len(index)
    rng = np.random.default_rng(seed)
    shocks = rng.normal(0.0, 0.015, n)
    steps = np.zeros(n)
    for t in range(1, n):
        steps[t] = phi * steps[t - 1] + shocks[t]
    close = 100.0 * np.exp(np.cumsum(steps))
    opens = np.concatenate(([close[0]], close[:-1]))
    market = (
        {"currency": USDT, "asset_class": AssetClass.CRYPTO, "exchange": None} if crypto else {}
    )
    base = make_series(close, symbol=symbol, index=index, frequency=frequency, **market)  # type: ignore[arg-type]
    frame = pd.DataFrame(
        {
            "open": opens,
            "high": np.maximum(opens, close) * 1.002,
            "low": np.minimum(opens, close) * 0.998,
            "close": close,
            "volume": np.full(n, 1e6),
        },
        index=base.bars.index,
    )
    return base.with_bars(frame)


def _dossier(
    series: PriceSeries,
    spec: StrategySpec = MOMENTUM,
    *,
    holdout: pd.Timestamp = HOLDOUT,
    end: pd.Timestamp = END,
) -> StrategyDossier:
    """The dossier of what a search on ``series`` to ``end`` would have kept of ``spec``."""
    run = backtest_strategy(series.between(None, end), spec, costs=COSTS, trade_from=holdout)
    sharpe = run.sharpe() if run.trades else None
    kept = KeptStrategy(
        strategy=spec,
        standing=Standing.VALIDATED if sharpe is not None and sharpe > 0 else Standing.CANDIDATE,
        fitness=0.5,
        score=80,
        holdout_sharpe=sharpe,
        holdout_return=run.total_return,
        holdout_trades=len(run.trades),
    )
    return strategy_dossier(series, kept, holdout_start=holdout, search_end=end, costs=COSTS)


STOCK = _autocorrelated(SESSIONS, 0.6, seed=3)
COIN = _autocorrelated(CALENDAR, 0.6, seed=11, symbol="BTC/USDT", crypto=True)


def test_two_markets_are_compared_on_the_sessions_they_share() -> None:
    portfolio = champion_portfolio([_dossier(STOCK), _dossier(COIN)])

    shared = SESSIONS.tz_localize("UTC")
    assert portfolio.values.index.equals(shared)  # the coin trades every day: the stock's
    assert portfolio.sessions == len(SESSIONS)
    assert portfolio.formed == shared[399]  # the last search ended there
    assert portfolio.forward_sessions == 200
    assert (portfolio.values.iloc[0] == 1.0).all()
    assert 250 < portfolio.periods_per_year < 263  # business days, not calendar days
    assert portfolio.currencies == ("EUR", "USDT")
    assert portfolio.equal.weights == (0.5, 0.5)
    assert portfolio.equal.effective_bets == pytest.approx(2.0)
    assert portfolio.hrp is not None
    assert sum(portfolio.hrp.weights) == pytest.approx(1.0)
    for held in (portfolio.equal, portfolio.hrp):
        assert held.in_sample is not None
        assert held.forward is not None
        assert held.in_sample.sessions == 399
        assert held.forward.sessions == 200
        assert held.diversification is not None
        assert held.diversification >= 1.0 - 1e-12
    for record in portfolio.alone:
        assert record.in_sample is not None
        assert record.forward is not None
        assert record.forward.max_drawdown <= 0


def test_the_capital_is_split_once_and_never_rebalanced() -> None:
    """Without rebalancing, the whole earns the weighted sum of what each member earned."""
    portfolio = champion_portfolio([_dossier(STOCK), _dossier(COIN)])

    for held in (portfolio.equal, portfolio.hrp):
        assert held is not None
        for window in ("in_sample", "forward"):
            whole = getattr(held, window)
            alone = [getattr(m, window).total_return for m in portfolio.alone]
            assert whole.total_return == pytest.approx(np.dot(held.weights, alone), rel=1e-12)


def test_the_curve_joins_the_two_windows_its_figures_measure() -> None:
    portfolio = champion_portfolio([_dossier(STOCK), _dossier(COIN)])
    held = portfolio.held

    curve = portfolio.curve(held)

    assert curve.index.equals(portfolio.values.index)
    assert curve.iloc[0] == pytest.approx(1.0)
    assert held.in_sample is not None
    assert held.forward is not None
    at_formed = curve.loc[portfolio.formed]
    assert at_formed - 1.0 == pytest.approx(held.in_sample.total_return)
    assert curve.iloc[-1] / at_formed - 1.0 == pytest.approx(held.forward.total_return)


def test_without_sessions_after_the_curve_is_the_record_in_sample() -> None:
    last = SESSIONS[-1]
    portfolio = champion_portfolio(
        [
            _dossier(STOCK, holdout=SESSIONS[500], end=last),
            _dossier(COIN, holdout=SESSIONS[500], end=last),
        ]
    )

    curve = portfolio.curve(portfolio.equal)

    assert len(curve) == portfolio.sessions
    assert portfolio.equal.in_sample is not None
    assert curve.iloc[-1] - 1.0 == pytest.approx(portfolio.equal.in_sample.total_return)


def test_a_holiday_is_skipped_never_filled() -> None:
    """SYNTHETIC: the stock misses a session the coin trades; the move across it counts."""
    holiday = SESSIONS[450]
    stock = _autocorrelated(SESSIONS.delete(450), 0.6, seed=3)

    portfolio = champion_portfolio([_dossier(stock), _dossier(COIN)])

    assert holiday.tz_localize("UTC") not in portfolio.values.index
    assert portfolio.sessions == len(SESSIONS) - 1
    assert not portfolio.values.isna().any().any()


def test_the_weights_are_decided_before_the_sessions_they_are_judged_on() -> None:
    """The bars after the portfolio is formed never change its weights."""
    later = STOCK.between(None, SESSIONS[500])
    coin = COIN.between(None, SESSIONS[500])
    short = champion_portfolio([_dossier(later), _dossier(coin)])
    full = champion_portfolio([_dossier(STOCK), _dossier(COIN)])

    assert short.hrp is not None
    assert full.hrp is not None
    assert short.hrp.weights == pytest.approx(full.hrp.weights, rel=1e-12)
    assert short.correlation == full.correlation
    assert short.forward_sessions == 101


def test_the_last_search_to_end_forms_the_portfolio() -> None:
    portfolio = champion_portfolio(
        [_dossier(STOCK), _dossier(COIN, holdout=SESSIONS[350], end=SESSIONS[449])]
    )

    assert portfolio.formed == SESSIONS[449].tz_localize("UTC")
    assert portfolio.forward_sessions == 150


def test_where_both_edges_last_the_sessions_after_confirm_the_portfolio() -> None:
    portfolio = champion_portfolio([_dossier(STOCK), _dossier(COIN)])

    forward = portfolio.held.forward
    assert portfolio.held is portfolio.hrp
    assert forward is not None
    assert portfolio.evidence is forward_evidence(forward.significance.psr)
    assert portfolio.evidence is ForwardEvidence.CONFIRMED


def test_two_strategies_that_move_as_one_are_flagged_not_dropped() -> None:
    twin = _autocorrelated(SESSIONS, 0.6, seed=3, symbol="BBB.MC")  # the same SYNTHETIC bars

    portfolio = champion_portfolio([_dossier(STOCK), _dossier(twin), _dossier(COIN)])

    assert len(portfolio.members) == 3
    assert [(s.first, s.second) for s in portfolio.same_source] == [(0, 1)]
    assert portfolio.same_source[0].correlation == pytest.approx(1.0)
    average = portfolio.average_correlation
    assert average is not None
    assert -1.0 <= average <= 1.0


def test_a_strategy_that_never_trades_leaves_risk_parity_out() -> None:
    portfolio = champion_portfolio([_dossier(STOCK), _dossier(COIN, NEVER)])

    assert portfolio.hrp is None  # a value that never moved has no risk to share
    assert portfolio.held is portfolio.equal
    assert portfolio.correlation[0][1] is None
    assert portfolio.equal.diversification == pytest.approx(1.0)  # flat: offsets nothing


def test_strategies_that_never_trade_have_nothing_to_diversify() -> None:
    portfolio = champion_portfolio([_dossier(STOCK, NEVER), _dossier(COIN, NEVER)])

    assert portfolio.hrp is None
    assert portfolio.equal.diversification is None
    assert portfolio.average_correlation is None
    forward = portfolio.equal.forward
    assert forward is not None
    assert forward.total_return == 0.0
    assert portfolio.evidence is ForwardEvidence.UNMEASURED


def test_without_sessions_after_the_searches_nothing_is_judged() -> None:
    last = SESSIONS[-1]
    portfolio = champion_portfolio(
        [
            _dossier(STOCK, holdout=SESSIONS[500], end=last),
            _dossier(COIN, holdout=SESSIONS[500], end=last),
        ]
    )

    assert portfolio.forward_sessions == 0
    assert portfolio.equal.forward is None
    assert all(m.forward is None for m in portfolio.alone)
    assert portfolio.forward_correlation == ()
    assert portfolio.evidence is ForwardEvidence.UNMEASURED


def test_few_sessions_before_the_portfolio_is_formed_leave_risk_parity_out() -> None:
    early = SESSIONS[MIN_ESTIMATION - 5]
    portfolio = champion_portfolio(
        [
            _dossier(STOCK, holdout=SESSIONS[5], end=early),
            _dossier(COIN, holdout=SESSIONS[5], end=early),
        ]
    )

    assert portfolio.hrp is None
    assert portfolio.equal.in_sample is not None
    assert portfolio.equal.diversification is None


def test_intraday_bars_are_read_once_a_session_of_their_market() -> None:
    """SYNTHETIC hourly bars of a coin beside the stock's daily ones."""
    hours = pd.date_range(SESSIONS[0], SESSIONS[59], freq="h", tz="UTC")
    coin = _autocorrelated(
        hours, 0.3, seed=5, symbol="ETH/USDT", crypto=True, frequency=Frequency.HOUR_1
    )
    stock = STOCK.between(None, SESSIONS[59])

    portfolio = champion_portfolio(
        [
            _dossier(stock, holdout=SESSIONS[30], end=SESSIONS[44]),
            _dossier(
                coin,
                holdout=SESSIONS[30].tz_localize("UTC"),
                end=SESSIONS[44].tz_localize("UTC") + pd.Timedelta(hours=23),
            ),
        ]
    )

    assert portfolio.values.index.equals(SESSIONS[:60].tz_localize("UTC"))
    equity = portfolio.members[1].curve.equity

    def last_of(day: pd.Timestamp) -> float:
        days = pd.DatetimeIndex(equity.index).normalize()
        return float(equity[days == day.tz_localize("UTC")].iloc[-1])

    expected = last_of(SESSIONS[10]) / last_of(SESSIONS[0])
    assert portfolio.values.iloc[10, 1] == pytest.approx(expected)  # each session's last hour


@pytest.mark.parametrize(
    ("members", "problem"),
    [
        (lambda: [_dossier(STOCK)], "2 to 8"),
        (
            lambda: [
                _dossier(_autocorrelated(SESSIONS, 0.6, seed=i, symbol=f"S{i}.MC"))
                for i in range(MAX_MEMBERS + 1)
            ],
            "2 to 8",
        ),
        (lambda: [_dossier(STOCK), _dossier(STOCK)], "once"),
        (
            lambda: [
                _dossier(STOCK),
                _dossier(
                    _autocorrelated(
                        pd.date_range("2023-01-08", periods=200, freq="W-SUN"),
                        0.6,
                        seed=4,
                        symbol="WEEK.MC",
                        frequency=Frequency.WEEK_1,
                    ),
                    holdout=pd.Timestamp("2025-01-05"),
                    end=pd.Timestamp("2025-06-01"),
                ),
            ],
            "a day or less",
        ),
        (
            lambda: [
                _dossier(STOCK),
                _dossier(
                    _autocorrelated(
                        business_days(200, start="2026-01-01"), 0.6, seed=4, symbol="NEW.MC"
                    ),
                    holdout=business_days(200, start="2026-01-01")[100],
                    end=business_days(200, start="2026-01-01")[150],
                ),
            ],
            "fewer than two sessions",
        ),
    ],
)
def test_what_cannot_be_held_together_is_refused(members: object, problem: str) -> None:
    with pytest.raises(DomainError, match=problem):
        champion_portfolio(members())  # type: ignore[operator]


def test_the_threshold_is_a_correlation() -> None:
    with pytest.raises(ValueError, match="threshold"):
        champion_portfolio([_dossier(STOCK), _dossier(COIN)], threshold=0.0)


def _kept(spec: StrategySpec, standing: Standing) -> KeptStrategy:
    return KeptStrategy(
        strategy=spec,
        standing=standing,
        fitness=0.5,
        score=70,
        holdout_sharpe=1.0 if standing is Standing.VALIDATED else -0.5,
        holdout_return=0.1,
        holdout_trades=5,
    )


def _search(
    symbol: str, *kept: KeptStrategy, frequency: Frequency = Frequency.DAY_1
) -> SearchRecord:
    return SearchRecord(
        symbol=symbol,
        frequency=frequency,
        start=SESSIONS[0],
        end=END,
        holdout_start=HOLDOUT,
        preset="fast",
        seed=1,
        direction=SearchDirection.LONG,
        tried=50,
        prior_tried=0,
        refused=0,
        gated=len(kept),
        finalists=tuple(k.definition_hash for k in kept),
        strategies=kept,
    )


def test_the_champion_of_a_market_is_the_best_validated_of_its_latest_search() -> None:
    validated = _kept(MOMENTUM, Standing.VALIDATED)
    newer_candidate = _search("BTC/USDT", _kept(SLOWER, Standing.CANDIDATE))
    older = _search("BTC/USDT", _kept(NEVER, Standing.CANDIDATE), validated)
    oldest = _search("BTC/USDT", _kept(SLOWER, Standing.VALIDATED))
    stock = _search("AAA.MC", _kept(SLOWER, Standing.VALIDATED), validated)
    weekly = _search("AAA.MC", validated, frequency=Frequency.WEEK_1)
    nothing = _search("ETH/USDT", _kept(SLOWER, Standing.CANDIDATE))

    found = champions([newer_candidate, older, stock, nothing, oldest, weekly])

    assert [(s.symbol, s.frequency, k.definition_hash) for s, k in found] == [
        ("BTC/USDT", Frequency.DAY_1, MOMENTUM.definition_hash),  # a candidate never is
        ("AAA.MC", Frequency.DAY_1, SLOWER.definition_hash),  # its best first
        ("AAA.MC", Frequency.WEEK_1, MOMENTUM.definition_hash),  # another market
    ]
    assert found[0][0] is older
    assert champions([newer_candidate, older, stock], limit=1) == found[:1]


@pytest.mark.parametrize(
    ("psr", "evidence"),
    [
        (None, ForwardEvidence.UNMEASURED),
        (float("nan"), ForwardEvidence.UNMEASURED),
        (0.95, ForwardEvidence.CONFIRMED),
        (0.5, ForwardEvidence.UNDECIDED),
        (0.05, ForwardEvidence.CONTRADICTED),
    ],
)
def test_a_record_no_selection_saw_is_judged_by_its_psr(
    psr: float | None, evidence: ForwardEvidence
) -> None:
    assert forward_evidence(psr) is evidence
