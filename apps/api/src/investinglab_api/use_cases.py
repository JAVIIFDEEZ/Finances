"""Use cases of the API: orchestration of toolkit calls, nothing computed here.

Each function gathers what one endpoint needs from the core (downloads through the toolkit,
domain methods for the analytics) and returns domain objects; the routers map them to
schemas. CPU-heavy work (backtests, Monte Carlo, optimisation) runs in a worker thread so
the event loop keeps serving other requests.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import TYPE_CHECKING

import pandas as pd

from investinglab.analytics.labeling import Barriers
from investinglab.analytics.metamodel import MetaModelConfig
from investinglab.domain import LeaderLog, LeaderSide, LeaderTrade, align, weight_problems
from investinglab.domain.champions import MIN_MEMBERS, champions
from investinglab.domain.conviction import ConvictionConfig
from investinglab.domain.errors import DomainError, InvalidPortfolioError
from investinglab.domain.laboratory import SearchRecord, family_symbol
from investinglab.domain.predictions import track_record
from investinglab.ports import RecordNotFoundError, StoredStrategy, next_night
from investinglab.services import DataUnavailableError

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from uuid import UUID

    from investinglab.analytics.search import Generation
    from investinglab.domain import Portfolio, PriceSeries
    from investinglab.domain.backtest import BacktestResult
    from investinglab.domain.champions import ChampionPortfolio
    from investinglab.domain.comparison import StrategyComparison
    from investinglab.domain.conviction import ConvictionOverlay
    from investinglab.domain.copying import CopyResult
    from investinglab.domain.dossier import StrategyDossier
    from investinglab.domain.fundamentals import (
        FinancialStatements,
        ShareSplits,
        StatementPeriod,
    )
    from investinglab.domain.incubation import IncubationPlan, IncubationVerdict
    from investinglab.domain.laboratory import Laboratory
    from investinglab.domain.metrics import RiskMetrics
    from investinglab.domain.optimization import EfficientFrontier, OptimizationResult
    from investinglab.domain.parameter_space import ParameterPermutation
    from investinglab.domain.planning import PlanResult
    from investinglab.domain.portfolio_incubation import (
        PortfolioIncubationPlan,
        PortfolioIncubationVerdict,
    )
    from investinglab.domain.predictions import DirectionForecast, Resolution, TrackRecord
    from investinglab.domain.retests import Retest, RetestCascade
    from investinglab.domain.robustness import StrategyRobustness
    from investinglab.domain.simulation import SimulationResult
    from investinglab.domain.time import Frequency
    from investinglab.domain.valuation import Valuation
    from investinglab.ports import (
        IncubationStore,
        PortfolioIncubationStore,
        PredictionStore,
        SearchFamily,
        SearchRegistry,
        StoredCall,
        StoredIncubation,
        StoredPortfolioIncubation,
        StoredSearch,
        Watch,
        WatchStore,
    )
    from investinglab.services import BatchResult
    from investinglab.toolkit import AsyncToolkit
    from investinglab_api.schemas.analysis import OptimizationIn, PlanIn, SimulationIn
    from investinglab_api.schemas.backtest import BacktestIn
    from investinglab_api.schemas.conviction import ConvictionIn
    from investinglab_api.schemas.copying import CopyIn
    from investinglab_api.schemas.direction import DirectionIn
    from investinglab_api.schemas.incubation import IncubationOut
    from investinglab_api.schemas.laboratory import LaboratoryIn, WatchIn
    from investinglab_api.schemas.market import CompareRequest
    from investinglab_api.schemas.parameter_space import ParameterSpaceIn
    from investinglab_api.schemas.portfolio import PortfolioIn
    from investinglab_api.schemas.portfolio_incubation import PortfolioIncubationOut
    from investinglab_api.schemas.retests import RetestsIn
    from investinglab_api.schemas.robustness import RobustnessIn
    from investinglab_api.schemas.strategy_comparison import CompareStrategiesIn

__all__ = [
    "Comparison",
    "PortfolioAnalytics",
    "accept_weights",
    "build_portfolio",
    "compare",
    "optimize",
    "plan",
    "portfolio_analytics",
    "risk_free_rates",
    "simulate",
    "validate_weights",
    "watch_market",
]


@dataclass(frozen=True, slots=True)
class Comparison:
    """Instruments compared on a common footing."""

    batch: BatchResult[PriceSeries]
    metrics: dict[str, RiskMetrics]
    correlation: pd.DataFrame | None


@dataclass(frozen=True, slots=True)
class Dossier:
    """A kept strategy's dossier with its search and the incubations that follow it."""

    search: StoredSearch
    strategy: StoredStrategy
    dossier: StrategyDossier
    incubations: tuple[StoredIncubation, ...]


