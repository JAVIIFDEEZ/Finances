"""Every robustness control of a strategy on SYNTHETIC series, and its verdict (ADR-0055)."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.backtest import NO_COSTS
from investinglab.analytics.search import (
    CLASSICS,
    Block,
    Leg,
    Operator,
    Slope,
    StrategySpec,
)
from investinglab.analytics.validation import (
    CALIBRATED,
    CRYPTOWORLD,
    Diagnostics,
    Verdict,
    VerdictPolicy,
    WalkForwardEfficiency,
)
from investinglab.domain import (
    PRESETS,
    DomainError,
    Folds,
    PriceSeries,
    RobustnessBudget,
    TrialSource,
    WalkForward,
    WalkForwardFold,
    backtest_strategy,
    market_costs,
    strategy_robustness,
    walk_forward,
)
from support.factories import gbm_prices, make_series

SMA_3 = Leg("SMA", {"window": 3})
MOMENTUM = StrategySpec(
    entry=Block((Slope(SMA_3, Operator.RISING, 1),)),
    exit=Block((Slope(SMA_3, Operator.FALLING, 1),)),
)
DAY = pd.Timestamp("2024-01-02")


def _autocorrelated(n: int, phi: float, *, seed: int) -> PriceSeries:
    """SYNTHETIC bars whose returns follow an AR(1); each opens at the previous close."""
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
        },
        index=base.bars.index,
    )
    return base.with_bars(frame)


def _fold(inside: float | None, outside: float | None) -> WalkForwardFold:
    return WalkForwardFold(DAY, DAY, in_sample=inside, out_of_sample=outside)


def test_the_efficiency_is_out_of_sample_over_in_sample() -> None:
    walk = WalkForward((_fold(2.0, 1.0), _fold(1.0, 0.5), _fold(None, None)))

    assert walk.in_sample_sharpe == pytest.approx(1.5)
    assert walk.out_of_sample_sharpe == pytest.approx(0.75)
    assert walk.efficiency == pytest.approx(0.5)
    summary = walk.summary()
    assert summary is not None
    assert summary.efficiency == pytest.approx(0.5)
    assert summary.out_of_sample_sharpe == pytest.approx(0.75)


def test_without_an_in_sample_edge_there_is_nothing_to_lose() -> None:
    earns = WalkForward((_fold(-0.5, 0.3),))
    loses = WalkForward((_fold(-0.5, -0.3),))

    assert earns.efficiency == 1.0
    assert loses.efficiency == 0.0


def test_a_walk_forward_without_sharpe_ratios_has_no_efficiency() -> None:
    empty = WalkForward(())
    one_sided = WalkForward((_fold(1.0, None),))

    assert (empty.efficiency, empty.summary()) == (None, None)
    assert (one_sided.out_of_sample_sharpe, one_sided.efficiency) == (None, None)


def test_a_walk_forward_cuts_the_history_into_equal_folds() -> None:
    series = make_series(gbm_prices(500, sigma=0.3, seed=4), ohlc=True)
    index = series.bars.index

    walk = walk_forward(series, CLASSICS["rsi_reversal"], splits=4)

    assert [f.test_start for f in walk.folds] == [index[100], index[200], index[300], index[400]]
    assert [f.test_end for f in walk.folds] == [index[199], index[299], index[399], index[499]]
    assert any(f.out_of_sample is not None for f in walk.folds)


def test_a_history_too_short_for_its_folds_has_none() -> None:
    short = make_series(gbm_prices(90, seed=4), ohlc=True)
    little_training = make_series(gbm_prices(100, seed=4), ohlc=True)

    assert walk_forward(short, CLASSICS["rsi_reversal"], splits=4).folds == ()
    assert walk_forward(little_training, CLASSICS["rsi_reversal"], splits=1).folds == ()
    with pytest.raises(DomainError, match="at least one split"):
        walk_forward(short, CLASSICS["rsi_reversal"], splits=0)


def test_the_candidates_of_a_search_share_their_folds_to_the_last_bit() -> None:
    series = make_series(gbm_prices(500, sigma=0.3, seed=4), ohlc=True)
    shared = Folds(series, splits=4)

    for name, candidate in CLASSICS.items():
        others = [spec for other, spec in CLASSICS.items() if other != name]
        alone = walk_forward(series, candidate, splits=4, rivals=others)
        together = walk_forward(series, candidate, splits=4, rivals=others, folds=shared)

        assert together == alone


@pytest.mark.parametrize("wrong", ["series", "splits", "capital", "costs"])
def test_folds_of_another_walk_forward_are_refused(wrong: str) -> None:
    series = make_series(gbm_prices(300, sigma=0.3, seed=8), ohlc=True)
    folds = Folds(series, splits=3)

    with pytest.raises(DomainError, match="another history, market or number of splits"):
        walk_forward(
            make_series(gbm_prices(300, sigma=0.3, seed=9), ohlc=True)
            if wrong == "series"
            else series,
            MOMENTUM,
            splits=2 if wrong == "splits" else 3,
            initial_capital=5_000.0 if wrong == "capital" else 10_000.0,
            costs=market_costs(series) if wrong == "costs" else NO_COSTS,
            folds=folds,
        )
    with pytest.raises(DomainError, match="at least one split"):
        Folds(series, splits=0)


def test_a_walk_forward_pays_each_folds_market_costs() -> None:
    series = make_series(gbm_prices(300, sigma=0.3, seed=8), ohlc=True)  # on the XMAD

    taxed = walk_forward(series, MOMENTUM, splits=2, costs=market_costs(series))
    free = walk_forward(series, MOMENTUM, splits=2)

    assert len(taxed.folds) == len(free.folds) == 2
    for paid, unpaid in zip(taxed.folds, free.folds, strict=True):
        assert paid.out_of_sample is not None
        assert unpaid.out_of_sample is not None
        assert paid.out_of_sample < unpaid.out_of_sample  # commissions and the tax


def test_an_edge_in_the_order_of_the_moves_is_robust() -> None:
    series = _autocorrelated(600, 0.4, seed=1)

    found = strategy_robustness(series, MOMENTUM, budget=PRESETS["fast"])

    assert found.trials is TrialSource.NEIGHBOURS
    assert found.verdict.verdict is Verdict.ROBUST
    assert found.permutation.significant()
    assert found.walk_forward.efficiency is not None


def test_no_edge_is_not_robust() -> None:
    series = _autocorrelated(600, 0.0, seed=1)

    found = strategy_robustness(series, MOMENTUM, budget=PRESETS["fast"])

    assert found.verdict.verdict is not Verdict.ROBUST
    assert not found.permutation.significant()


def test_each_control_computes_what_its_budget_says() -> None:
    series = make_series(gbm_prices(400, sigma=0.3, seed=6), ohlc=True)
    budget = RobustnessBudget(neighbours=5, permutations=7, simulations=50, splits=3, seed=2)

    found = strategy_robustness(series, CLASSICS["rsi_reversal"], budget=budget)

    assert found.budget == budget
    assert found.overfitting is not None
    assert found.overfitting.configurations == 5  # the strategy and four neighbours
    assert found.deflated is not None
    assert found.deflated.trials == 4  # deflated by its neighbours (CryptoWorld's suite)
    assert found.permutation.permutations in {0, 7}
    assert len(found.walk_forward.folds) == 3
    assert found.bootstrap is None or found.bootstrap.simulations == 50
    assert found.bias.lookahead.checked > 0


def test_a_searchs_trials_measure_selection_instead_of_neighbours() -> None:
    series = make_series(gbm_prices(400, sigma=0.3, seed=6), ohlc=True)
    trials = [backtest_strategy(series, spec) for spec in CLASSICS.values()]

    found = strategy_robustness(
        series, CLASSICS["rsi_reversal"], budget=PRESETS["fast"], trials=trials, tried=500
    )

    assert found.trials is TrialSource.SEARCH
    assert found.overfitting is not None
    assert found.overfitting.configurations == len(CLASSICS)
    assert found.deflated is not None
    assert found.deflated.trials == 500


def test_the_presets_are_cryptoworlds() -> None:
    assert PRESETS["balanced"] == RobustnessBudget()
    assert PRESETS["fast"].permutations < PRESETS["balanced"].permutations
    assert PRESETS["thorough"].permutations > PRESETS["balanced"].permutations


def test_a_selection_walks_forward_choosing_again_before_each_cut() -> None:
    series = make_series(gbm_prices(500, sigma=0.3, seed=4), ohlc=True)
    rivals = [CLASSICS["sma_crossover"], CLASSICS["ema_trend"]]
    hashes = {spec.definition_hash for spec in [CLASSICS["rsi_reversal"], *rivals]}

    alone = walk_forward(series, CLASSICS["rsi_reversal"], splits=4)
    chosen = walk_forward(series, CLASSICS["rsi_reversal"], splits=4, rivals=rivals)

    assert {f.chosen for f in alone.folds} == {CLASSICS["rsi_reversal"].definition_hash}
    assert {f.chosen for f in chosen.folds} <= hashes
    for fold, own in zip(chosen.folds, alone.folds, strict=True):
        assert fold.test_start == own.test_start
        if own.in_sample is not None:  # the choice is the best before the cut
            assert fold.in_sample is not None
            assert fold.in_sample >= own.in_sample


def test_a_search_s_rivals_are_tested_with_the_chosen_strategy() -> None:
    series = make_series(gbm_prices(400, sigma=0.3, seed=6), ohlc=True)
    trials = [backtest_strategy(series, spec) for spec in CLASSICS.values()]

    found = strategy_robustness(
        series, CLASSICS["rsi_reversal"], budget=PRESETS["fast"], trials=trials
    )

    assert found.permutation.rivals == len(CLASSICS) - 1
    assert all(f.chosen is not None for f in found.walk_forward.folds)


def test_rivals_given_apart_from_the_trials_are_the_selections() -> None:
    series = make_series(gbm_prices(400, sigma=0.3, seed=6), ohlc=True)
    trials = [backtest_strategy(series, spec) for spec in CLASSICS.values()]
    chosen, rival = CLASSICS["rsi_reversal"], CLASSICS["sma_crossover"]
    budget = RobustnessBudget(neighbours=2, permutations=3, simulations=20, splits=3)

    found = strategy_robustness(
        series, chosen, budget=budget, trials=trials, rivals=[chosen, rival]
    )

    assert found.permutation.rivals == 1  # itself is not its own rival
    assert found.overfitting is not None
    assert found.overfitting.configurations == len(CLASSICS)  # the trials still measure
    assert {f.chosen for f in found.walk_forward.folds} <= {
        chosen.definition_hash,
        rival.definition_hash,
    }


def _flawless(shuffles: int) -> Diagnostics:
    """Every control at its best, with the smallest p-value ``shuffles`` permutations give."""
    return Diagnostics(
        pbo=0.0,
        dsr=1.0,
        walk_forward=(WalkForwardEfficiency(1.0, 1.0),),
        profit_share=1.0,
        p_value=1 / (shuffles + 1),
        leaky=False,
        unstable=False,
    )


@pytest.mark.parametrize("preset", sorted(PRESETS))
@pytest.mark.parametrize("policy", [CALIBRATED, CRYPTOWORLD], ids=lambda p: p.name)
def test_every_budget_can_say_robust(preset: str, policy: VerdictPolicy) -> None:
    flawless = _flawless(PRESETS[preset].permutations)

    assert flawless.verdict(policy).verdict is Verdict.ROBUST


def test_the_calibrated_verdict_needs_forty_permutations_to_say_robust() -> None:
    assert _flawless(40).verdict(CALIBRATED).verdict is Verdict.ROBUST  # p = 1/41
    assert _flawless(39).verdict(CALIBRATED).verdict is Verdict.FRAGILE  # p = 1/40


@pytest.mark.parametrize(
    ("preset", "robust"), [("fast", False), ("balanced", True), ("thorough", True)]
)
def test_an_unstable_strategy_needs_more_than_forty_permutations(preset: str, robust: bool) -> None:
    unstable = replace(_flawless(PRESETS[preset].permutations), unstable=True)

    # the tenth taken off asks for a p-value below 1/62 under the calibrated policy
    assert (unstable.verdict(CALIBRATED).verdict is Verdict.ROBUST) is robust
