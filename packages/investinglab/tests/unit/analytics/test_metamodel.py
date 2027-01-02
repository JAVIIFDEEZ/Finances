"""The meta-model on SYNTHETIC trades and features (ADR-0066)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from investinglab.analytics.labeling import realized_volatility, triple_barrier
from investinglab.analytics.metamodel import (
    MetaEvaluation,
    MetaModel,
    MetaModelConfig,
    Refusal,
    conviction,
    fit_meta_model,
    market_features,
    train_meta_model,
)

HORIZON = 4


def _noise(bars: int, seed: int = 0, edge: np.ndarray | None = None) -> pd.DataFrame:
    """SYNTHETIC features: four of pure noise, and ``edge`` if it is given."""
    rng = np.random.default_rng(seed)
    data = {f"f{i}": rng.normal(0, 1, bars) for i in range(4)}
    if edge is not None:
        data["edge"] = edge
    return pd.DataFrame(data)


def _trades(count: int, wins: np.ndarray | int) -> dict[str, np.ndarray]:
    """SYNTHETIC trades one after the other, each ``HORIZON`` bars long."""
    hits = np.arange(count) < wins if isinstance(wins, int) else np.asarray(wins)
    entries = np.arange(count) * (HORIZON + 1)
    return {
        "entries": entries,
        "exits": entries + HORIZON,
        "hits": hits.astype(int),
        "weights": np.ones(count),
    }


def _fit(
    features: pd.DataFrame, trades: dict[str, np.ndarray], config: MetaModelConfig | None = None
) -> MetaModel:
    return fit_meta_model(
        features,
        trades["entries"],
        trades["exits"],
        trades["hits"],
        trades["weights"],
        config=config,
    )


def _telling(count: int = 160, seed: int = 3) -> tuple[pd.DataFrame, dict[str, np.ndarray]]:
    """SYNTHETIC trades whose outcome a feature tells, with some noise on it."""
    rng = np.random.default_rng(seed)
    wins = rng.random(count) < 0.5
    trades = _trades(count, wins)
    bars = int(trades["exits"][-1]) + 5
    edge = rng.normal(0, 0.05, bars)
    edge[trades["entries"]] += wins
    return _noise(bars, seed=1, edge=edge), trades


# ── Features ─────────────────────────────────────────────────────────────


def _walk(n: int = 120, seed: int = 4) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return 100.0 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, n)))


def test_the_features_describe_the_market_at_each_close() -> None:
    close = pd.Series(_walk(), index=pd.bdate_range("2024-01-02", periods=120))
    found = market_features(close, close * 1.01, close * 0.99, np.full(120, 5.0))
    assert list(found.columns) == [
        "ret_1",
        "ret_5",
        "ret_20",
        "vol_20",
        "vol_regime",
        "dist_sma50",
        "drawdown_60",
        "range_pct",
        "volume_ratio",
    ]
    assert found.index.equals(close.index)
    assert found.iloc[:61].isna().any(axis=1).all()  # still warming up
    assert found.iloc[61:].notna().all(axis=None)
    np.testing.assert_allclose(found["vol_20"], realized_volatility(close.to_numpy(), 20))
    assert found["ret_5"].iloc[30] == pytest.approx(close.iloc[30] / close.iloc[25] - 1)
    assert (found["drawdown_60"].dropna() <= 0).all()
    np.testing.assert_allclose(found["volume_ratio"].dropna(), 1.0)
    np.testing.assert_allclose(found["range_pct"], 0.02)


def test_without_a_volume_there_is_no_volume_feature() -> None:
    found = market_features(_walk())
    assert "volume_ratio" not in found.columns
    assert (found["range_pct"] == 0).all()  # the closes stand in for the highs and lows


# ── Training ─────────────────────────────────────────────────────────────


def test_it_learns_a_real_pattern_beyond_luck() -> None:
    features, trades = _telling()
    model = _fit(features, trades)
    assert model.refusal is None
    evaluation = model.evaluation
    assert evaluation is not None
    assert evaluation.precision is not None
    assert evaluation.precision > evaluation.baseline
    assert evaluation.p_value is not None
    assert evaluation.p_value < 0.01
    assert model.usable


def test_it_says_so_when_there_is_nothing_to_learn() -> None:
    trades = _trades(120, 60)
    model = _fit(_noise(int(trades["exits"][-1]) + 5, seed=9), trades)
    assert model.refusal is None
    assert not model.usable


def test_the_test_trades_are_always_the_last() -> None:
    features, trades = _telling(140)
    model = _fit(features, trades)
    assert model.evaluation is not None
    tested = model.test_entries
    assert tested.tolist() == trades["entries"][-tested.size :].tolist()
    assert model.train + tested.size <= model.events
    assert tested.size < model.train
    assert model.test_start == tested[0]


def test_the_training_trades_that_reach_the_test_are_purged() -> None:
    features, trades = _telling(140)
    strict = _fit(features, trades, MetaModelConfig(embargo_bars=40))
    loose = _fit(features, trades, MetaModelConfig(embargo_bars=0))
    assert strict.train < loose.train


@pytest.mark.parametrize(
    ("count", "wins", "config", "refusal"),
    [
        (0, 0, MetaModelConfig(), Refusal.NO_EVENTS),
        (8, 4, MetaModelConfig(), Refusal.FEW_EVENTS),
        (50, 25, MetaModelConfig(), Refusal.SHORT_TEST),  # 35 to train, below 40
        (60, 30, MetaModelConfig(min_test_events=30), Refusal.SHORT_TEST),
        (120, 60, MetaModelConfig(embargo_bars=1_000), Refusal.PURGED),
        (120, 120, MetaModelConfig(), Refusal.ONE_CLASS),
    ],
)
def test_it_refuses_what_it_cannot_learn_or_judge(
    count: int, wins: int, config: MetaModelConfig, refusal: Refusal
) -> None:
    trades = _trades(count, wins)
    model = _fit(_noise(800), trades, config)
    assert model.refusal is refusal
    assert model.evaluation is None
    assert not model.usable
    with pytest.raises(ValueError, match="no meta-model"):
        model.probabilities(_noise(3))


def test_entries_with_unknown_features_are_left_out() -> None:
    features, trades = _telling()
    features.iloc[trades["entries"][:10], 0] = np.nan
    assert _fit(features, trades).events == trades["entries"].size - 10


def test_the_inputs_must_line_up() -> None:
    trades = _trades(50, 25)
    with pytest.raises(ValueError, match="one entry, exit, hit and weight"):
        fit_meta_model(_noise(300), trades["entries"], trades["exits"][:-1], [1], [1.0])
    with pytest.raises(ValueError, match="rows of features"):
        _fit(_noise(10), trades)


@pytest.mark.parametrize(
    "changes",
    [{"test_fraction": 1.0}, {"embargo_bars": -1}, {"min_train_events": 1}, {"alpha": 0.0}],
)
def test_the_configuration_must_make_sense(changes: dict[str, float]) -> None:
    with pytest.raises(ValueError, match=r"test share|embargo|level"):
        MetaModelConfig(**changes)  # type: ignore[arg-type]


def test_it_trains_on_the_triple_barrier_of_a_series() -> None:
    close = _walk(400)
    labels = triple_barrier(close, close * 1.01, close * 0.99, entries=range(70, 390, 2))
    model = train_meta_model(market_features(close), labels, hurdle=0.001)
    assert model.events == len(labels)
    assert model.refusal is None


# ── Probabilities and sizes ──────────────────────────────────────────────


def test_a_trained_model_reads_its_own_features() -> None:
    features, trades = _telling()
    model = _fit(features, trades)
    rows = features.iloc[trades["entries"][-5:]].copy()
    rows.iloc[0, 1] = np.nan
    found = model.probabilities(rows)
    assert math.isnan(found[0])
    assert ((found[1:] >= 0) & (found[1:] <= 1)).all()
    with pytest.raises(ValueError, match="reads"):
        model.probabilities(rows.iloc[:, :3])


def test_the_conviction_sizes_by_probability_and_trades_fully_what_it_cannot_judge() -> None:
    features, trades = _telling()
    model = _fit(features, trades)
    assert model.usable
    at = np.append(model.test_entries, 2)
    features.iloc[2, 0] = np.nan  # a signal whose features are still warming up
    sizes = conviction(model, features, at, max_fraction=0.6)
    assert ((sizes >= 0) & (sizes <= 0.6)).all()
    assert sizes[-1] == 0.6
    assert (sizes[:-1] == 0).any()  # the losers it recognises are not traded
    assert conviction(model, features, []).size == 0


def test_a_model_that_adds_nothing_sizes_every_signal_fully() -> None:
    refused = MetaModel(events=3, features=("f0",), refusal=Refusal.FEW_EVENTS)
    np.testing.assert_array_equal(conviction(refused, _noise(10), [1, 2], max_fraction=0.5), 0.5)


# ── What the evaluation says ─────────────────────────────────────────────


def _evaluation(hits: list[int], probabilities: list[float]) -> MetaEvaluation:
    return MetaEvaluation(
        hits=np.array(hits),
        probabilities=np.array(probabilities),
        weights=np.ones(len(hits)),
    )


def test_an_edge_within_luck_is_not_usable() -> None:
    # CryptoWorld's rule would take it: five trades or more and two points over the baseline
    hits = [1] * 34 + [0] * 66
    probabilities = [0.6] * 24 + [0.4] * 10 + [0.6] * 41 + [0.4] * 25
    found = _evaluation(hits, probabilities)
    assert found.selected == 65
    assert found.edge is not None
    assert found.edge >= 0.02
    assert found.p_value is not None
    assert found.p_value > 0.05
    assert not found.usable


def test_an_evaluation_that_takes_nothing_does_not_know_its_precision() -> None:
    found = _evaluation([1, 0, 1], [0.1, 0.2, 0.3])
    assert (found.precision, found.edge, found.p_value) == (None, None, None)
    assert found.taken_share == 0.0
    assert found.accuracy == pytest.approx(1 / 3)
    assert not found.usable


def test_the_p_value_at_the_edges() -> None:
    assert _evaluation([0, 0, 1], [0.9, 0.9, 0.1]).p_value == 1.0  # no win taken
    assert _evaluation([1, 1], [0.0, 0.0]).p_value is None
    assert _evaluation([0, 0], [0.9, 0.9]).p_value == 1.0


@given(
    hits=st.lists(st.integers(0, 1), min_size=1, max_size=60),
    seed=st.integers(0, 1_000),
)
def test_the_evaluation_stays_in_its_ranges(hits: list[int], seed: int) -> None:
    rng = np.random.default_rng(seed)
    found = MetaEvaluation(
        hits=np.array(hits),
        probabilities=rng.random(len(hits)),
        weights=rng.uniform(0.1, 1.0, len(hits)),
    )
    assert 0 <= found.accuracy <= 1
    assert 0 <= found.baseline <= 1
    assert 0 <= found.taken_share <= 1
    if found.p_value is not None:
        assert 0 <= found.p_value <= 1
    if found.usable:
        assert found.edge is not None
        assert found.edge >= found.config.min_edge