@dataclass(frozen=True, slots=True)
class Champions:
    """Saved strategies held together across their markets, and how they were chosen."""

    strategies: tuple[StoredStrategy, ...]
    portfolio: ChampionPortfolio
    champions: bool


@dataclass(frozen=True, slots=True)
class PortfolioAnalytics:
    """A built portfolio and its metrics with the point-in-time risk-free rate."""

    portfolio: Portfolio
    metrics: RiskMetrics


async def fundamentals(
    toolkit: AsyncToolkit, symbol: str, period: StatementPeriod, known_on: date | None
) -> tuple[FinancialStatements, ShareSplits | None]:
    """An issuer's statements, only those public by ``known_on`` when it is given (ADR-0082).

    With its splits when a source gives them, so that earnings per share compare across a
    split (ADR-0083); without them, the shares are as reported.

    Raises:
        DataUnavailableError: No source has statements of ``symbol``, or none was public yet
            on ``known_on`` (a 404, nothing to retry).
    """
    statements = await toolkit.statements(symbol, period)
    try:
        splits: ShareSplits | None = await toolkit.splits(symbol)
    except DataUnavailableError:
        splits = None
    if known_on is None:
        return statements, splits
    public = statements.known_on(known_on)
    if public is None:
        raise DataUnavailableError(
            symbol,
            (),
            reason=f"none of the {period.value} statements of {symbol} was public on {known_on}",
        )
    return public, splits


async def valuation(
    toolkit: AsyncToolkit,
    symbol: str,
    period: StatementPeriod,
    end: date | None,
    shares_per_unit: float = 1.0,
) -> Valuation:
    """An issuer's valuation on each session up to ``end`` (ADR-0083).

    Over its whole history: the window shown is counted back from its last session, not from
    today, so that a share that stopped trading still has one.

    Raises:
        DataUnavailableError: No prices, statements or splits for ``symbol`` (a 404 when no
            source has them).
        DomainError: No session has a fixing to convert its accounts with (a 422).
    """
    return await toolkit.valuation(symbol, period=period, end=end, shares_per_unit=shares_per_unit)


async def compare(toolkit: AsyncToolkit, request: CompareRequest) -> Comparison:
    """Download the instruments concurrently and compute their metrics and correlation.

    Raises:
        DataUnavailableError: If none of the instruments could be obtained.
    """
    batch = await toolkit.many(
        request.symbols, start=request.start, end=request.end, frequency=request.frequency
    )
    if not batch.succeeded:
        attempts = tuple(a for failure in batch.failed.values() for a in failure.attempts)
        raise DataUnavailableError(", ".join(request.symbols), attempts)
    metrics = {symbol: await toolkit.metrics(series) for symbol, series in batch.succeeded.items()}
    series = list(batch.succeeded.values())
    correlation = await asyncio.to_thread(align(series).correlation) if len(series) > 1 else None
    return Comparison(batch=batch, metrics=metrics, correlation=correlation)


