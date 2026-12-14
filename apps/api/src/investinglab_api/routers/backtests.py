"""Backtests: a strategy on one symbol with its market's costs, and what they can be told.

``POST /api/v1/backtests`` answers within the request; ``POST /api/v1/jobs/backtests`` runs
the same in the background, for what may take longer (years of intraday bars).
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter

from investinglab.analytics.patterns import PATTERNS
from investinglab.analytics.search import (
    CLASSICS,
    MAX_CONDITIONS,
    MIN_NEGATED_LOOKBACK,
    REGIME_ADX_WINDOW,
    STRATEGIES,
)
from investinglab.analytics.technical import CATALOGUE
from investinglab.domain.costs import COST_PROFILES
from investinglab_api import use_cases
from investinglab_api.dependencies import ToolkitDep
from investinglab_api.mappers import (
    backtest_out,
    classic_out,
    copy_out,
    cost_profile_out,
    grammar_out,
    named_strategy_out,
    strategy_check_out,
    strategy_comparison_out,
)
from investinglab_api.routers import problems
from investinglab_api.schemas.backtest import (
    BacktestIn,
    BacktestOut,
    ClassicOut,
    CostProfileOut,
    StrategyIn,
)
from investinglab_api.schemas.copying import CopyIn, CopyOut
from investinglab_api.schemas.strategies import GrammarOut, NamedStrategyOut, StrategyCheckOut
from investinglab_api.schemas.strategy_comparison import (
    CompareStrategiesIn,
    StrategyComparisonOut,
)

__all__ = ["router"]

router = APIRouter(prefix="/api/v1", tags=["backtests"])


@router.post(
    "/backtests",
    summary="Backtest a strategy",
    response_model=BacktestOut,
    responses=problems(404, 422, 503, 504),
)
async def backtests(body: BacktestIn, toolkit: ToolkitDep) -> BacktestOut:
    """Trade a strategy on one symbol with the costs of its market (ADR-0050, ADR-0051).

    A year of history before `start` warms its indicators up; it trades from `start`. The
    costs are the profile's (where the symbol trades by default): its commission, the tax
    of each day's purchases, the borrow of a short and, for a perpetual, the funding its
    venue published.
    """
    result = await use_cases.backtest(toolkit, body)
    return await asyncio.to_thread(backtest_out, result)


@router.post(
    "/backtests/compare",
    summary="Compare strategies",
    response_model=StrategyComparisonOut,
    responses=problems(404, 422, 503, 504),
)
async def compare_strategies(
    body: CompareStrategiesIn, toolkit: ToolkitDep
) -> StrategyComparisonOut:
    """Which of two to four strategies is better on the same bars, if any (ADR-0080).

    Each one is backtested as `POST /api/v1/backtests` does, on one download of the bars and
    with the same costs. Every pair is compared: the correlation of their returns and the
    difference of their Sharpe ratios with its interval (Ledoit and Wolf's paired test), its
    p-value corrected by Holm for the pairs tested together. A strategy leads only when it
    beats every other one by a difference that survives the correction; otherwise `leader`
    is `null`: the bars do not tell them apart.
    """
    result = await use_cases.compare_strategies(toolkit, body)
    return await asyncio.to_thread(strategy_comparison_out, result)


@router.post(
    "/backtests/copy",
    summary="Copy a leader's trades",
    response_model=CopyOut,
    responses=problems(404, 422, 503, 504),
)
async def copy_leader(body: CopyIn, toolkit: ToolkitDep) -> CopyOut:
    """What copying a leader's published trades would have earned (ADR-0062).

    Each trade is copied at the open of the first bar after it was published, then up to
    `delays` bars late, with the costs of the market like any backtest. The answer says what
    the leader earned at their prices and what the bars, the costs and each bar of delay took
    from it, and counts the trades it could not copy instead of making them up.
    """
    result = await use_cases.copy_leader(toolkit, body)
    return await asyncio.to_thread(copy_out, result)


@router.get(
    "/strategies/classics",
    summary="List the classic strategies",
    response_model=list[ClassicOut],
)
async def list_classics() -> list[ClassicOut]:
    """The classic strategies written in the grammar (CryptoWorld's seeds), by name."""
    return [classic_out(name, spec) for name, spec in CLASSICS.items()]


@router.get(
    "/strategies",
    summary="List the strategies with a name",
    response_model=list[NamedStrategyOut],
)
async def list_strategies() -> list[NamedStrategyOut]:
    """The classics, then the library of published rules (ADR-0072), each with its origin.

    Any of them can be backtested by its `name`. Where the grammar can only approximate the
    published rule, `approximation` says how it departs from it.
    """
    return [named_strategy_out(entry) for entry in STRATEGIES.values()]


@router.get(
    "/strategies/grammar",
    summary="What a strategy can say",
    response_model=GrammarOut,
)
async def strategy_grammar() -> GrammarOut:
    """The indicators and price patterns a condition can read, and the grammar's limits.

    What a client needs to build a strategy of its own (ADR-0050): each indicator with its
    parameters, whether it is an oscillator (it takes a threshold) or a level (compared with
    or crossed by another level), and each pattern with its family and warm-up.
    """
    return grammar_out(
        CATALOGUE.values(),
        PATTERNS.values(),
        max_conditions=MAX_CONDITIONS,
        min_negated_lookback=MIN_NEGATED_LOOKBACK,
        regime_adx_window=REGIME_ADX_WINDOW,
    )


@router.post(
    "/strategies/check",
    summary="Check a strategy",
    response_model=StrategyCheckOut,
    responses=problems(422),
)
async def check_strategy(body: StrategyIn) -> StrategyCheckOut:
    """Whether the grammar accepts a strategy, without backtesting it.

    The answer is its canonical form, with every parameter written, and its hash; a strategy
    the grammar refuses answers `422` (`invalid-request`), saying where (`exit.conditions[1]...`).
    """
    return strategy_check_out(body.to_spec())


@router.get(
    "/cost-profiles",
    summary="List the markets' cost profiles",
    response_model=list[CostProfileOut],
)
async def list_cost_profiles() -> list[CostProfileOut]:
    """Each market's costs (ADR-0051).

    Published fees with their sources and date, the assumptions said as such, and what a
    backtest leaves out.
    """
    return [cost_profile_out(profile) for profile in COST_PROFILES.values()]
