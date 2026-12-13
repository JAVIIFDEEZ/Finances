"""The book of a Laboratory search on SYNTHETIC returns: variants, weights and the holdout."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.backtest import CostModel
from investinglab.analytics.drawdown import max_drawdown
from investinglab.analytics.optimization import hierarchical_risk_parity_weights
from investinglab.analytics.search import CORRELATION_THRESHOLD, GeneticConfig
from investinglab.analytics.validation import (
    sharpe_confidence_interval,
)
from investinglab.domain import Finalist, Laboratory, LaboratoryConfig, RobustnessBudget, laboratory
from investinglab.domain.strategy_book import CONFIDENCE, MIN_MEMBERS, strategy_book
from support.factories import gbm_prices, make_series

TINY = LaboratoryConfig(
    search=GeneticConfig(
        population_size=6, generations=2, elitism=1, random_injection=1, hall_of_fame_size=4
    ),
    budget=RobustnessBudget(neighbours=2, permutations=3, simulations=20, splits=2),
    finalists=1,
    attempts=2,
    restarts=1,
    trials=5,
)


@pytest.fixture(scope="module")
def found() -> Laboratory:
    """A search of SYNTHETIC bars: only the shape of its finalists is borrowed."""
    close = gbm_prices(300, sigma=0.3, seed=5)
    return laboratory(make_series(close), config=TINY, costs=CostModel(commission_bps=10.0))


@pytest.fixture(scope="module")
def template(found: Laboratory) -> Finalist:
    return found.gated[0]


def _equity(returns: np.ndarray, capital: float) -> np.ndarray:
    return np.asarray(capital * np.cumprod(1.0 + returns), dtype=np.float64)


def _finalist(
    template: Finalist, searched: np.ndarray, holdout: np.ndarray, score: float
) -> Finalist:
    """``template`` with SYNTHETIC returns in the search and on the holdout, and a score."""
    fit = template.fitness
    assert fit.backtest is not None
    assert fit.fitness is not None
    capital = fit.backtest.config.initial_capital
    index = fit.backtest.equity.index
    backtest = replace(fit.backtest, equity=pd.Series(_equity(searched, capital), index=index))
    held = template.holdout
    on_holdout = pd.Series(_equity(holdout, held.config.initial_capital), index=held.equity.index)
    return replace(
        template,
        fitness=replace(fit, fitness=replace(fit.fitness, value=score), backtest=backtest),
        holdout=replace(held, equity=on_holdout),
    )


@pytest.fixture
def draws(template: Finalist) -> dict[str, np.ndarray]:
    """SYNTHETIC returns: A and its clone B, C apart and calmer, D that never moves."""
    assert template.fitness.backtest is not None
    n, m = len(template.fitness.backtest.equity), len(template.holdout.equity)
    rng = np.random.default_rng(1)
    base = rng.normal(0.0005, 0.01, n)
    return {
        "A": base,
        "B": base + rng.normal(0, 0.0005, n),
        "C": rng.normal(0.0003, 0.004, n),
        "D": np.zeros(n),
        "A holdout": rng.normal(0.001, 0.01, m),
        "B holdout": rng.normal(0.001, 0.01, m),
        "C holdout": rng.normal(0.0005, 0.004, m),
        "flat holdout": np.zeros(m),
    }


def test_a_clone_is_a_variant_and_one_strategy_is_held_alone(
    template: Finalist, draws: dict[str, np.ndarray]
) -> None:
    best = _finalist(template, draws["A"], draws["A holdout"], 2.0)
    clone = _finalist(template, draws["B"], draws["B holdout"], 1.0)

    book = strategy_book([best, clone])

    assert book.members == (best,)
    (variant,) = book.variants
    assert (variant.finalist, variant.of) == (clone, best)
    assert variant.correlation >= CORRELATION_THRESHOLD
    assert book.correlation == ((1.0,),)
    assert book.equal is None  # one source: nothing to diversify
    assert book.hrp is None
    (alone,) = book.alone
    assert alone.total_return == pytest.approx(best.holdout.total_return)
    assert alone.bars == len(best.holdout.equity)
    # Alone, its record on the holdout is the holdout backtest's own significance.
    found = alone.significance
    expected = best.holdout.significance(confidence=CONFIDENCE)
    assert found.sharpe is not None
    assert expected.sharpe is not None
    assert (found.sharpe.point, found.sharpe.low, found.sharpe.high) == pytest.approx(
        (expected.sharpe.point, expected.sharpe.low, expected.sharpe.high)
    )
    assert found.sharpe.low < found.sharpe.point < found.sharpe.high
    assert found.sharpe.observations == alone.bars
    assert found.psr == pytest.approx(expected.psr)
    assert found.min_track_record == pytest.approx(expected.min_track_record)
    assert found.benchmark == 0.0


def test_two_sources_are_held_together_split_once_and_never_rebalanced(
    template: Finalist, draws: dict[str, np.ndarray]
) -> None:
    calm = _finalist(template, draws["C"], draws["C holdout"], 1.0)
    bold = _finalist(template, draws["A"], draws["A holdout"], 2.0)

    book = strategy_book([bold, calm])

    assert book.members == (bold, calm)  # best fitness first
    assert book.variants == ()
    assert len(book.members) == MIN_MEMBERS
    assert book.correlation[0][0] == book.correlation[1][1] == 1.0
    assert book.correlation[0][1] == book.correlation[1][0]
    assert book.equal is not None
    assert book.hrp is not None
    assert book.equal.weights == (0.5, 0.5)
    # Two capitals that each trade alone: the value is the mean of the two values.
    assert book.equal.holdout.total_return == pytest.approx(
        (bold.holdout.total_return + calm.holdout.total_return) / 2
    )
    # Hierarchical risk parity, decided on the search: the calm one gets more.
    searched = np.column_stack([draws["A"], draws["C"]])
    expected = hierarchical_risk_parity_weights(np.cov(searched, rowvar=False))
    assert book.hrp.weights == pytest.approx(tuple(expected))
    assert book.hrp.weights[1] > book.hrp.weights[0]
    assert sum(book.hrp.weights) == pytest.approx(1.0)
    growth = sum(
        w * m.holdout.equity / m.holdout.config.initial_capital
        for w, m in zip(book.hrp.weights, book.members, strict=True)
    )
    assert isinstance(growth, pd.Series)
    assert book.hrp.holdout.total_return == pytest.approx(growth.iloc[-1] - 1.0)
    path = pd.Series(np.concatenate(([1.0], growth.to_numpy())))
    assert book.hrp.holdout.max_drawdown == pytest.approx(max_drawdown(path))
    together = sharpe_confidence_interval(
        path.pct_change().iloc[1:], periods_per_year=bold.holdout.periods_per_year
    )
    assert together is not None
    sharpe = book.hrp.holdout.significance.sharpe
    assert sharpe is not None
    assert (sharpe.point, sharpe.low, sharpe.high) == pytest.approx(
        (together.point, together.low, together.high)
    )
    assert sharpe.observations == together.observations
    assert book.hrp.holdout.bars == len(bold.holdout.equity)


def test_how_concentrated_a_way_of_holding_the_book_is_and_how_much_it_diversifies(
    template: Finalist, draws: dict[str, np.ndarray]
) -> None:
    calm = _finalist(template, draws["C"], draws["C holdout"], 1.0)
    bold = _finalist(template, draws["A"], draws["A holdout"], 2.0)

    book = strategy_book([bold, calm])

    assert book.equal is not None
    assert book.hrp is not None
    assert book.equal.effective_bets == pytest.approx(2.0)  # two equal shares: two bets
    w = np.asarray(book.hrp.weights)
    assert book.hrp.effective_bets == pytest.approx(1.0 / float(np.sum(w**2)))
    assert 1.0 < book.hrp.effective_bets < 2.0  # unequal shares: fewer bets than strategies
    covariance = np.cov(np.column_stack([draws["A"], draws["C"]]), rowvar=False)
    vol = np.sqrt(np.diag(covariance))
    assert book.hrp.diversification == pytest.approx(
        float(w @ vol) / math.sqrt(float(w @ covariance @ w))
    )
    # Two sources that do not move together offset part of each other's swings.
    assert book.equal.diversification is not None
    assert book.equal.diversification > 1.0


def test_one_source_held_twice_does_not_diversify(
    template: Finalist, draws: dict[str, np.ndarray]
) -> None:
    best = _finalist(template, draws["A"], draws["A holdout"], 2.0)
    clone = _finalist(template, draws["B"], draws["B holdout"], 1.0)

    book = strategy_book([best, clone], threshold=1.0)  # kept although they move as one

    assert len(book.members) == MIN_MEMBERS
    assert book.equal is not None
    assert book.equal.effective_bets == pytest.approx(2.0)  # two strategies on paper...
    assert book.equal.diversification == pytest.approx(1.0, abs=0.005)  # ...one bet


def test_a_strategy_whose_returns_never_moved_cannot_be_weighted_by_risk(
    template: Finalist, draws: dict[str, np.ndarray]
) -> None:
    moving = _finalist(template, draws["A"], draws["A holdout"], 2.0)
    still = _finalist(template, draws["D"], draws["flat holdout"], 1.0)

    book = strategy_book([moving, still])

    assert book.members == (moving, still)  # no evidence that the two are one source
    assert book.unmeasured == 1
    assert book.correlation[0][1] is None
    assert book.hrp is None  # a variance of zero has no risk to share out
    assert book.equal is not None
    assert book.alone[1].significance.sharpe is None  # it never moved on the holdout
    assert math.isnan(book.alone[1].significance.psr)
    assert book.alone[1].bars == len(still.holdout.equity)
    assert book.alone[1].total_return == 0.0
    assert book.alone[1].max_drawdown == 0.0


def test_nothing_robust_makes_an_empty_book() -> None:
    book = strategy_book([])

    assert (book.members, book.variants, book.correlation, book.alone) == ((), (), (), ())
    assert book.equal is None
    assert book.hrp is None


def test_the_book_of_a_search_is_the_book_of_its_finalists(found: Laboratory) -> None:
    book = found.book

    assert book == strategy_book(found.finalists)
    placed = [m.strategy.definition_hash for m in book.members]
    placed += [v.finalist.strategy.definition_hash for v in book.variants]
    assert sorted(placed) == sorted(f.strategy.definition_hash for f in found.finalists)
    for record in book.alone:
        assert record.max_drawdown <= 0
        assert math.isfinite(record.total_return)


@pytest.mark.parametrize("threshold", [0.0, 1.5])
def test_a_threshold_outside_its_range_is_refused(
    template: Finalist, draws: dict[str, np.ndarray], threshold: float
) -> None:
    best = _finalist(template, draws["A"], draws["A holdout"], 2.0)
    with pytest.raises(ValueError, match="threshold"):
        strategy_book([best], threshold=threshold)