def validate_weights(request: PortfolioIn) -> list[str]:
    """Problems of the target weights, before downloading anything (empty when valid)."""
    pairs = [(holding.symbol, holding.weight) for holding in request.holdings]
    return weight_problems(pairs, allow_short=request.allow_short)


def accept_weights(request: PortfolioIn) -> None:
    """Refuse to store a portfolio whose weights break the domain's rules.

    Raises:
        InvalidPortfolioError: With every problem found.
    """
    found = validate_weights(request)
    if found:
        raise InvalidPortfolioError(request.name, found)


async def build_portfolio(toolkit: AsyncToolkit, request: PortfolioIn) -> Portfolio:
    """Download the holdings, convert them to the base currency and build the portfolio."""
    return await toolkit.portfolio(
        request.name,
        request.weights,
        base_currency=request.base_currency,
        start=request.start,
        end=request.end,
        frequency=request.frequency,
        rebalance=request.rebalance.to_policy(),
        allow_short=request.allow_short,
    )


async def portfolio_analytics(toolkit: AsyncToolkit, request: PortfolioIn) -> PortfolioAnalytics:
    """The portfolio and its metrics, with its history computed once in a worker thread."""
    portfolio = await build_portfolio(toolkit, request)
    await asyncio.to_thread(portfolio.backtest)  # memoised: the mapper reuses it
    metrics = await toolkit.metrics(portfolio)
    return PortfolioAnalytics(portfolio=portfolio, metrics=metrics)


async def simulate(toolkit: AsyncToolkit, request: SimulationIn) -> SimulationResult:
    """Monte Carlo of the portfolio's value."""
    portfolio = await build_portfolio(toolkit, request.portfolio)
    return await asyncio.to_thread(portfolio.monte_carlo, request.to_config())


async def optimize(
    toolkit: AsyncToolkit, request: OptimizationIn
) -> tuple[OptimizationResult, EfficientFrontier | None]:
    """Optimal weights and, when points are asked for, the efficient frontier."""
    portfolio = await build_portfolio(toolkit, request.portfolio)
    config = request.to_config()
    result = await asyncio.to_thread(portfolio.optimize, config)
    if request.frontier_points == 0:
        return result, None
    frontier = await asyncio.to_thread(
        portfolio.efficient_frontier, config, points=request.frontier_points
    )
    return result, frontier


async def plan(toolkit: AsyncToolkit, request: PlanIn) -> PlanResult:
    """Monte Carlo of a savings plan invested in the portfolio."""
    portfolio = await build_portfolio(toolkit, request.portfolio)
    return await asyncio.to_thread(portfolio.savings_plan, request.to_plan(), request.to_config())


async def risk_free_rates(
    toolkit: AsyncToolkit, currency: str, start: date, end: date | None
) -> pd.Series:
    """The point-in-time risk-free rate of every business day between two dates."""
    last = end or datetime.now(UTC).date()
    days = pd.bdate_range(start=start, end=last)
    return await toolkit.risk_free(currency, days)


async def backtest(toolkit: AsyncToolkit, request: BacktestIn) -> BacktestResult:
    """A strategy on one symbol with the costs of its market (ADR-0051)."""
    return await toolkit.backtest(
        request.symbol,
        request.to_strategy(),
        start=request.start,
        end=request.end,
        frequency=request.frequency,
        profile=request.profile,
        taxable=request.taxable,
        commission_bps=request.commission_bps,
        minimum_commission=request.minimum_commission,
        slippage_bps=request.slippage_bps,
        initial_capital=request.initial_capital,
    )


async def compare_strategies(
    toolkit: AsyncToolkit, request: CompareStrategiesIn
) -> StrategyComparison:
    """Two to four strategies on the same bars with the same costs, compared (ADR-0080)."""
    return await toolkit.compare(
        request.symbol,
        request.to_strategies(),
        start=request.start,
        end=request.end,
        frequency=request.frequency,
        profile=request.profile,
        taxable=request.taxable,
        commission_bps=request.commission_bps,
        minimum_commission=request.minimum_commission,
        slippage_bps=request.slippage_bps,
        initial_capital=request.initial_capital,
        level=request.level,
    )


