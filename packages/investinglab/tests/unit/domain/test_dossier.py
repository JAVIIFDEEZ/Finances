"""The dossier of a kept strategy: its evidence beside what came after (ADR-0088)."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.backtest import CostModel
from investinglab.analytics.search import (
    Block,
    GeneticConfig,
    Leg,
    Operator,
    Slope,
    StrategySpec,
    Threshold,
)
from investinglab.domain import (
    KeptStrategy,
    LaboratoryConfig,
    PriceSeries,
    RobustnessBudget,
    SearchRecord,
    Standing,
    backtest_strategy,
    laboratory,
    market_costs,
)
from investinglab.domain.dossier import (
    FORWARD_CONFIDENCE,
    ForwardEvidence,
    StrategyDossier,
    Stretch,
    strategy_dossier,
)
from investinglab.domain.errors import DomainError
from support.factories import make_series

SMA_3 = Leg("SMA", {"window": 3})
MOMENTUM = StrategySpec(
    entry=Block((Slope(SMA_3, Operator.RISING, 1),)),
    exit=Block((Slope(SMA_3, Operator.FALLING, 1),)),
)
NEVER = StrategySpec(
    entry=Block((Threshold(Leg("RSI", {"window": 14}), Operator.LT, -1.0),)),
    exit=MOMENTUM.exit,
)
COSTS = CostModel(commission_bps=10.0, slippage_bps=5.0)


def _autocorrelated(n: int, phi: float, *, seed: int) -> PriceSeries:
    """SYNTHETIC bars whose returns follow an AR(1): momentum earns while ``phi`` > 0."""
    rng = np.random.default_rng(seed)
    shocks = rng.normal(0.0, 0.015, n)
    steps = np.zeros(n)
    for t in range(1, n):
        steps[t] = phi * steps[t - 1] + shocks[t]
    close = 100.0 * np.exp(np.cumsum(steps))
    opens = np.concatenate(([close[0]], close[:-1]))
    base = make_series(close)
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


EDGE = _autocorrelated(600, 0.6, seed=3)
INDEX = EDGE.bars.index
HOLDOUT, END = INDEX[300], INDEX[399]


def _kept(series: PriceSeries, spec: StrategySpec = MOMENTUM) -> KeptStrategy:
    """What a search would have kept of ``spec``: its holdout on the bars it had."""
    holdout = backtest_strategy(series.between(None, END), spec, costs=COSTS, trade_from=HOLDOUT)
    sharpe = holdout.sharpe() if holdout.trades else None
    return KeptStrategy(
        strategy=spec,
        standing=Standing.VALIDATED if sharpe is not None and sharpe > 0 else Standing.CANDIDATE,
        fitness=0.5,
        score=80,
        holdout_sharpe=sharpe,
        holdout_return=holdout.total_return,
        holdout_trades=len(holdout.trades),
    )


def test_each_period_is_its_own_backtest_and_the_holdout_reproduces() -> None:
    kept = _kept(EDGE)

    dossier = strategy_dossier(EDGE, kept, holdout_start=HOLDOUT, search_end=END, costs=COSTS)

    search, holdout, since = dossier.periods
    assert (search.stretch, holdout.stretch, since.stretch) == tuple(Stretch)
    assert (search.start, search.end, search.bars) == (INDEX[0], INDEX[299], 300)
    assert (holdout.start, holdout.end, holdout.bars) == (HOLDOUT, END, 100)
    assert (since.start, since.end, since.bars) == (INDEX[400], INDEX[-1], 200)
    assert dossier.since is since
    assert dossier.holdout is holdout
    assert dossier.reproduced
    assert (holdout.trades, holdout.sharpe) == (kept.holdout_trades, kept.holdout_sharpe)
    assert dossier.curve.equity.index.equals(INDEX)  # one curve over every bar
    for period in dossier.periods:
        assert period.result.equity.iloc[0] <= period.result.config.initial_capital  # flat
        assert period.max_drawdown is not None
        assert period.max_drawdown <= 0
        assert np.isfinite(period.buy_and_hold)


def test_where_the_edge_lasts_the_bars_since_confirm_it() -> None:
    dossier = strategy_dossier(
        EDGE, _kept(EDGE), holdout_start=HOLDOUT, search_end=END, costs=COSTS
    )

    since = dossier.since
    assert since is not None
    assert since.psr is not None
    assert since.psr >= FORWARD_CONFIDENCE
    assert dossier.evidence is ForwardEvidence.CONFIRMED
    assert since.bars_needed is not None
    assert since.bars_needed < since.bars


def test_where_the_edge_turns_the_bars_since_contradict_it() -> None:
    """SYNTHETIC: momentum on bars whose returns then mean-revert hard."""
    turned = _autocorrelated(600, -0.6, seed=3)
    spliced = EDGE.with_bars(
        pd.concat([EDGE.bars.iloc[:400], _rescaled(turned, EDGE).bars.iloc[400:]])
    )

    dossier = strategy_dossier(
        spliced, _kept(spliced), holdout_start=HOLDOUT, search_end=END, costs=COSTS
    )

    assert dossier.reproduced  # what came after does not touch what was judged
    assert dossier.evidence is ForwardEvidence.CONTRADICTED
    since = dossier.since
    assert since is not None
    assert since.bars_needed == float("inf")


def _rescaled(series: PriceSeries, onto: PriceSeries) -> PriceSeries:
    """``series`` scaled to join ``onto`` at bar 400 without a gap."""
    factor = onto.bars["close"].iloc[399] / series.bars["close"].iloc[399]
    return series.with_bars(
        series.bars.assign(**{c: series.bars[c] * factor for c in ("open", "high", "low", "close")})
    )


def test_with_other_costs_or_other_data_it_does_not_reproduce() -> None:
    kept = _kept(EDGE)
    dearer = CostModel(commission_bps=60.0, slippage_bps=5.0)

    dossier = strategy_dossier(EDGE, kept, holdout_start=HOLDOUT, search_end=END, costs=dearer)
    flattered = replace(kept, holdout_return=kept.holdout_return + 0.01)

    assert not dossier.reproduced
    assert not replace(dossier, kept=flattered).reproduced
    assert not replace(
        dossier, kept=replace(kept, holdout_trades=kept.holdout_trades + 1)
    ).reproduced


def test_a_strategy_that_never_trades_is_unmeasured() -> None:
    kept = _kept(EDGE, NEVER)
    assert (kept.holdout_trades, kept.holdout_sharpe) == (0, None)

    dossier = strategy_dossier(EDGE, kept, holdout_start=HOLDOUT, search_end=END, costs=COSTS)

    assert dossier.reproduced  # no trades, no ratio, both times
    assert dossier.evidence is ForwardEvidence.UNMEASURED
    since = dossier.since
    assert since is not None
    assert (since.trades, since.sharpe, since.psr, since.bars_needed) == (0, None, None, None)


def test_a_search_that_reaches_the_last_bar_has_nothing_since() -> None:
    searched = EDGE.between(None, END)

    dossier = strategy_dossier(
        searched, _kept(EDGE), holdout_start=HOLDOUT, search_end=END, costs=COSTS
    )

    assert [p.stretch for p in dossier.periods] == [Stretch.SEARCH, Stretch.HOLDOUT]
    assert dossier.since is None
    assert dossier.evidence is ForwardEvidence.UNMEASURED


@pytest.mark.parametrize(
    ("holdout", "end"),
    [(INDEX[0], END), (HOLDOUT, INDEX[-1] + pd.Timedelta(days=1)), (END, HOLDOUT)],
    ids=["no-search", "past-the-bars", "reversed"],
)
def test_bars_that_do_not_cover_the_search_are_refused(
    holdout: pd.Timestamp, end: pd.Timestamp
) -> None:
    with pytest.raises(DomainError, match="do not cover"):
        strategy_dossier(EDGE, _kept(EDGE), holdout_start=holdout, search_end=end, costs=COSTS)


def test_a_dossier_keeps_its_periods_in_order() -> None:
    dossier = strategy_dossier(
        EDGE, _kept(EDGE), holdout_start=HOLDOUT, search_end=END, costs=COSTS
    )

    with pytest.raises(DomainError, match="its search, its holdout"):
        replace(dossier, periods=dossier.periods[::-1])
    with pytest.raises(DomainError, match="its search, its holdout"):
        StrategyDossier(
            kept=dossier.kept,
            search_start=dossier.search_start,
            holdout_start=HOLDOUT,
            search_end=END,
            periods=dossier.periods[1:],
            curve=dossier.curve,
        )


def test_a_market_s_costs_are_cut_to_each_period() -> None:
    market = market_costs(EDGE, "XMAD")
    kept = _kept(EDGE)

    dossier = strategy_dossier(EDGE, kept, holdout_start=HOLDOUT, search_end=END, costs=market)

    assert dossier.holdout.result.market is not None
    assert dossier.holdout.result.equity.index.equals(INDEX[300:400])


def test_the_dossier_reproduces_what_the_laboratory_kept() -> None:
    """The Laboratory's own holdout, on the bars it searched, measured again (ADR-0087)."""
    searched = EDGE.between(None, END)
    settings = LaboratoryConfig(
        search=GeneticConfig(
            population_size=8, generations=3, elitism=1, random_injection=1, hall_of_fame_size=4
        ),
        budget=RobustnessBudget(neighbours=2, permutations=120, simulations=50, splits=2),
        finalists=1,
        attempts=3,
        restarts=2,
        trials=8,
    )
    found = laboratory(searched, config=settings, costs=COSTS)
    record = SearchRecord.of(found, symbol="EDGE", preset="custom")
    if not record.strategies:
        pytest.skip("the search kept nothing on these SYNTHETIC bars")

    for kept in record.strategies:
        dossier = strategy_dossier(
            EDGE, kept, holdout_start=found.holdout_start, search_end=found.end, costs=COSTS
        )
        assert dossier.reproduced
        assert dossier.since is not None
        assert dossier.since.bars == 200
