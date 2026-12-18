"""The direction model: its features, rows, out-of-sample judgement and call."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.conformal import Threshold
from investinglab.analytics.direction import (
    FEATURES,
    Call,
    DecisionRule,
    Refusal,
    Verdict,
    assess,
    challenge,
    decide,
    direction_dataset,
    direction_features,
    drivers,
    fit_direction,
    persistence,
    walk_forward,
)

if TYPE_CHECKING:
    from collections.abc import Callable


def _bars(returns: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """SYNTHETIC bars from some returns: closes, highs and lows around them, a volume."""
    close = 100.0 * np.exp(np.cumsum(returns))
    spread = np.abs(returns) + 0.002
    volume = 1000.0 + 100.0 * np.arange(close.size) % 7
    return close, close * (1 + spread), close * (1 - spread), volume


def _reverting(n: int = 400, seed: int = 0) -> np.ndarray:
    """SYNTHETIC returns that undo most of the last one: a bar's direction is predictable."""
    rng = np.random.default_rng(seed)
    noise = rng.normal(0, 0.01, n)
    returns = np.zeros(n)
    for t in range(1, n):
        returns[t] = -0.8 * returns[t - 1] + noise[t]
    return returns


def test_the_features_are_cryptoworlds_and_volume_only_if_there_is_one() -> None:
    close, high, low, volume = _bars(_reverting())

    found = direction_features(close, high, low, volume)
    without = direction_features(pd.Series(close), high, low)

    assert tuple(found.columns) == FEATURES
    assert tuple(without.columns) == FEATURES[:-1]
    assert found.iloc[60:].notna().all().all()


def test_a_jump_from_no_volume_is_unknown_not_a_change_of_zero() -> None:
    close, high, low, volume = _bars(_reverting(80))
    volume[40] = 0.0

    found = direction_features(close, high, low, volume)

    assert np.isnan(found["vol_change"].iloc[41])


def test_persistence_repeats_the_last_move() -> None:
    found = persistence([1.0, 2.0, 1.5, 1.5, 3.0], 2)

    assert np.isnan(found[:2]).all()
    assert found[2:].tolist() == [1.0, 0.0, 1.0]


def test_the_rows_have_features_and_an_outcome_and_the_last_bars_have_none() -> None:
    close, high, low, volume = _bars(_reverting(200))
    features = direction_features(close, high, low, volume)

    data = direction_dataset(features, close, horizon=5)

    assert data.positions[0] == 49
    assert data.positions[-1] == 200 - 5 - 1
    assert data.targets.tolist() == (close[data.positions + 5] > close[data.positions]).tolist()
    assert data.naive.tolist() == (close[data.positions] > close[data.positions - 5]).tolist()
    assert data.last is not None
    assert data.rows.shape == (data.targets.size, len(FEATURES))