async def copy_leader(toolkit: AsyncToolkit, request: CopyIn) -> CopyResult:
    """What copying a leader's published trades would have earned (ADR-0062)."""
    log = LeaderLog(
        leader=request.leader,
        source=request.source,
        trades=tuple(
            LeaderTrade(
                executed_at=pd.Timestamp(trade.executed_at),
                published_at=pd.Timestamp(trade.published_at or trade.executed_at),
                side=LeaderSide(trade.side),
                quantity=trade.quantity,
                price=trade.price,
            )
            for trade in request.trades
        ),
    )
    return await toolkit.copy_leader(
        request.symbol,
        log,
        start=request.start,
        end=request.end,
        frequency=request.frequency,
        profile=request.profile,
        taxable=request.taxable,
        commission_bps=request.commission_bps,
        minimum_commission=request.minimum_commission,
        slippage_bps=request.slippage_bps,
        initial_capital=request.initial_capital,
        delays=request.delays,
    )


async def robustness(toolkit: AsyncToolkit, request: RobustnessIn) -> StrategyRobustness:
    """Every robustness control of a strategy and its verdict (ADR-0055)."""
    return await toolkit.robustness(
        request.symbol,
        request.to_strategy(),
        start=request.start,
        end=request.end,
        frequency=request.frequency,
        profile=request.profile,
        taxable=request.taxable,
        commission_bps=request.commission_bps,
        minimum_commission=request.minimum_commission,
        slippage_bps=request.slippage_bps,
        initial_capital=request.initial_capital,
        preset=request.preset,
    )


async def retests(
    toolkit: AsyncToolkit,
    request: RetestsIn,
    on_retest: Callable[[Retest], None] | None = None,
) -> RetestCascade:
    """The retest cascade of a strategy: what its result depends on (ADR-0063)."""
    return await toolkit.retests(
        request.symbol,
        request.to_strategy(),
        start=request.start,
        end=request.end,
        frequency=request.frequency,
        profile=request.profile,
        taxable=request.taxable,
        commission_bps=request.commission_bps,
        minimum_commission=request.minimum_commission,
        slippage_bps=request.slippage_bps,
        initial_capital=request.initial_capital,
        noise_runs=request.noise_runs,
        seed=request.seed,
        on_retest=on_retest,
    )


async def parameter_space(
    toolkit: AsyncToolkit,
    request: ParameterSpaceIn,
    progress: Callable[[float], None] | None = None,
) -> ParameterPermutation | None:
    """A strategy's whole parameter space, backtested: SPP (ADR-0064)."""
    return await toolkit.parameter_permutation(
        request.symbol,
        request.to_strategy(),
        start=request.start,
        end=request.end,
        frequency=request.frequency,
        profile=request.profile,
        taxable=request.taxable,
        commission_bps=request.commission_bps,
        minimum_commission=request.minimum_commission,
        slippage_bps=request.slippage_bps,
        initial_capital=request.initial_capital,
        points=request.points,
        max_combos=request.max_combos,
        seed=request.seed,
        progress=progress,
    )


def conviction_config(request: ConvictionIn) -> ConvictionConfig:
    """The overlay a request asks for: its barriers and its forest's seed, the rest as is."""
    barriers = Barriers(
        profit_mult=request.profit_mult, stop_mult=request.stop_mult, horizon=request.horizon
    )
    return ConvictionConfig(barriers=barriers, meta=MetaModelConfig(seed=request.seed))


