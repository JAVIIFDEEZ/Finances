"""The robustness of a selection on SYNTHETIC returns: what each measure answers (ADR-0053)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from investinglab.analytics.validation import (
    bootstrap_trades,
    combinatorial_paths,
    deflated_sharpe_ratio,
    effective_trials,
    expected_max_sharpe,
    expected_max_sharpe_curve,
    probability_of_backtest_overfitting,
    trial_dispersion,
)

RNG = np.random.default_rng(11)
NOISE = RNG.normal(0.0, 0.01, size=(400, 12))  # twelve configurations without edge


def test_one_trial_or_no_spread_between_trials_expects_no_maximum() -> None:
    assert expected_max_sharpe(0.04, 1) == 0.0
    assert expected_max_sharpe(0.0, 1_000) == 0.0


def test_more_trials_expect_a_higher_maximum_from_noise_alone() -> None:
    few, many = expected_max_sharpe(0.01, 10), expected_max_sharpe(0.01, 10_000)

    assert 0 < few < many
    assert expected_max_sharpe(0.04, 10) == pytest.approx(2 * few)  # it scales with √V


def test_the_dispersion_reads_the_trials_with_a_sharpe_ratio_only() -> None:
    trials = [NOISE[:, i] for i in range(12)]
    ratios = [t.mean() / t.std(ddof=1) for t in trials]

    found = trial_dispersion([*trials, np.zeros(400), np.array([0.01])])  # flat, one return

    assert found.sampled == 12
    assert found.variance == pytest.approx(np.var(ratios, ddof=1))
    deflated = deflated_sharpe_ratio(trials[0], trials)
    assert deflated is not None
    assert (deflated.variance, deflated.sampled) == (found.variance, found.sampled)
    alone = trial_dispersion([trials[0], np.zeros(400)])
    assert (alone.variance, alone.sampled) == (0.0, 1)  # one ratio has no spread


def test_the_curve_runs_from_one_trial_to_all_of_them() -> None:
    curve = expected_max_sharpe_curve(0.01, 5_000)

    assert curve[0] == (1, 0.0)
    assert curve[-1][0] == 5_000
    values = [v for _, v in curve]
    assert values == sorted(values)
    assert len({n for n, _ in curve}) == len(curve)


def test_near_copies_count_as_one_trial_and_a_constant_as_its_own() -> None:
    base = RNG.normal(0, 0.01, 300)
    trials: list[np.ndarray | list[float]] = [
        base,
        base + RNG.normal(0, 0.0005, 300),  # a neighbouring genome
        RNG.normal(0, 0.01, 300),
        np.zeros(300),  # never traded
        [0.01],  # too short to compare: not a trial
    ]

    found = effective_trials(trials)

    assert (found.trials, found.effective) == (4, 3)
    assert found.clustered
    assert effective_trials(trials, threshold=1.0).effective == 4
    assert not effective_trials([base]).clustered


def test_a_threshold_outside_zero_to_one_is_refused() -> None:
    with pytest.raises(ValueError, match="threshold"):
        effective_trials([NOISE[:, 0]], threshold=0.0)


def test_a_wider_search_deflates_the_same_sharpe_more() -> None:
    trials = list(NOISE.T)
    best = max(trials, key=lambda r: r.mean() / r.std(ddof=1))

    alone = deflated_sharpe_ratio(best, trials)
    declared = deflated_sharpe_ratio(best, trials, trials=5_000)

    assert alone is not None
    assert declared is not None
    assert (alone.trials, alone.sampled, declared.trials) == (12, 12, 5_000)
    assert 0 <= declared.dsr < alone.dsr <= 1
    assert declared.threshold > alone.threshold > 0
    assert alone.sharpe == pytest.approx(best.mean() / best.std(ddof=1))


def test_a_trial_that_never_traded_counts_in_the_search_but_not_in_its_spread() -> None:
    trials = [*NOISE.T, np.zeros(400)]

    found = deflated_sharpe_ratio(NOISE[:, 0], trials)

    assert found is not None
    assert (found.trials, found.sampled) == (13, 12)
    declared = deflated_sharpe_ratio(NOISE[:, 0], trials, trials=3)
    assert declared is not None
    assert declared.trials == 13  # never fewer than the trials given


def test_a_selection_without_a_sharpe_is_not_deflated() -> None:
    assert deflated_sharpe_ratio(np.zeros(50), list(NOISE.T)) is None


def test_a_real_edge_is_not_overfit_and_noise_is_a_coin_toss() -> None:
    edge = NOISE.copy()
    edge[:, 3] += 0.004  # one configuration earns in every stretch

    real = probability_of_backtest_overfitting(edge, partitions=8)
    noise = probability_of_backtest_overfitting(NOISE, partitions=8)

    assert real is not None
    assert noise is not None
    assert real.pbo == 0.0
    assert (real.partitions, real.combinations, real.configurations) == (8, 70, 12)
    assert len(real.logits) == 70
    assert 0.2 < noise.pbo < 0.8


def test_an_odd_number_of_partitions_drops_one() -> None:
    found = probability_of_backtest_overfitting(NOISE, partitions=7)

    assert found is not None
    assert (found.partitions, found.combinations) == (6, 20)


def test_overfitting_needs_two_configurations_and_a_bar_per_block() -> None:
    assert probability_of_backtest_overfitting(NOISE[:, :1]) is None
    assert probability_of_backtest_overfitting(NOISE[:5], partitions=10) is None
    with pytest.raises(ValueError, match="matrix"):
        probability_of_backtest_overfitting(NOISE[:, 0])


def test_a_configuration_that_never_traded_ranks_as_earning_nothing() -> None:
    matrix = np.column_stack([np.zeros(200), RNG.normal(0.002, 0.01, 200)])

    found = probability_of_backtest_overfitting(matrix, partitions=4)

    assert found is not None
    assert found.pbo == 0.0


def test_paths_combine_every_choice_of_blocks() -> None:
    blocks = np.array_split(RNG.normal(0.001, 0.01, 800), 8)

    found = combinatorial_paths(blocks, per_path=2, periods_per_year=252)
    capped = combinatorial_paths(blocks, per_path=4, periods_per_year=252, max_paths=10)

    assert found is not None
    assert capped is not None
    assert (found.paths, found.blocks, found.per_path, found.undefined) == (28, 8, 2, 0)
    assert capped.paths == 10
    assert found.percentile(5) <= found.median <= found.percentile(95)
    assert 0 <= found.positive_share <= 1


def test_a_path_without_a_varying_return_is_left_out_and_counted() -> None:
    blocks = [np.zeros(10), np.zeros(10), RNG.normal(0, 0.01, 10)]

    found = combinatorial_paths(blocks, per_path=1, periods_per_year=365)

    assert found is not None
    assert (found.paths, found.undefined) == (1, 2)


def test_paths_need_two_blocks_and_a_size_within_them() -> None:
    blocks = np.array_split(NOISE[:, 0], 4)

    assert combinatorial_paths(blocks[:1], periods_per_year=252) is None
    assert combinatorial_paths(blocks, per_path=5, periods_per_year=252) is None
    assert combinatorial_paths(blocks, per_path=0, periods_per_year=252) is None
    empty = combinatorial_paths([np.zeros(5), np.zeros(5)], per_path=1, periods_per_year=252)
    assert empty is not None
    assert math.isnan(empty.median)
    assert math.isnan(empty.positive_share)


def test_the_bootstrap_of_trades_is_reproducible_and_spreads_the_result() -> None:
    trades = RNG.normal(0.01, 0.05, 40)

    found = bootstrap_trades(trades, simulations=300, seed=3)
    again = bootstrap_trades(trades, simulations=300, seed=3)

    assert found == again
    assert found is not None
    assert found.simulations == 300
    assert found.return_percentile(5) < found.return_percentile(95)
    assert all(d >= 0 for d in found.max_drawdowns)
    assert 0 <= found.profit_share <= 1


def test_winning_trades_never_draw_down() -> None:
    found = bootstrap_trades([0.01, 0.02, 0.03], simulations=50)

    assert found is not None
    assert found.profit_share == 1.0
    assert max(found.max_drawdowns) == 0.0
    same = bootstrap_trades([0.01, 0.01], simulations=5)
    assert same is not None
    assert same.final_returns == pytest.approx((1.01**2 - 1,) * 5)


def test_the_bootstrap_needs_two_trades_and_a_simulation() -> None:
    assert bootstrap_trades([0.05]) is None
    with pytest.raises(ValueError, match="simulations"):
        bootstrap_trades([0.01, 0.02], simulations=0)
