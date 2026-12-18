"""The triple barrier and meta-labelling on SYNTHETIC prices (ADR-0065)."""

from __future__ import annotations

import math

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from investinglab.analytics.labeling import (
    BET_FLOOR,
    Barriers,
    Outcome,
    average_uniqueness,
    bet_size,
    meta_labels,
    realized_volatility,
    triple_barrier,
)


def _walk(n: int = 120, seed: int = 4, drift: float = 0.0005, vol: float = 0.02) -> np.ndarray:
    """SYNTHETIC closes: a geometric random walk."""
    rng = np.random.default_rng(seed)
    return 100.0 * np.exp(np.cumsum(rng.normal(drift, vol, n)))


def _warmed(then: np.ndarray, seed: int = 1, bars: int = 60) -> np.ndarray:
    """SYNTHETIC closes: a noisy stretch that gives a volatility, then ``then`` from its end."""
    rng = np.random.default_rng(seed)
    warmup = 100.0 + np.cumsum(rng.normal(0.0, 1.0, bars))
    return np.concatenate([warmup, warmup[-1] * then])


# ── The barriers ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"profit_mult": 0.0}, "profit_mult"),
        ({"stop_mult": math.nan}, "stop_mult"),
        ({"horizon": 0}, "horizon"),
        ({"vol_window": 1}, "two returns"),
    ],
)
def test_barriers_must_make_sense(changes: dict[str, float], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Barriers(**changes)  # type: ignore[arg-type]


def test_the_defaults_are_cryptoworlds() -> None:
    assert Barriers() == Barriers(profit_mult=2.0, stop_mult=1.0, horizon=10, vol_window=20)


# ── The volatility ───────────────────────────────────────────────────────


def test_the_volatility_of_a_bar_leaves_its_own_return_out() -> None:
    close = np.concatenate([np.full(40, 100.0), [200.0], np.full(20, 200.0)])
    vol = realized_volatility(close, window=20)
    assert vol[40] == 0.0  # the jump is bar 40's own return
    assert vol[41] > 0.0


def test_there_is_no_volatility_before_a_full_window() -> None:
    vol = realized_volatility(_walk(60), window=20)
    assert np.isnan(vol[:21]).all()
    assert np.isfinite(vol[21:]).all()
    assert np.isnan(realized_volatility(_walk(21), window=20)).all()


def test_the_volatility_is_the_sample_deviation_of_the_returns_before() -> None:
    close = _walk(50)
    returns = np.diff(close) / close[:-1]
    assert realized_volatility(close, 10)[30] == pytest.approx(np.std(returns[19:29], ddof=1))


def test_the_volatility_needs_a_window_and_real_prices() -> None:
    with pytest.raises(ValueError, match="two returns"):
        realized_volatility(_walk(), window=1)
    with pytest.raises(ValueError, match="finite and positive"):
        realized_volatility([100.0, math.nan, 101.0])
    with pytest.raises(ValueError, match="one-dimensional"):
        realized_volatility(np.ones((3, 3)))


# ── The triple barrier ───────────────────────────────────────────────────


def test_a_clean_rally_reaches_the_target() -> None:
    close = _warmed(np.cumprod(np.full(20, 1.05)))
    found = triple_barrier(
        close, close * 1.001, close * 0.999, entries=[60], barriers=Barriers(1.0, 1.0, 10)
    )
    assert found.outcomes.tolist() == [Outcome.TARGET]
    assert found.exit_prices[0] == found.upper[0]
    assert found.returns[0] > 0
    assert found.count(Outcome.TARGET) == len(found) == 1


def test_a_short_reaches_its_target_below() -> None:
    close = _warmed(np.cumprod(np.full(20, 0.95)))
    found = triple_barrier(close, entries=[60], sides=-1, barriers=Barriers(1.0, 1.0, 10))
    assert found.outcomes.tolist() == [Outcome.TARGET]
    assert found.exit_prices[0] == found.lower[0]
    assert found.returns[0] > 0  # a short gains on the fall


def test_a_shorts_multiples_follow_the_trade_not_the_price() -> None:
    close = _warmed(np.ones(20))
    sigma = realized_volatility(close, 20)[60]
    longs = triple_barrier(close, entries=[60], barriers=Barriers(3.0, 1.0, 10))
    shorts = triple_barrier(close, entries=[60], sides=-1, barriers=Barriers(3.0, 1.0, 10))
    entry = close[60]
    assert longs.upper[0] == pytest.approx(entry * (1 + 3 * sigma))  # a long's target
    assert longs.lower[0] == pytest.approx(entry * (1 - sigma))  # and its stop
    assert shorts.upper[0] == pytest.approx(entry * (1 + sigma))  # a short's stop
    assert shorts.lower[0] == pytest.approx(entry * (1 - 3 * sigma))  # and its target


def test_a_bar_that_touches_both_barriers_is_a_stop_whichever_the_side() -> None:
    close = _warmed(np.ones(2), seed=2)
    base = close[-1]
    high = np.concatenate([close[:-1] * 1.001, [base * 1.5]])
    low = np.concatenate([close[:-1] * 0.999, [base * 0.5]])
    high[59], low[59] = close[59], close[59]
    for side in (1, -1):
        found = triple_barrier(
            close, high, low, entries=[59], sides=side, barriers=Barriers(0.5, 0.5, 3)
        )
        assert found.outcomes.tolist() == [Outcome.STOP]
        assert found.returns[0] < 0


def test_a_flat_market_runs_out_of_time_at_its_close() -> None:
    close = _warmed(np.ones(20), seed=3)
    found = triple_barrier(close, entries=[60], barriers=Barriers(3.0, 3.0, 8))
    assert found.outcomes.tolist() == [Outcome.TIME]
    assert found.held.tolist() == [8]
    assert found.exit_prices[0] == close[68]
    assert found.returns[0] == 0.0


def test_an_entry_whose_horizon_runs_past_the_data_is_unresolved() -> None:
    close = _warmed(np.ones(5), seed=3)
    found = triple_barrier(close, entries=[60, 64], barriers=Barriers(3.0, 3.0, 8))
    assert len(found) == 0
    assert found.unresolved == 2  # the last bar has no bar after it


def test_one_that_touches_a_barrier_before_the_end_is_labelled() -> None:
    close = _warmed(np.array([1.0, 1.0, 1.5]))
    found = triple_barrier(close, entries=[60], barriers=Barriers(1.0, 1.0, 10))
    assert found.outcomes.tolist() == [Outcome.TARGET]
    assert found.unresolved == 0


def test_entries_without_a_volatility_are_counted_apart() -> None:
    close = np.concatenate([np.full(30, 100.0), _walk(30) * 1.0])
    found = triple_barrier(close, entries=[5, 25, 50], barriers=Barriers(vol_window=10))
    assert found.warming == 1  # bar 5: no window yet
    assert found.flat == 1  # bar 25: ten unchanged closes before it
    assert found.entries.tolist() == [50]


def test_every_bar_is_an_entry_unless_told_otherwise() -> None:
    close = _walk(80)
    found = triple_barrier(close)
    assert len(found) + found.warming + found.flat + found.unresolved == close.size
    assert found.entries[0] == Barriers().vol_window + 1


def test_wider_barriers_take_longer_to_resolve() -> None:
    close = _walk(400)
    tight = triple_barrier(close, close * 1.01, close * 0.99, barriers=Barriers(0.5, 0.5))
    wide = triple_barrier(close, close * 1.01, close * 0.99, barriers=Barriers(5.0, 5.0))
    assert wide.held.mean() > tight.held.mean()
    assert wide.count(Outcome.TIME) > tight.count(Outcome.TIME)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"entries": [30, 20]}, "increasing"),
        ({"entries": [30, 30]}, "increasing"),
        ({"entries": [-1]}, "increasing"),
        ({"entries": [120]}, "increasing"),
        ({"entries": [30.5]}, "whole numbers"),
        ({"entries": [30, 40], "sides": [1]}, "sides"),
        ({"entries": [30], "sides": 0}, "sides"),
        ({"high": np.ones(119)}, "for 120 closes"),
        ({"low": np.zeros(120)}, "finite and positive"),
    ],
)
def test_the_inputs_must_make_sense(kwargs: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        triple_barrier(_walk(120), **kwargs)  # type: ignore[arg-type]


def test_no_entries_label_nothing() -> None:
    found = triple_barrier(_walk(), entries=[])
    assert len(found) == found.warming == found.unresolved == 0


# ── Uniqueness and meta-labels ───────────────────────────────────────────


def test_labels_that_overlap_weigh_less() -> None:
    np.testing.assert_allclose(average_uniqueness([0, 0], [9, 9], 20), [0.5, 0.5])
    np.testing.assert_allclose(average_uniqueness([0, 10], [9, 19], 20), [1.0, 1.0])
    # half of the first one's bars are shared: (5 * 1 + 5 * 0.5) / 10
    np.testing.assert_allclose(average_uniqueness([0, 5], [9, 14]), [0.75, 0.75])
    assert average_uniqueness([], []).size == 0


@pytest.mark.parametrize(
    ("entries", "exits", "bars", "message"),
    [
        ([0, 1], [3], None, "2 entries and 1 exits"),
        ([5], [3], None, "forwards"),
        ([0], [10], 10, "forwards"),
    ],
)
def test_uniqueness_needs_labels_that_run_forwards(
    entries: list[int], exits: list[int], bars: int | None, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        average_uniqueness(entries, exits, bars)


def test_a_meta_label_says_whether_the_trade_was_right() -> None:
    close = _walk(300)
    found = triple_barrier(close, close * 1.01, close * 0.99, entries=range(30, 280, 7))
    meta = meta_labels(found)
    assert meta.hits.tolist() == (found.returns > 0).astype(int).tolist()
    assert meta.hit_rate == pytest.approx(meta.hits.mean())
    np.testing.assert_allclose(meta.weights, average_uniqueness(found.entries, found.exits))
    costly = meta_labels(found, hurdle=0.01)
    assert costly.hits.sum() < meta.hits.sum()  # beating the costs is harder than zero


def test_meta_labels_without_trades_have_no_hit_rate() -> None:
    assert meta_labels(triple_barrier(_walk(), entries=[])).hit_rate is None
    with pytest.raises(ValueError, match="finite"):
        meta_labels(triple_barrier(_walk(), entries=[]), hurdle=math.inf)


# ── Bet size ─────────────────────────────────────────────────────────────


def test_no_conviction_sizes_nothing() -> None:
    assert bet_size(BET_FLOOR) == 0.0
    assert bet_size(0.3) == 0.0
    assert bet_size(0.75) == pytest.approx(0.5)
    assert bet_size(1.0, max_fraction=0.4) == pytest.approx(0.4)
    assert bet_size(0.0, floor=0.0) == 0.0
    assert bet_size(0.5, floor=0.0) == pytest.approx(0.5)


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ((1.2,), "probability"),
        ((math.nan,), "probability"),
        ((0.7, 0.0), "largest fraction"),
        ((0.7, 1.5), "largest fraction"),
        ((0.7, 1.0, 1.0), "floor"),
        ((0.7, 1.0, -0.1), "floor"),
    ],
)
def test_bet_size_needs_probabilities_and_fractions(args: tuple[float, ...], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        bet_size(*args)


# ── Properties ───────────────────────────────────────────────────────────

GEOMETRY = st.builds(
    Barriers,
    profit_mult=st.floats(0.25, 4.0),
    stop_mult=st.floats(0.25, 4.0),
    horizon=st.integers(1, 15),
    vol_window=st.integers(2, 30),
)


@given(seed=st.integers(0, 2**32 - 1), barriers=GEOMETRY, short=st.booleans())
def test_each_label_is_the_first_barrier_touched(
    seed: int, barriers: Barriers, short: bool
) -> None:
    close = _walk(150, seed=seed)
    rng = np.random.default_rng(seed)
    high = close * (1 + rng.uniform(0, 0.02, close.size))
    low = close * (1 - rng.uniform(0, 0.02, close.size))
    side = -1 if short else 1
    found = triple_barrier(close, high, low, sides=side, barriers=barriers)
    assert len(found) + found.warming + found.flat + found.unresolved == close.size
    for k in range(len(found)):
        t0, t1 = int(found.entries[k]), int(found.exits[k])
        assert 0 < t1 - t0 <= barriers.horizon
        before = slice(t0 + 1, t1)  # no barrier touched before the exit bar
        assert (high[before] < found.upper[k]).all()
        assert (low[before] > found.lower[k]).all()
        outcome = Outcome(int(found.outcomes[k]))
        if outcome is Outcome.TIME:
            assert t1 - t0 == barriers.horizon
            assert found.exit_prices[k] == close[t1]
        else:
            stop_above = short
            stop = found.upper[k] if stop_above else found.lower[k]
            target = found.lower[k] if stop_above else found.upper[k]
            assert found.exit_prices[k] == (stop if outcome is Outcome.STOP else target)
            assert (found.returns[k] < 0) == (outcome is Outcome.STOP)


@given(spans=st.lists(st.tuples(st.integers(0, 50), st.integers(0, 10)), min_size=1, max_size=30))
def test_uniqueness_is_a_share_of_each_label(spans: list[tuple[int, int]]) -> None:
    entries = [start for start, _ in spans]
    exits = [start + length for start, length in spans]
    weights = average_uniqueness(entries, exits)
    assert ((weights > 0) & (weights <= 1)).all()
    alone = [
        k
        for k, (a, b) in enumerate(zip(entries, exits, strict=True))
        if all(
            b2 < a or a2 > b
            for j, (a2, b2) in enumerate(zip(entries, exits, strict=True))
            if j != k
        )
    ]
    np.testing.assert_allclose(weights[alone], 1.0)


@given(
    p=st.floats(0.0, 1.0),
    q=st.floats(0.0, 1.0),
    fraction=st.floats(0.01, 1.0),
    floor=st.floats(0.0, 0.99),
)
def test_a_bet_grows_with_the_conviction_up_to_its_cap(
    p: float, q: float, fraction: float, floor: float
) -> None:
    low, high = sorted((p, q))
    assert 0.0 <= bet_size(low, fraction, floor) <= bet_size(high, fraction, floor) <= fraction
