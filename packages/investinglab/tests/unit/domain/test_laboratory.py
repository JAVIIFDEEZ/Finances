"""The Laboratory on SYNTHETIC series: its fitness, trials, gate and holdout (ADR-0060)."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.backtest import CostModel, RiskModel, SizingMode, SizingModel
from investinglab.analytics.drawdown import max_drawdown
from investinglab.analytics.search import (
    Block,
    GeneticConfig,
    Leg,
    Operator,
    SearchDirection,
    Slope,
    StrategySpec,
    Threshold,
    dominates,
    trade_targets,
)
from investinglab.analytics.validation import (
    Diagnostics,
    NearMiss,
    Obstacle,
    expected_max_sharpe,
)
from investinglab.domain import (
    LABORATORY_PRESETS,
    USD,
    AssetClass,
    DomainError,
    Finalist,
    KeptStrategy,
    Laboratory,
    LaboratoryConfig,
    PriceSeries,
    RobustnessBudget,
    SearchRecord,
    Standing,
    backtest_strategy,
    family_symbol,
    laboratory,
    market_costs,
    strategy_fitness,
    walk_forward,
)
from investinglab.domain.laboratory import MIN_BARS
from support.factories import gbm_prices, make_series

SMA_3 = Leg("SMA", {"window": 3})
MOMENTUM = StrategySpec(
    entry=Block((Slope(SMA_3, Operator.RISING, 1),)),
    exit=Block((Slope(SMA_3, Operator.FALLING, 1),)),
)
COSTS = CostModel(commission_bps=10.0, slippage_bps=5.0)
TINY = LaboratoryConfig(
    search=GeneticConfig(
        population_size=6, generations=2, elitism=1, random_injection=1, hall_of_fame_size=4
    ),
    budget=RobustnessBudget(neighbours=2, permutations=3, simulations=20, splits=2),
    finalists=1,
    attempts=2,
    restarts=2,
    trials=5,
)


def _bars(n: int, *, seed: int = 11) -> PriceSeries:
    """SYNTHETIC daily bars, each opening at the previous close."""
    close = gbm_prices(n, sigma=0.3, seed=seed)
    opens = np.concatenate(([close[0]], close[:-1]))
    base = make_series(close)
    frame = pd.DataFrame(
        {
            "open": opens,
            "high": np.maximum(opens, close) * 1.004,
            "low": np.minimum(opens, close) * 0.996,
            "close": close,
            "volume": np.full(n, 1e6),
        },
        index=base.bars.index,
    )
    return base.with_bars(frame)


def _autocorrelated(n: int, phi: float, *, seed: int) -> PriceSeries:
    """SYNTHETIC bars whose returns follow an AR(1): an edge momentum can find."""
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


SERIES = _bars(340)
NEVER = StrategySpec(
    entry=Block((Threshold(Leg("RSI", {"window": 14}), Operator.LT, -1.0),)),
    exit=MOMENTUM.exit,
)


@pytest.fixture(scope="module")
def run() -> tuple[Laboratory, list[tuple[int, int]]]:
    seen: list[tuple[int, int]] = []
    found = laboratory(
        SERIES, config=TINY, costs=COSTS, on_generation=lambda r, g: seen.append((r, g.index))
    )
    return found, seen


def test_the_fitness_reads_the_walk_forward_and_the_backtest() -> None:
    found = strategy_fitness(SERIES, MOMENTUM, splits=3, costs=COSTS, parsimony=0.03)

    backtest = backtest_strategy(SERIES, MOMENTUM, costs=COSTS)
    walk = walk_forward(SERIES, MOMENTUM, splits=3, costs=COSTS)
    assert found.fitness is not None
    assert found.refused is None
    assert found.fitness.out_of_sample == pytest.approx(walk.out_of_sample_sharpe)
    assert found.fitness.in_sample == pytest.approx(walk.in_sample_sharpe)
    assert found.fitness.trades == len(backtest.trades)
    assert found.fitness.turnover == pytest.approx(backtest.turnover)
    assert found.fitness.complexity == 2
    assert found.value == found.fitness.value
    assert trade_targets(3) == (12, 30)


def test_a_strategy_the_backtest_refuses_has_no_score() -> None:
    unstopped = StrategySpec(
        entry=MOMENTUM.entry,
        exit=MOMENTUM.exit,
        sizing=SizingModel(SizingMode.RISK, risk_pct=0.02),  # by risk, and no stop
    )

    found = strategy_fitness(SERIES, unstopped)

    assert found.fitness is None
    assert found.backtest is None
    assert found.refused is not None
    assert "stop" in found.refused
    assert math.isnan(found.value)


def test_a_strategy_that_never_trades_has_no_score_but_was_tried() -> None:
    found = strategy_fitness(SERIES, NEVER)

    assert found.backtest is not None  # it ran: a trial
    assert found.fitness is not None
    assert found.fitness.out_of_sample is None
    assert math.isnan(found.value)


def test_the_search_never_sees_the_holdout(run: tuple[Laboratory, list[tuple[int, int]]]) -> None:
    found, _ = run
    split = SERIES.bars.index.get_loc(found.holdout_start)

    assert split == round(len(SERIES.bars) * 0.8)
    for finalist in found.gated:
        assert finalist.fitness.backtest is not None
        assert finalist.fitness.backtest.equity.index[-1] < found.holdout_start
        assert finalist.robustness.backtest.equity.index[-1] < found.holdout_start
        assert finalist.holdout.equity.index[0] == found.holdout_start
        assert all(t.entry_time >= found.holdout_start for t in finalist.holdout.trades)


def test_every_strategy_backtested_is_counted_and_a_sample_kept(
    run: tuple[Laboratory, list[tuple[int, int]]],
) -> None:
    found, _ = run

    assert found.tried > TINY.trials
    assert found.sampled == TINY.trials
    assert found.tried + found.refused <= sum(e.evaluations for e in found.evolutions)
    assert all(f.robustness.trials == "search" for f in found.gated)


def test_the_gate_takes_the_best_candidates_and_the_rounds_follow(
    run: tuple[Laboratory, list[tuple[int, int]]],
) -> None:
    found, seen = run
    hashes = [f.strategy.definition_hash for f in found.gated]

    assert len(hashes) == len(set(hashes))  # never the same strategy twice
    assert len(found.gated) <= TINY.attempts * len(found.evolutions)
    assert all(math.isfinite(f.fitness.value) for f in found.gated)
    if not any(f.robust for f in found.gated):
        assert len(found.evolutions) == TINY.restarts  # it kept searching
    assert {r for r, _ in seen} == set(range(len(found.evolutions)))
    best = found.hall_of_fame
    assert [s.fitness for s in best] == sorted((s.fitness for s in best), reverse=True)


def test_the_standing_reads_the_verdict_and_the_holdout(
    run: tuple[Laboratory, list[tuple[int, int]]],
) -> None:
    found, _ = run

    for finalist in found.gated:
        sharpe = finalist.holdout_sharpe
        if not finalist.robust:
            assert finalist.standing is Standing.REJECTED
        elif sharpe is not None and sharpe > 0:
            assert finalist.standing is Standing.VALIDATED
        else:
            assert finalist.standing is Standing.CANDIDATE
    assert all(f.robust for f in found.finalists)
    assert len(found.finalists) <= TINY.finalists


def test_the_same_settings_search_the_same(run: tuple[Laboratory, list[tuple[int, int]]]) -> None:
    found, _ = run

    again = laboratory(SERIES, config=TINY, costs=COSTS)

    assert [f.strategy for f in again.gated] == [f.strategy for f in found.gated]
    assert (again.tried, again.refused) == (found.tried, found.refused)


def test_the_searches_before_it_count_in_the_deflation(
    run: tuple[Laboratory, list[tuple[int, int]]],
) -> None:
    found, _ = run
    prior = 5_000

    later = laboratory(SERIES, config=TINY, costs=COSTS, prior_trials=prior)

    assert (found.prior_tried, found.deflated_by) == (0, found.tried)
    assert (later.tried, later.prior_tried) == (found.tried, prior)
    assert later.deflated_by == found.tried + prior
    # The same search, gated against more trials: a higher bar, never a lower one.
    assert [f.strategy for f in later.gated[:1]] == [f.strategy for f in found.gated[:1]]
    first, again = found.gated[0].robustness.deflated, later.gated[0].robustness.deflated
    assert first is not None
    assert again is not None
    assert again.trials == first.trials + prior  # as many as had been tried when gated
    assert again.threshold >= first.threshold
    assert again.dsr <= first.dsr


def test_the_luck_of_a_search_is_the_bar_its_trials_set(
    run: tuple[Laboratory, list[tuple[int, int]]],
) -> None:
    found, _ = run
    luck = found.luck

    assert 1 < luck.dispersion.sampled <= found.sampled
    assert luck.dispersion.variance > 0
    assert (luck.tried, luck.prior) == (found.tried, 0)
    assert luck.curve[0] == (1, 0.0)
    last_n, last_bar = luck.curve[-1]
    assert last_n == found.deflated_by
    assert last_bar == pytest.approx(luck.expected)
    assert [v for _, v in luck.curve] == sorted(v for _, v in luck.curve)
    assert luck.expected == expected_max_sharpe(luck.dispersion.variance, found.tried)
    assert luck.alone == luck.expected  # no earlier searches


def test_the_searches_before_it_raise_its_luck(
    run: tuple[Laboratory, list[tuple[int, int]]],
) -> None:
    found, _ = run

    later = laboratory(SERIES, config=TINY, costs=COSTS, prior_trials=5_000)

    assert later.dispersion == found.dispersion  # the same trials, the same spread
    assert later.luck.curve[-1][0] == found.tried + 5_000
    assert later.luck.alone == pytest.approx(found.luck.expected)
    assert later.luck.expected > later.luck.alone


def test_the_near_misses_are_the_rejected_one_obstacle_kept_out_closest_first(
    run: tuple[Laboratory, list[tuple[int, int]]],
) -> None:
    found, _ = run
    first = found.gated[0]

    def judged(diagnostics: Diagnostics) -> Finalist:  # SYNTHETIC diagnostics, its verdict
        robustness = replace(
            first.robustness, diagnostics=diagnostics, verdict=diagnostics.verdict()
        )
        return replace(first, robustness=robustness)

    lab = replace(
        found,
        gated=(
            judged(Diagnostics(p_value=0.05)),  # 50 of the 76 robust asks
            judged(Diagnostics(p_value=0.01)),  # robust
            judged(Diagnostics(p_value=0.02, unstable=True)),  # 80, left at 72
            judged(Diagnostics(p_value=0.01, pbo=0.55)),  # 90, capped at 75
            judged(Diagnostics(p_value=0.05, pbo=0.9)),  # two obstacles
            judged(Diagnostics(p_value=0.01, leaky=True)),  # disqualified
            judged(Diagnostics(p_value=0.025)),  # 75 of 76
        ),
    )

    assert [f.near_miss for f in lab.near_misses] == [
        NearMiss(Obstacle.SCORE, 75.0, 76.0),
        NearMiss(Obstacle.OVERFITTING, 0.55, 0.5),
        NearMiss(Obstacle.SCORE, 50.0, 76.0),
        NearMiss(Obstacle.INSTABILITY),
    ]
    assert all(f.standing is Standing.REJECTED for f in lab.near_misses)
    assert all(f.near_miss is None for f in found.gated if f.robust)


def test_the_frontier_is_what_nothing_scored_beats_on_all_three_objectives(
    run: tuple[Laboratory, list[tuple[int, int]]],
) -> None:
    found, _ = run
    frontier = found.frontier
    on_it = {p.strategy.definition_hash for p in frontier}

    assert frontier
    assert [p.out_of_sample for p in frontier] == sorted(
        (p.out_of_sample for p in frontier), reverse=True
    )
    for point in frontier:
        assert point.max_drawdown <= 0 <= point.overfit_gap
        assert not any(dominates(o.objectives, point.objectives) for o in frontier)
    for gated in found.gated:  # each one was scored: on the frontier, or beaten by it
        fit = gated.fitness
        if fit.fitness is None or fit.backtest is None or fit.fitness.degenerate:
            continue
        assert fit.fitness.out_of_sample is not None
        mine = (
            fit.fitness.out_of_sample,
            max_drawdown(fit.backtest.equity),
            -fit.fitness.overfit_gap,
        )
        assert gated.strategy.definition_hash in on_it or any(
            dominates(p.objectives, mine) for p in frontier
        )


def test_a_negative_count_of_earlier_trials_is_refused() -> None:
    with pytest.raises(DomainError, match="prior_trials"):
        laboratory(SERIES, config=TINY, prior_trials=-1)


def test_a_search_is_recorded_as_its_family_counts_it(
    run: tuple[Laboratory, list[tuple[int, int]]],
) -> None:
    found, _ = run

    record = SearchRecord.of(found, symbol=" btc/usdt ", preset="custom")

    assert (record.symbol, record.frequency) == ("BTC/USDT", found.frequency)
    assert (record.start, record.holdout_start, record.end) == (
        found.start,
        found.holdout_start,
        found.end,
    )
    assert (record.preset, record.seed, record.direction) == (
        "custom",
        TINY.search.seed,
        SearchDirection.LONG,
    )
    assert (record.tried, record.prior_tried, record.refused, record.gated) == (
        found.tried,
        0,
        found.refused,
        len(found.gated),
    )
    assert record.finalists == tuple(f.strategy.definition_hash for f in found.finalists)
    assert family_symbol("  sol/usdt") == "SOL/USDT"


def test_a_rejected_candidate_is_never_kept(
    run: tuple[Laboratory, list[tuple[int, int]]],
) -> None:
    found, _ = run
    rejected = [f for f in found.gated if not f.robust]
    if not rejected:
        pytest.skip("every candidate of the tiny search was robust")

    with pytest.raises(DomainError, match="never rejected"):
        KeptStrategy.of(rejected[0])


RECORD = SearchRecord(
    symbol="BTC/USDT",
    frequency=SERIES.frequency,
    start=SERIES.bars.index[0],
    end=SERIES.bars.index[-1],
    holdout_start=SERIES.bars.index[-60],
    preset="fast",
    seed=42,
    direction=SearchDirection.LONG,
    tried=100,
    prior_tried=0,
    refused=0,
    gated=1,
)


@pytest.mark.parametrize(
    ("wrong", "problem"),
    [
        ({"symbol": "btc/usdt"}, "family_symbol"),
        ({"symbol": ""}, "family_symbol"),
        ({"preset": ""}, "preset"),
        ({"tried": -1}, "tried"),
        ({"seed": -1}, "seed"),
        ({"holdout_start": SERIES.bars.index[-1] + pd.Timedelta(days=1)}, "holdout"),
        ({"finalists": (MOMENTUM.definition_hash, NEVER.definition_hash)}, "finalists"),
        ({"finalists": ("NOT-A-HASH!!",)}, "finalists"),
    ],
    ids=["case", "empty", "preset", "tried", "seed", "holdout", "more-than-gated", "hash"],
)
def test_a_search_record_that_cannot_be_is_refused(wrong: dict[str, object], problem: str) -> None:
    with pytest.raises(DomainError, match=problem):
        replace(RECORD, **wrong)  # type: ignore[arg-type]


KEPT = KeptStrategy(
    strategy=MOMENTUM,
    standing=Standing.VALIDATED,
    fitness=0.3,
    score=72,
    holdout_sharpe=0.9,
    holdout_return=0.05,
    holdout_trades=4,
)


@pytest.mark.parametrize(
    ("wrong", "problem"),
    [
        ({"standing": Standing.REJECTED}, "never rejected"),
        ({"score": 101}, "0 to 100"),
        ({"score": -1}, "0 to 100"),
        ({"fitness": float("nan")}, "finite"),
        ({"holdout_sharpe": float("inf")}, "finite"),
        ({"holdout_return": -1.01}, "more than everything"),
        ({"holdout_trades": -1}, "never negative"),
        ({"holdout_trades": 0}, "never traded"),
        ({"holdout_sharpe": -0.1}, "validated exactly"),
        ({"standing": Standing.CANDIDATE}, "validated exactly"),
        ({"holdout_sharpe": None}, "validated exactly"),
    ],
    ids=[
        "rejected",
        "score-high",
        "score-low",
        "fitness",
        "sharpe",
        "return",
        "trades",
        "sharpe-without-trades",
        "validated-losing",
        "candidate-earning",
        "validated-without-sharpe",
    ],
)
def test_a_kept_strategy_that_cannot_be_is_refused(wrong: dict[str, object], problem: str) -> None:
    with pytest.raises(DomainError, match=problem):
        replace(KEPT, **wrong)  # type: ignore[arg-type]


def test_a_candidate_lost_or_never_traded_the_holdout() -> None:
    lost = replace(KEPT, standing=Standing.CANDIDATE, holdout_sharpe=-0.4, holdout_return=-0.03)
    idle = replace(  # its standing read from storage, as text
        KEPT,
        standing="candidate",  # type: ignore[arg-type]
        holdout_sharpe=None,
        holdout_return=0.0,
        holdout_trades=0,
    )

    assert lost.definition_hash == MOMENTUM.definition_hash
    assert idle.standing is Standing.CANDIDATE


def test_a_search_keeps_its_strategies_in_the_order_of_its_finalists() -> None:
    kept = replace(RECORD, finalists=(MOMENTUM.definition_hash,), strategies=(KEPT,))
    assert kept.strategies == (KEPT,)

    other = replace(KEPT, strategy=NEVER)
    with pytest.raises(DomainError, match="in their ranking"):
        replace(RECORD, finalists=(MOMENTUM.definition_hash,), strategies=(other,))


def test_a_short_history_is_refused() -> None:
    with pytest.raises(DomainError, match=f"at least {MIN_BARS} bars"):
        laboratory(_bars(MIN_BARS - 1), config=TINY)


def test_a_search_that_shorts_a_market_that_cannot_be_shorted_is_refused() -> None:
    coin = make_series(
        gbm_prices(MIN_BARS, sigma=0.6, seed=4),
        symbol="BTC/USDT",
        index=pd.date_range("2025-01-01", periods=MIN_BARS, freq="D"),
        currency=USD,
        asset_class=AssetClass.CRYPTO,
        exchange=None,
        ohlc=True,
    )
    shorts = replace(TINY, search=replace(TINY.search, direction=SearchDirection.AUTO))

    with pytest.raises(DomainError, match="cannot be sold short"):
        laboratory(coin, config=shorts, costs=market_costs(coin, "binance-spot"))


@pytest.mark.parametrize(
    "wrong",
    [
        {"holdout": 0.0},
        {"holdout": 0.6},
        {"parsimony": -0.1},
        {"finalists": 0},
        {"attempts": 0},
        {"restarts": 0},
        {"trials": 1},
    ],
)
def test_settings_out_of_range_are_refused(wrong: dict[str, float]) -> None:
    with pytest.raises(DomainError):
        LaboratoryConfig(**wrong)  # type: ignore[arg-type]


def test_the_presets_are_cryptoworlds() -> None:
    fast, balanced, thorough = (LABORATORY_PRESETS[p] for p in ("fast", "balanced", "thorough"))

    assert (fast.search.population_size, fast.search.generations) == (24, 8)
    assert (balanced.search.islands, balanced.restarts, balanced.finalists) == (2, 2, 5)
    assert (thorough.search.hall_of_fame_size, thorough.attempts) == (24, 18)
    assert [p.budget.splits for p in (fast, balanced, thorough)] == [3, 4, 4]
    assert all(p.parsimony == pytest.approx(0.03) for p in LABORATORY_PRESETS.values())


def test_a_stopped_risk_sizing_is_scored() -> None:
    stopped = StrategySpec(
        entry=MOMENTUM.entry,
        exit=MOMENTUM.exit,
        risk=RiskModel(stop_loss_pct=0.05),
        sizing=SizingModel(SizingMode.RISK, risk_pct=0.02),
    )

    assert strategy_fitness(SERIES, stopped).refused is None


def test_where_there_is_an_edge_it_is_found_validated_and_the_search_stops() -> None:
    edge = _autocorrelated(400, 0.6, seed=3)
    settings = LaboratoryConfig(
        search=GeneticConfig(
            population_size=8, generations=3, elitism=1, random_injection=1, hall_of_fame_size=4
        ),
        # as many permutations as `balanced`: the strategies it finds read recursive indicators,
        # and an unstable one needs a p-value below 1/62 to be robust (ADR-0058)
        budget=RobustnessBudget(neighbours=2, permutations=120, simulations=50, splits=2),
        finalists=1,
        attempts=3,
        restarts=2,
        trials=8,
    )

    found = laboratory(edge, config=settings)

    assert len(found.evolutions) == 1  # one robust strategy was enough
    (best,) = found.finalists
    assert best.robust
    assert best.standing is Standing.VALIDATED
    never = backtest_strategy(edge, NEVER, trade_from=found.holdout_start)
    assert replace(best, holdout=never).standing is Standing.CANDIDATE  # unconfirmed

    # the registry keeps it as it was judged (ADR-0087)
    (kept,) = SearchRecord.of(found, symbol="EDGE", preset="custom").strategies
    assert (kept.strategy, kept.standing, kept.fitness) == (
        best.strategy,
        Standing.VALIDATED,
        best.fitness.value,
    )
    assert kept.score == best.robustness.verdict.score
    assert (kept.holdout_sharpe, kept.holdout_return, kept.holdout_trades) == (
        best.holdout_sharpe,
        best.holdout.total_return,
        len(best.holdout.trades),
    )