async def conviction(toolkit: AsyncToolkit, request: ConvictionIn) -> ConvictionOverlay:
    """A strategy sized by its meta-model's conviction, measured out of sample (ADR-0066)."""
    return await toolkit.conviction(
        request.symbol,
        request.to_strategy(),
        start=request.start,
        end=request.end,
        frequency=request.frequency,
        profile=request.profile,
        taxable=request.taxable,
        commission_bps=request.commission_bps,
        minimum_commission=request.minimum_commission,
        slippage_bps=request.slippage_bps,
        initial_capital=request.initial_capital,
        config=conviction_config(request),
    )


async def laboratory(
    toolkit: AsyncToolkit,
    request: LaboratoryIn,
    on_generation: Callable[[int, Generation], None] | None = None,
    *,
    searches: SearchRegistry | None = None,
    owner: str = "",
) -> Laboratory:
    """A search for strategies on one symbol and the gate of its best (ADR-0060).

    Given the owner's registry, the gate is also deflated by the trials of the owner's
    earlier searches of the market, and the search is recorded once it ends (ADR-0076). One
    that fails or is cancelled is not recorded: nothing was selected from it.
    """
    prior = 0
    if searches is not None:
        prior = await searches.tried(owner, request.symbol, request.frequency)
    found = await toolkit.laboratory(
        request.symbol,
        start=request.start,
        end=request.end,
        frequency=request.frequency,
        profile=request.profile,
        taxable=request.taxable,
        commission_bps=request.commission_bps,
        minimum_commission=request.minimum_commission,
        slippage_bps=request.slippage_bps,
        initial_capital=request.initial_capital,
        preset=request.preset,
        direction=request.direction,
        seed=request.seed,
        on_generation=on_generation,
        prior_trials=prior,
    )
    if searches is not None:
        record = SearchRecord.of(found, symbol=request.symbol, preset=request.preset)
        await searches.record(owner, record)
    return found


async def laboratory_searches(
    searches: SearchRegistry,
    owner: str,
    *,
    symbol: str | None,
    frequency: Frequency | None,
    limit: int,
) -> tuple[tuple[SearchFamily, ...], tuple[StoredSearch, ...]]:
    """The markets the owner has searched and their most recent searches (ADR-0076)."""
    families = await searches.families(owner)
    if symbol is not None:
        families = tuple(f for f in families if f.symbol == family_symbol(symbol))
    if frequency is not None:
        families = tuple(f for f in families if f.frequency == frequency)
    found = await searches.list(owner, symbol=symbol, frequency=frequency, limit=limit)
    return families, found


async def watch_market(
    watches: WatchStore, owner: str, request: WatchIn, *, nightly_at: time, now: datetime
) -> tuple[Watch, bool]:
    """Have the Laboratory search a market every night from the next one (ADR-0077).

    The watch keeps the request but its market, which is the watch's own: each night adds it,
    a new seed and the whole history.
    """
    parameters = request.model_dump(mode="json", exclude={"symbol", "frequency"})
    return await watches.watch(
        owner,
        request.symbol,
        request.frequency,
        parameters,
        first_night=next_night(now, nightly_at),
    )


async def keep_call(
    store: PredictionStore | None, owner: str, found: DirectionForecast
) -> tuple[StoredCall, bool] | None:
    """Keep the call on the latest bar in the owner's record; ``None`` if there is none to keep.

    A call on the past is a backtest and is not kept; nor is anything without a store.
    """
    if store is None or found.record is None:
        return None
    return await store.record(owner, found.record)


async def prediction_history(
    store: PredictionStore, owner: str, symbol: str | None
) -> tuple[tuple[StoredCall, Resolution], ...]:
    """The owner's calls with their outcomes, in the order they were made."""
    return await store.history(owner, symbol=symbol)


async def prediction_track_record(
    store: PredictionStore, owner: str, symbol: str | None
) -> TrackRecord:
    """What the owner's live calls are worth (ADR-0070): hits, coverage and drift."""
    entries = await store.history(owner, symbol=symbol)
    return await asyncio.to_thread(
        track_record, [(stored.record, resolution) for stored, resolution in entries]
    )


