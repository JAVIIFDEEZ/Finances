"""Conformal prediction sets: the threshold, the sets, their coverage and the adaptive level."""

from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from investinglab.analytics.conformal import (
    DEFAULT_ALPHA,
    DEFAULT_GAMMA,
    MIN_CALIBRATION,
    Answer,
    PredictionSet,
    adaptive_coverage,
    calibrate,
    coverage,
    nonconformity,
    prediction_set,
)


def _model(n: int, *, skill: float, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """SYNTHETIC probabilities of a model with some skill, and what came true."""
    rng = np.random.default_rng(seed)
    labels = rng.integers(0, 2, size=n)
    probabilities = np.clip(0.5 + skill * (2 * labels - 1) + rng.normal(0, 0.15, n), 0.01, 0.99)
    return probabilities, labels


def test_nonconformity_is_the_probability_not_given_to_what_came_true() -> None:
    scores = nonconformity([0.9, 0.9, 0.2, 0.5], [1, 0, 0, 1])

    assert scores == pytest.approx([0.1, 0.9, 0.2, 0.5])


def test_the_threshold_is_the_finite_sample_quantile() -> None:
    scores = np.arange(1, 41) / 100  # 0.01 .. 0.40

    found = calibrate(scores, alpha=0.1)

    assert found is not None
    # ceil(41 * 0.9) = 37: the 37th smallest, not the 36th of ceil(40 * 0.9)
    assert found.q_hat == pytest.approx(0.37)
    assert found.min_probability == pytest.approx(0.63)
    assert found.calibration == 40
    assert not found.degenerate


def test_a_quantile_outside_the_sample_accepts_both_labels_and_says_so() -> None:
    found = calibrate(np.linspace(0, 0.5, 50), alpha=0.01)  # ceil(51 * 0.99) = 51 > 50

    assert found is not None
    assert found.degenerate
    assert found.q_hat == 1.0
    assert prediction_set(0.99, found.q_hat).answer is Answer.BOTH


def test_without_enough_calibration_there_is_no_threshold() -> None:
    assert calibrate(np.zeros(MIN_CALIBRATION - 1)) is None
    assert calibrate(np.zeros(MIN_CALIBRATION)) is not None


def test_a_set_has_one_label_both_or_none() -> None:
    decided = prediction_set(0.8, 0.3)
    both = prediction_set(0.5, 0.6)
    empty = prediction_set(0.5, 0.3)
    down = prediction_set(0.1, 0.3)

    assert (decided.answer, decided.direction, decided.size) == (Answer.DECIDED, 1, 1)
    assert (down.answer, down.direction) == (Answer.DECIDED, -1)
    assert (both.answer, both.direction, both.size) == (Answer.BOTH, None, 2)
    assert (empty.answer, empty.direction, empty.size) == (Answer.EMPTY, None, 0)


def test_an_exact_tie_enters_the_set() -> None:
    # 1 - 0.95 is 0.050000000000000044: compared as p >= 1 - q, 0.05 would be left out
    assert prediction_set(0.05, 0.95) == PredictionSet(up=True, down=True)


def test_coverage_counts_the_true_label_in_its_set_and_the_size_of_the_sets() -> None:
    found = coverage([0.9, 0.9, 0.5, 0.1], [1, 0, 1, 0], q_hat=0.4)

    assert found is not None
    assert found.observations == 4
    assert found.covered == pytest.approx(0.5)  # 0.9 up and 0.1 down
    assert found.empty == pytest.approx(0.25)  # 0.5 is neither
    assert found.both == 0.0
    assert found.mean_size == pytest.approx(0.75)
    assert coverage([], [], q_hat=0.4) is None


def test_exchangeable_observations_are_covered_at_the_rate_asked() -> None:
    calibration = _model(2_000, skill=0.15, seed=1)
    later = _model(5_000, skill=0.15, seed=2)

    threshold = calibrate(nonconformity(*calibration), alpha=DEFAULT_ALPHA)
    assert threshold is not None
    found = coverage(*later, threshold.q_hat)

    assert found is not None
    assert found.covered == pytest.approx(1 - DEFAULT_ALPHA, abs=0.02)


def test_the_adaptive_level_follows_a_model_that_stopped_working() -> None:
    scores = nonconformity(*_model(300, skill=0.15, seed=3))
    turned = _model(1_000, skill=-0.1, seed=4)
    threshold = calibrate(scores)
    assert threshold is not None

    fixed = coverage(*turned, threshold.q_hat)
    found = adaptive_coverage(*turned, scores)

    assert fixed is not None
    assert found is not None
    assert 1 - fixed.covered > 0.5
    # Gibbs and Candes: |error - alpha| <= (1 + gamma) / (gamma T), whatever the model does
    assert found.error <= DEFAULT_ALPHA + (1 + DEFAULT_GAMMA) / (DEFAULT_GAMMA * 1_000)
    assert found.error < (1 - fixed.covered) / 2
    assert found.drift < 0
    assert found.levels[0] == DEFAULT_ALPHA
    assert found.observations == 1_000


def test_the_adaptive_level_has_a_ceiling_and_no_floor() -> None:
    scores = np.full(MIN_CALIBRATION, 0.5)
    always_right = adaptive_coverage(np.full(500, 0.2), np.zeros(500), scores, gamma=0.5)
    always_wrong = adaptive_coverage(np.full(500, 0.99), np.zeros(500), scores, gamma=0.5)

    assert always_right is not None
    assert always_wrong is not None
    assert always_right.final_level == pytest.approx(1 - 1e-4)
    assert always_wrong.levels.min() < 0  # below zero the set holds both labels
    assert (always_wrong.levels <= 1 - 1e-4).all()


@pytest.mark.parametrize("gamma", [0.01, 0.1, 0.5])
def test_beyond_the_sample_the_set_holds_both_labels_and_the_error_is_bounded(
    gamma: float,
) -> None:
    scores = np.full(MIN_CALIBRATION, 0.5)  # no calibration score covers a 0.99 that fails
    found = adaptive_coverage(np.full(500, 0.99), np.zeros(500), scores, gamma=gamma)

    assert found is not None
    beyond = found.levels < 1 / (MIN_CALIBRATION + 1)
    assert beyond.any()
    assert (found.sizes[beyond] == 2).all()
    assert found.covered[beyond].all()
    # Gibbs and Candes, whatever the model does
    assert found.error <= DEFAULT_ALPHA + (1 + gamma) / (gamma * 500)


def test_without_observations_or_calibration_there_is_no_adaptive_run() -> None:
    scores = np.zeros(MIN_CALIBRATION)
    assert adaptive_coverage([], [], scores) is None
    assert adaptive_coverage([0.5], [1], scores[:-1]) is None


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: nonconformity([0.5, 0.5], [1]), "one label per probability"),
        (lambda: nonconformity([1.5], [1]), r"in \[0, 1\]"),
        (lambda: nonconformity([0.5], [2]), "1 \\(up\\) or 0 \\(down\\)"),
        (lambda: calibrate([0.1, np.nan]), "finite"),
        (lambda: calibrate([0.1], alpha=1.0), r"error rate must be in \(0, 1\)"),
        (lambda: prediction_set(-0.1, 0.5), r"in \[0, 1\]"),
        (lambda: adaptive_coverage([0.5], [1], np.zeros(30), gamma=0.0), "learning rate"),
    ],
)
def test_what_is_not_an_input_is_refused(call: object, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        call()  # type: ignore[operator]


@given(
    probabilities=st.lists(st.floats(0, 1), min_size=1, max_size=40),
    q_low=st.floats(0, 1),
    q_high=st.floats(0, 1),
)
def test_a_larger_threshold_never_leaves_a_label_out(
    probabilities: list[float], q_low: float, q_high: float
) -> None:
    low, high = sorted((q_low, q_high))
    for p in probabilities:
        small, large = prediction_set(p, low), prediction_set(p, high)
        assert large.up >= small.up
        assert large.down >= small.down


@given(
    scores=st.lists(st.floats(0, 1), min_size=MIN_CALIBRATION, max_size=80),
    alpha=st.floats(0.01, 0.5),
)
def test_a_threshold_is_one_of_the_scores_or_accepts_everything(
    scores: list[float], alpha: float
) -> None:
    found = calibrate(scores, alpha=alpha)

    assert found is not None
    assert found.degenerate or found.q_hat in scores
    assert 0.0 <= found.min_probability <= 1.0
