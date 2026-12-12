"""Properties of the robustness of a selection, on SYNTHETIC returns (ADR-0053)."""

from __future__ import annotations

import math

import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from investinglab.analytics.validation import (
    bootstrap_trades,
    combinatorial_paths,
    deflated_sharpe_ratio,
    effective_trials,
    expected_max_sharpe,
    probability_of_backtest_overfitting,
)

SEEDS = st.integers(0, 2**16)


@given(variance=st.floats(0.0, 1.0), trials=st.integers(1, 100_000))
def test_more_trials_never_expect_a_lower_maximum(variance: float, trials: int) -> None:
    fewer, more = expected_max_sharpe(variance, trials), expected_max_sharpe(variance, trials + 1)

    assert 0 <= fewer <= more


@settings(max_examples=50, deadline=None)
@given(seed=SEEDS, family=st.integers(2, 12), threshold=st.floats(0.05, 0.95))
def test_a_stricter_threshold_never_finds_fewer_independent_trials(
    seed: int, family: int, threshold: float
) -> None:
    rng = np.random.default_rng(seed)
    common = rng.normal(0, 0.01, 120)
    trials = [common * rng.uniform(0, 1) + rng.normal(0, 0.01, 120) for _ in range(family)]

    loose = effective_trials(trials, threshold=threshold)
    strict = effective_trials(trials, threshold=min(1.0, threshold + 0.04))

    assert 1 <= loose.effective <= strict.effective <= family


@settings(max_examples=50, deadline=None)
@given(seed=SEEDS, drift=st.floats(-0.002, 0.004), declared=st.integers(1, 10_000))
def test_the_deflated_sharpe_is_a_probability_a_wider_search_lowers(
    seed: int, drift: float, declared: int
) -> None:
    rng = np.random.default_rng(seed)
    trials = list(rng.normal(drift, 0.01, size=(10, 150)))

    given_only = deflated_sharpe_ratio(trials[0], trials)
    wider = deflated_sharpe_ratio(trials[0], trials, trials=declared + 10)

    assert given_only is not None
    assert wider is not None
    assert 0 <= wider.dsr <= given_only.dsr <= 1


@settings(max_examples=40, deadline=None)
@given(
    seed=SEEDS,
    configurations=st.integers(2, 8),
    partitions=st.sampled_from([2, 4, 6, 8]),
)
def test_pbo_is_a_share_of_every_symmetric_split(
    seed: int, configurations: int, partitions: int
) -> None:
    rng = np.random.default_rng(seed)
    returns = rng.normal(0, 0.01, size=(160, configurations))

    found = probability_of_backtest_overfitting(returns, partitions=partitions)

    assert found is not None
    assert 0 <= found.pbo <= 1
    assert found.combinations == math.comb(partitions, partitions // 2) == len(found.logits)


@settings(max_examples=50, deadline=None)
@given(seed=SEEDS, blocks=st.integers(2, 9), per_path=st.integers(1, 4))
def test_every_path_is_counted_once_with_or_without_a_ratio(
    seed: int, blocks: int, per_path: int
) -> None:
    rng = np.random.default_rng(seed)
    stretches = [
        np.zeros(10) if rng.uniform() < 0.3 else rng.normal(0, 0.01, 10) for _ in range(blocks)
    ]

    found = combinatorial_paths(stretches, per_path=per_path, periods_per_year=252)

    if per_path > blocks:
        assert found is None
        return
    assert found is not None
    assert found.paths + found.undefined == math.comb(blocks, per_path)


@settings(max_examples=50, deadline=None)
@given(
    trades=st.lists(st.floats(-0.5, 0.5), min_size=2, max_size=40),
    seed=SEEDS,
)
def test_a_bootstrap_never_loses_more_than_everything(trades: list[float], seed: int) -> None:
    found = bootstrap_trades(trades, simulations=60, seed=seed)

    assert found is not None
    assert all(r > -1 for r in found.final_returns)
    assert all(0 <= d < 1 for d in found.max_drawdowns)
    assert found.return_percentile(5) <= found.return_percentile(50)
    assert found.return_percentile(50) <= found.return_percentile(95)
    assert 0 <= found.profit_share <= 1