async def direction(toolkit: AsyncToolkit, request: DirectionIn) -> DirectionForecast:
    """The direction model on a symbol: its call on the last bar and what it is worth."""
    return await toolkit.direction(
        request.symbol,
        start=request.start,
        end=request.end,
        frequency=request.frequency,
        horizon=request.horizon,
        alpha=request.alpha,
        seed=request.seed,
    )


async def _judgeable(toolkit: AsyncToolkit, plans: Sequence[IncubationPlan]) -> None:
    """Fail unless each market's bars answer and its costs resolve (ADR-0090).

    What is fixed is kept for good, and the same one fixed again is the first: one that could
    never be judged must never be fixed.
    """
    await asyncio.gather(
        *(
            toolkit.incubation_costs(
                plan.symbol,
                frequency=plan.frequency,
                profile=plan.profile,
                taxable=plan.taxable,
                commission_bps=plan.commission_bps,
                minimum_commission=plan.minimum_commission,
                slippage_bps=plan.slippage_bps,
            )
            for plan in plans
        )
    )


async def fix_incubation(
    toolkit: AsyncToolkit, store: IncubationStore, owner: str, plan: IncubationPlan
) -> tuple[StoredIncubation, bool]:
    """Fix a strategy now (ADR-0075); the same one on the same market returns the first.

    Nothing is fixed that could not be judged: its bars and its market's costs are checked
    first.
    """
    await _judgeable(toolkit, (plan,))
    return await store.fix(owner, plan)


async def incubations(store: IncubationStore, owner: str) -> tuple[StoredIncubation, ...]:
    """Every strategy the owner has fixed, from the most recently fixed."""
    return await store.list(owner)


async def fix_portfolio_incubation(
    toolkit: AsyncToolkit,
    store: PortfolioIncubationStore,
    owner: str,
    plan: PortfolioIncubationPlan,
) -> tuple[StoredPortfolioIncubation, bool]:
    """Fix a portfolio now (ADR-0090); the same members and weights return the first.

    Nothing is fixed that could not be judged: each member's bars and its market's costs
    are checked first.
    """
    await _judgeable(toolkit, plan.plans())
    return await store.fix(owner, plan)


async def portfolio_incubations(
    store: PortfolioIncubationStore, owner: str
) -> tuple[StoredPortfolioIncubation, ...]:
    """Every portfolio the owner has fixed, from the most recently fixed."""
    return await store.list(owner)


async def portfolio_incubation(
    store: PortfolioIncubationStore, owner: str, portfolio_id: UUID
) -> StoredPortfolioIncubation:
    """One of the owner's portfolios."""
    return await store.get(owner, portfolio_id)


async def portfolio_family(store: PortfolioIncubationStore, owner: str) -> int:
    """How many portfolios the owner has fixed: each is judged among them all (ADR-0092).

    Every one counts, whatever it did: whoever trusts the one that passes chose among them
    all, the ones that failed included.
    """
    return max(1, len(await store.list(owner)))


async def portfolio_incubation_verdict(
    toolkit: AsyncToolkit,
    portfolio: PortfolioIncubationOut,
    judged_at: datetime,
    family: int = 1,
) -> PortfolioIncubationVerdict:
    """Whether a fixed portfolio has earned real money by ``judged_at`` (ADR-0090).

    Its forward record starts at the moment the store fixed it, never at one the client
    chose; each member's bars are downloaded afresh up to ``judged_at``. It is judged among
    the ``family`` of portfolios its owner had fixed when the verdict was asked for
    (ADR-0092).
    """
    return await toolkit.portfolio_incubation(
        portfolio.to_plan(), since=portfolio.fixed_at, as_of=judged_at, family=family
    )


