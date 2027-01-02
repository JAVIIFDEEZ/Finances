"""Parity with CryptoWorld: the same conformal threshold, sets and coverage.

``fixtures/parity/cryptoworld_conformal.json`` holds what CryptoWorld's own ``conformal`` gave
(``scripts/record_parity.py`` ran it) on SYNTHETIC probabilities and outcomes, recorded with
them:

* a model with some skill, calibrated at three error rates;
* one with quantized probabilities, whose threshold lands on an exact tie;
* a skilled one, whose threshold is below one half: the middle probabilities get empty sets;
* one whose skill turns after the calibration: its coverage collapses and the adaptive level
  absorbs it;
* a calibration too small for the rate asked (every set holds both labels) and one too short
  to calibrate at all.

Each gives the same scores, threshold, sets, coverage and adaptive run, within the rounding
CryptoWorld publishes (six decimals; two for a percentage). CryptoWorld computes its sets and
coverage with its rounded threshold, so they are compared with the same one.

One difference is on purpose (ADR-0067): when the adaptive level asks for a quantile beyond
the sample (below ``1 / (n + 1)``), the set holds both labels here, as the threshold of a
calibration does; CryptoWorld takes the largest calibration score. It happens in two cases,
the one whose skill turns and the calibration too small for its rate, and there the error is
lower here and the sets larger. Everywhere else the run is the same.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from investinglab.analytics.conformal import (
    DEFAULT_ALPHA,
    DEFAULT_GAMMA,
    MIN_CALIBRATION,
    Answer,
    adaptive_coverage,
    calibrate,
    coverage,
    nonconformity,
    prediction_set,
)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "parity" / "cryptoworld_conformal.json"
PARITY: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
CASES: list[dict[str, Any]] = PARITY["cases"]
IDS = [f"{i}-alpha{c['alpha']}-n{len(c['scores'])}" for i, c in enumerate(CASES)]
CALIBRATED = [c for c in CASES if c["sets"] is not None]
CALIBRATED_IDS = [i for i, c in zip(IDS, CASES, strict=True) if c["sets"] is not None]
ROUNDED = 5e-7 + 1e-12
"""CryptoWorld rounds a threshold to six decimals."""
PERCENT = 5e-3 + 1e-9
"""And a percentage to two."""
ANSWERS = {"DECIDIDO": Answer.DECIDED, "AMBOS": Answer.BOTH, "VACIO": Answer.EMPTY}


def _observed(case: dict[str, Any], stretch: str) -> tuple[np.ndarray, np.ndarray]:
    found = case[stretch]
    return np.array(found["probabilities"]), np.array(found["labels"])


def test_the_defaults_are_cryptoworlds() -> None:
    assert PARITY["defaults"] == {
        "alpha": DEFAULT_ALPHA,
        "gamma": DEFAULT_GAMMA,
        "min_calibration": MIN_CALIBRATION,
    }


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_the_same_nonconformity_and_threshold(case: dict[str, Any]) -> None:
    scores = nonconformity(*_observed(case, "calibration"))
    assert np.allclose(scores, case["scores"], rtol=0.0, atol=1e-15)

    found = calibrate(scores, alpha=case["alpha"])
    expected = case["threshold"]
    if not expected["available"]:
        assert found is None
        return
    assert found is not None
    assert found.calibration == expected["n_calibration"]
    assert found.degenerate is expected["degenerate"]
    assert found.q_hat == pytest.approx(expected["q_hat"], abs=ROUNDED)
    assert found.min_probability == pytest.approx(expected["min_proba"], abs=ROUNDED)


@pytest.mark.parametrize("case", CALIBRATED, ids=CALIBRATED_IDS)
def test_the_same_set_for_every_probability(case: dict[str, Any]) -> None:
    q_hat = case["threshold"]["q_hat"]
    for probability, expected in zip(case["set_probabilities"], case["sets"], strict=True):
        found = prediction_set(probability, q_hat)
        assert found.up is ("ALCISTA" in expected["set"]), probability
        assert found.down is ("BAJISTA" in expected["set"]), probability
        assert found.answer is ANSWERS[expected["status"]], probability


@pytest.mark.parametrize("case", CALIBRATED, ids=CALIBRATED_IDS)
def test_the_same_coverage_after_the_calibration(case: dict[str, Any]) -> None:
    found = coverage(*_observed(case, "later"), case["threshold"]["q_hat"])
    expected = case["coverage"]

    assert found is not None
    assert found.observations == expected["n"]
    assert 100 * found.covered == pytest.approx(expected["covered_pct"], abs=PERCENT)
    assert 100 * found.both == pytest.approx(expected["both_labels_pct"], abs=PERCENT)
    assert 100 * found.empty == pytest.approx(expected["empty_pct"], abs=PERCENT)
    assert found.mean_size == pytest.approx(expected["avg_set_size"], abs=5e-4 + 1e-9)


def _beyond_the_sample(case: dict[str, Any]) -> bool:
    found = adaptive_coverage(*_observed(case, "later"), case["scores"], alpha=case["alpha"])
    return found is not None and bool((found.levels < 1 / (len(case["scores"]) + 1)).any())


SAME = [c for c in CASES if not _beyond_the_sample(c)]
BEYOND = [c for c in CASES if _beyond_the_sample(c)]


@pytest.mark.parametrize(
    "case", SAME, ids=[i for i, c in zip(IDS, CASES, strict=True) if c in SAME]
)
def test_the_same_adaptive_run(case: dict[str, Any]) -> None:
    found = adaptive_coverage(*_observed(case, "later"), case["scores"], alpha=case["alpha"])
    expected = case["adaptive"]
    if not expected["available"]:
        assert found is None
        return
    assert found is not None
    assert found.observations == expected["n"]
    assert 100 * found.error == pytest.approx(expected["empirical_error_pct"], abs=PERCENT)
    assert found.mean_size == pytest.approx(expected["avg_set_size"], abs=5e-4 + 1e-9)
    assert found.final_level == pytest.approx(expected["alpha_final"], abs=5e-5 + 1e-9)
    assert found.drift == pytest.approx(expected["alpha_drift"], abs=5e-5 + 1e-9)


@pytest.mark.parametrize(
    "case", BEYOND, ids=[i for i, c in zip(IDS, CASES, strict=True) if c in BEYOND]
)
def test_beyond_the_sample_both_labels_are_kept(case: dict[str, Any]) -> None:
    found = adaptive_coverage(*_observed(case, "later"), case["scores"], alpha=case["alpha"])
    expected = case["adaptive"]

    assert found is not None
    assert found.observations == expected["n"]
    assert 100 * found.error <= expected["empirical_error_pct"] + PERCENT
    assert found.mean_size > expected["avg_set_size"]
    beyond = found.levels < 1 / (len(case["scores"]) + 1)
    assert (found.sizes[beyond] == 2).all()
    assert found.covered[beyond].all()


def test_only_the_turned_and_the_tiny_calibration_go_beyond_the_sample() -> None:
    assert len(BEYOND) == 2
    assert {c["alpha"] for c in BEYOND} == {0.1, 0.01}


def test_every_answer_and_the_exact_tie_are_covered() -> None:
    answers = {s["status"] for c in CASES if c["sets"] for s in c["sets"]}
    assert answers == set(ANSWERS)
    tie = next(c for c in CASES if c["threshold"].get("q_hat") == 0.5)
    assert prediction_set(0.5, 0.5).answer is Answer.BOTH
    assert 0.5 in tie["calibration"]["probabilities"]


def test_when_the_skill_turns_the_adaptive_level_absorbs_it() -> None:
    turned = next(c for c in CASES if c["adaptive"].get("alpha_drift", 0) < -0.05)
    fixed = coverage(*_observed(turned, "later"), turned["threshold"]["q_hat"])
    adaptive = adaptive_coverage(*_observed(turned, "later"), turned["scores"])

    assert fixed is not None
    assert adaptive is not None
    assert fixed.covered < 0.5
    assert adaptive.error < 2 * DEFAULT_ALPHA
    assert adaptive.mean_size > fixed.mean_size  # by widening its sets