def test_the_last_bar_is_none_if_one_of_its_features_is_unknown() -> None:
    close, high, low, volume = _bars(_reverting(120))
    volume[-2:] = 0.0

    data = direction_dataset(direction_features(close, high, low, volume), close, horizon=1)

    assert data.last is None


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: direction_dataset(pd.DataFrame({"a": [1.0]}), [1.0], horizon=0), "one bar"),
        (lambda: direction_dataset(pd.DataFrame({"a": [1.0]}), [1.0, 2.0]), "one row"),
        (lambda: assess([], []), "one probability per outcome"),
        (lambda: assess([1, 0], [0.5]), "one probability per outcome"),
        (lambda: assess([1, 2], [0.5, 0.5]), "0 or 1"),
        (lambda: assess([1, 0], [0.5, 1.5]), r"in \[0, 1\]"),
        (lambda: assess([1, 0], [0.5, 0.5], naive=[1]), "one naive answer"),
        (lambda: walk_forward(np.ones((3, 2)), [1, 0]), "one target per row"),
    ],
)
def test_what_is_not_an_input_is_refused(call: Callable[[], object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        call()


def _answers(n: int, hit: float, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """SYNTHETIC outcomes and probabilities right ``hit`` of the time."""
    rng = np.random.default_rng(seed)
    truth = rng.integers(0, 2, n)
    right = rng.random(n) < hit
    confidence = 0.5 + rng.uniform(0.05, 0.3, n)
    up = np.where(truth == 1, confidence, 1 - confidence)
    return truth, np.where(right, up, 1 - up)


def test_an_edge_must_beat_the_majority_beyond_chance_and_persistence_too() -> None:
    truth, probabilities = _answers(600, 0.7, 1)
    coin = np.random.default_rng(2).integers(0, 2, truth.size)

    found = assess(truth, probabilities, naive=coin)
    lucky = assess(truth, probabilities, naive=truth)
    unpaired = assess(truth, probabilities)

    assert found.accuracy == pytest.approx(0.7, abs=0.05)
    assert found.edge.significant
    assert found.persistence is not None
    assert found.persistence.replaces
    assert found.verdict is Verdict.EDGE
    assert lucky.verdict is Verdict.WEAK  # persistence was always right
    assert unpaired.verdict is Verdict.WEAK  # nothing to judge persistence by
    assert found.naive_accuracy == pytest.approx(0.5, abs=0.06)


def test_a_coin_toss_has_no_edge() -> None:
    truth, probabilities = _answers(400, 0.45, 3)

    found = assess(truth, probabilities)

    assert found.verdict is Verdict.NO_EDGE
    assert found.auc is not None
    assert found.auc < 0.5


def test_the_brier_is_nested_and_the_threshold_calibrated_on_the_first_half() -> None:
    truth, probabilities = _answers(200, 0.65, 4)

    found = assess(truth, probabilities)

    assert found.platt is not None
    assert found.brier_nested
    assert found.brier is not None
    assert 0 < found.brier < 0.3
    assert found.threshold is not None
    assert found.threshold.calibration == 100
    assert found.holdout is not None
    assert found.holdout.observations == 100
    assert found.adaptive is not None
    assert found.adaptive.observations == 100
    assert 0 < found.precision_up <= 1
    assert 0 < found.recall_up <= 1
    assert 0 < found.f1_up <= 1


def test_a_short_stretch_is_scored_on_what_its_calibrator_saw_and_says_so() -> None:
    truth, probabilities = _answers(30, 0.65, 5)

    found = assess(truth, probabilities)

    assert not found.brier_nested
    assert found.brier is not None
    assert found.threshold is None
    assert found.holdout is None


def test_one_outcome_has_no_calibration_no_auc_and_no_threshold() -> None:
    found = assess(np.ones(80, dtype=int), np.full(80, 0.6))

    assert found.platt is None
    assert found.brier is None
    assert not found.brier_nested
    assert found.auc is None
    assert found.threshold is None
    assert found.precision_up == 1.0
    assert found.recall_up == 1.0
    assert assess([0, 0], [0.3, 0.4]).precision_up == 0.0
    assert assess([0, 0], [0.3, 0.4]).recall_up == 0.0
    assert assess([0, 0], [0.3, 0.4]).f1_up == 0.0


def test_a_challenger_replaces_the_champion_only_if_it_wins() -> None:
    better = challenge([True, False] * 50, [True] * 100)
    equal = challenge([True, False] * 50, [False, True] * 50)

    assert better.replaces
    assert not equal.replaces
    assert not challenge([], []).replaces


def test_the_call_is_the_conformal_set_or_the_band() -> None:
    tight = Threshold(alpha=0.1, calibration=100, q_hat=0.45, degenerate=False)
    loose = Threshold(alpha=0.1, calibration=100, q_hat=0.6, degenerate=False)

    assert decide(0.8, tight)[:2] == (DecisionRule.CONFORMAL, Call.UP)
    assert decide(0.2, tight)[:2] == (DecisionRule.CONFORMAL, Call.DOWN)
    assert decide(0.5, tight)[:2] == (DecisionRule.CONFORMAL, Call.NEITHER)
    assert decide(0.5, loose)[:2] == (DecisionRule.CONFORMAL, Call.BOTH)
    assert decide(0.56, None) == (DecisionRule.FIXED_BAND, Call.UP, None)
    assert decide(0.44, None) == (DecisionRule.FIXED_BAND, Call.DOWN, None)
    assert decide(0.52, None) == (DecisionRule.FIXED_BAND, Call.NEUTRAL, None)


class _FirstColumn:
    """SYNTHETIC: a rise is likelier the larger the first feature."""

    def predict_proba(self, rows: np.ndarray) -> np.ndarray:
        up = 1 / (1 + np.exp(-rows[:, 0]))
        return np.column_stack([1 - up, up])


def test_the_drivers_are_what_moves_the_call_when_set_to_its_median() -> None:
    rows = np.array([[0.0, 5.0], [1.0, 5.0], [2.0, 5.0]])

    found = drivers(_FirstColumn(), rows, [3.0, 9.0], ("first", "second"))

    assert [driver.feature for driver in found] == ["first", "second"]
    assert found[0].contribution == pytest.approx(1 / (1 + np.exp(-3)) - 1 / (1 + np.exp(-1)))
    assert found[1].contribution == 0.0


def test_a_predictable_world_has_an_edge_out_of_sample() -> None:
    close, high, low, volume = _bars(_reverting(500))

    found = fit_direction(close, high, low, volume, horizon=1)

    assert found.refusal is None
    assert found.assessment is not None
    assert found.assessment.verdict is Verdict.EDGE
    assert found.walk is not None
    assert len(found.walk.splits) == 6
    assert found.call is not None
    assert found.probability is not None
    assert 0 <= found.probability <= 1
    assert found.importance[0].name in {"ret_1", "rsi_7", "bb_position", "stoch_k", "rsi_14"}
    assert len(found.drivers) == 6


def test_what_cannot_be_learnt_is_refused() -> None:
    rising = np.full(300, 0.01)
    close, high, low, volume = _bars(rising)

    assert fit_direction(*_bars(_reverting(90))).refusal is Refusal.FEW_BARS
    assert fit_direction(*_bars(_reverting(120))).refusal is Refusal.FEW_ROWS
    assert fit_direction(close, high, low, volume).refusal is Refusal.ONE_CLASS


def test_without_two_outcomes_to_learn_from_nothing_is_judged() -> None:
    returns = np.full(300, 0.01)
    returns[-20:] = -0.01  # the only falls are in the last stretch

    found = fit_direction(*_bars(returns), horizon=1)

    assert found.refusal is Refusal.NO_TEST
    assert found.call is None


def test_short_stretches_are_judged_but_too_short_for_the_importance() -> None:
    rng = np.random.default_rng(6)
    rows = rng.normal(size=(36, 3))
    targets = (rows[:, 0] + rng.normal(0, 0.5, 36) > 0).astype(int)

    found = walk_forward(rows, targets, horizon=1)

    assert len(found.splits) == 3  # nine rows each
    assert found.positions.size == found.probabilities.size
    assert found.drops.shape == (0, len(found.clusters))


def test_a_last_bar_with_an_unknown_feature_gets_no_call() -> None:
    close, high, low, volume = _bars(_reverting(160))
    volume[-2:] = 0.0

    found = fit_direction(close, high, low, volume, horizon=1)

    assert found.assessment is not None
    assert found.call is None
    assert found.probability is None
    assert found.drivers == ()