async def dossier(
    toolkit: AsyncToolkit,
    searches: SearchRegistry,
    incubations: IncubationStore,
    *,
    owner: str,
    search_id: UUID,
    definition_hash: str,
) -> Dossier:
    """A kept strategy's dossier on bars downloaded afresh (ADR-0088).

    With its search and the owner's incubations of it on the same market and bars.
    """
    stored, strategy = await _kept(searches, owner, search_id, definition_hash)
    found = await toolkit.dossier(stored.search, strategy.kept)
    following = tuple(
        incubation
        for incubation in await incubations.list(owner)
        if incubation.plan.strategy.definition_hash == definition_hash
        and family_symbol(incubation.plan.symbol) == stored.search.symbol
        and incubation.plan.frequency == stored.search.frequency
    )
    return Dossier(stored, strategy, found, following)


async def _kept(
    searches: SearchRegistry, owner: str, search_id: UUID, definition_hash: str
) -> tuple[StoredSearch, StoredStrategy]:
    stored = await searches.search(owner, search_id)
    strategy = next(
        (k for k in StoredStrategy.all_of(stored) if k.kept.definition_hash == definition_hash),
        None,
    )
    if strategy is None:
        raise RecordNotFoundError(f"No strategy {definition_hash} in search {search_id}")
    return stored, strategy


async def _champions(
    searches: SearchRegistry, owner: str, limit: int
) -> list[tuple[StoredSearch, StoredStrategy]]:
    """The champion of each market, from the most recently searched, ``limit`` at most."""
    found: list[tuple[StoredSearch, StoredStrategy]] = []
    for family in await searches.families(owner):
        if len(found) == limit:
            break
        stored = await searches.list(owner, symbol=family.symbol, frequency=family.frequency)
        best = champions([s.search for s in stored], limit=1)
        if not best:
            continue
        search, kept = best[0]
        owning = next(s for s in stored if s.search is search)
        strategy = next(k for k in StoredStrategy.all_of(owning) if k.kept is kept)
        found.append((owning, strategy))
    return found


async def champion_portfolio(
    toolkit: AsyncToolkit,
    searches: SearchRegistry,
    *,
    owner: str,
    picks: Sequence[tuple[UUID, str]],
    limit: int,
) -> Champions:
    """Saved strategies held together across their markets (ADR-0089).

    The ones picked, by their search and hash; without picks, each market's champion.
    """
    if picks:
        chosen = [await _kept(searches, owner, search_id, hash_) for search_id, hash_ in picks]
    else:
        chosen = await _champions(searches, owner, limit)
        if len(chosen) < MIN_MEMBERS:
            raise DomainError(
                f"Fewer than {MIN_MEMBERS} markets have a validated strategy: a champion "
                f"portfolio needs one in {MIN_MEMBERS} markets at least"
            )
    portfolio = await toolkit.champion_portfolio(
        [(stored.search, strategy.kept) for stored, strategy in chosen]
    )
    return Champions(tuple(s for _, s in chosen), portfolio, champions=not picks)


async def incubation(store: IncubationStore, owner: str, incubation_id: UUID) -> StoredIncubation:
    """One of the owner's incubations."""
    return await store.get(owner, incubation_id)


async def incubation_verdict(
    toolkit: AsyncToolkit, incubation: IncubationOut, judged_at: datetime
) -> IncubationVerdict:
    """Whether a fixed strategy has earned real money by ``judged_at`` (ADR-0074).

    Its forward record starts at the moment the store fixed it, never at one the client
    chose; the bars are downloaded afresh up to ``judged_at``.
    """
    plan = incubation.to_plan()
    return await toolkit.incubation(
        plan.symbol,
        plan.strategy,
        since=incubation.fixed_at,
        as_of=judged_at,
        frequency=plan.frequency,
        profile=plan.profile,
        taxable=plan.taxable,
        commission_bps=plan.commission_bps,
        minimum_commission=plan.minimum_commission,
        slippage_bps=plan.slippage_bps,
        initial_capital=plan.initial_capital,
        policy=plan.policy,
    )
