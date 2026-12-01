"""Worlds without edge built from SYNTHETIC returns (ADR-0056)."""

from __future__ import annotations

import numpy as np
import pytest

from investinglab.analytics.validation import NullWorld, null_returns

RETURNS = np.random.default_rng(4).standard_t(4, 600) * 0.02 + 0.001  # fat tails and a drift


def test_a_random_walk_has_the_series_volatility_and_no_drift() -> None:
    found = null_returns(NullWorld.RANDOM_WALK, RETURNS, 200_000, rng=np.random.default_rng(1))

    assert found.size == 200_000
    assert np.log1p(found).std() == pytest.approx(np.log1p(RETURNS).std(ddof=1), rel=0.01)
    assert (1 + found).mean() == pytest.approx(1.0, abs=2e-4)  # a martingale


def test_a_bootstrap_resamples_the_demeaned_returns_in_blocks() -> None:
    centred = RETURNS - RETURNS.mean()

    found = null_returns(NullWorld.BOOTSTRAP, RETURNS, 1_000, rng=np.random.default_rng(2))
    again = null_returns(NullWorld.BOOTSTRAP, RETURNS, 1_000, rng=np.random.default_rng(2))

    assert np.array_equal(found, again)
    assert np.isin(found, centred).all()
    assert found.size == 1_000  # longer than the series: it wraps around
    many = null_returns(NullWorld.BOOTSTRAP, RETURNS, 300_000, rng=np.random.default_rng(3))
    assert many.mean() == pytest.approx(0.0, abs=5e-4)  # no drift left


def test_a_block_permutation_keeps_each_block_and_shuffles_their_order() -> None:
    centred = RETURNS - RETURNS.mean()

    found = null_returns(
        NullWorld.BLOCK_PERMUTATION, RETURNS, 600, rng=np.random.default_rng(5), block=50
    )

    assert np.allclose(np.sort(found), np.sort(centred))
    assert found.mean() == pytest.approx(0.0, abs=1e-12)  # exactly the demeaned series
    assert not np.array_equal(found, centred)
    starts = {round(float(v), 12) for v in centred[::50]}
    assert {round(float(v), 12) for v in found[::50]} == starts  # whole blocks moved
    shorter = null_returns("block_permutation", RETURNS, 100, rng=np.random.default_rng(5))
    assert shorter.size == 100


def test_what_cannot_be_a_null_world_is_refused() -> None:
    rng = np.random.default_rng(0)

    with pytest.raises(ValueError, match="at least 2 returns"):
        null_returns(NullWorld.BOOTSTRAP, [0.01, np.nan], 10, rng=rng)
    with pytest.raises(ValueError, match="cannot give 700"):
        null_returns(NullWorld.BLOCK_PERMUTATION, RETURNS, 700, rng=rng)
    with pytest.raises(ValueError, match="-100 %"):
        null_returns(NullWorld.BOOTSTRAP, [-0.99, 0.5, 0.6], 10, rng=rng)
    with pytest.raises(ValueError, match="not a valid NullWorld"):
        null_returns("sideways", RETURNS, 10, rng=rng)
