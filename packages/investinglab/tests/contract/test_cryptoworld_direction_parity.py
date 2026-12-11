"""Parity with CryptoWorld: the same direction model around the same answers.

``fixtures/parity/cryptoworld_direction.json`` holds what CryptoWorld's own
``predict_price_direction`` gave (``scripts/record_parity.py`` ran it, with its pinned
scikit-learn 1.5.1) on the daily and the hourly Binance cassettes, five bars ahead and one:
its features, what its ensemble answered on each test stretch and after the last bar, the
drops of its importance, what its forest answered for the local drivers, and its result.

* **The features**: the same (ADX has no value while it warms up here; ``ta`` gives it zero
  there, and no row reaches that far back).
* **The stretches**: the same purged and embargoed splits of the same rows, with the same
  leakage report.
* **The judgement**, from its ensemble's answers: the same hit rate, baseline, edge and its
  interval, AUC, precision, recall and F1, Platt's calibration, nested Brier score,
  conformal threshold and coverage, and verdict.
* **The importance** from its drops, and **the drivers** from its forest's answers.

Where they differ, it is on purpose (ADR-0069), and the test says which:

* **The trees.** scikit-learn 1.9 changed how weights enter a forest's bootstrap, so the
  judgement is checked on its answers, not on ours.
* **No invented outcome.** Its last ``horizon`` rows have no future close; it labels them
  "down" and trains on them. Here they are left out.
* **The conformal set** reads the ensemble's own probability, the one the threshold was
  calibrated on; it applies the threshold to Platt's.
* **An edge must also beat persistence**, by McNemar on the same rows.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.conformal import prediction_set
from investinglab.analytics.direction import (
    Call,
    DecisionRule,
    Verdict,
    assess,
    decide,
    direction_dataset,
    direction_features,
    drivers,
    fit_direction,
)
from investinglab.analytics.importance import cluster_columns, cluster_importance
from investinglab.analytics.validation.purging import leakage_report, purged_splits
from support.cassettes import load_cassette

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "parity" / "cryptoworld_direction.json"
PARITY: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
SERIES: list[dict[str, Any]] = PARITY["series"]
FOUR = 5e-5 + 1e-12
"""CryptoWorld rounds its figures to four decimals."""
FIVE = 5e-6 + 1e-12
"""And its importance to five."""
SIX = 5e-7 + 1e-12
"""And its conformal threshold to six."""


def _bars(name: str) -> pd.DataFrame:
    rows = {
        int(row[0]): row for exchange in load_cassette(name).exchanges for row in exchange.payload
    }
    times = sorted(rows)
    return pd.DataFrame(
        {
            field: [float(rows[t][column]) for t in times]
            for field, column in (("high", 2), ("low", 3), ("close", 4), ("volume", 5))
        }
    )


BARS = {series["candles"]: _bars(series["candles"]) for series in SERIES}
THEIR_FEATURES = {
    series["candles"]: pd.DataFrame(series["features"], dtype=float) for series in SERIES
}
CASES = [(s["candles"], case) for s in SERIES for case in s["cases"]]
IDS = [f"{name.split('_')[2]}-h{case['horizon']}" for name, case in CASES]


def _theirs(name: str, horizon: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Its rows: every bar with its features known, and the outcome it gives each."""
    table = THEIR_FEATURES[name].to_numpy(dtype=float)
    positions = np.flatnonzero(np.isfinite(table).all(axis=1))
    close = BARS[name]["close"].to_numpy()
    future = np.full(close.size, np.nan)
    future[:-horizon] = close[horizon:]
    with np.errstate(invalid="ignore"):
        outcome = (future > close).astype(int)  # no future close: false, "down"
    return table[positions], outcome[positions], positions


def _judged(name: str, case: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    """The outcomes of the rows its ensemble answered, and its answers."""
    _, outcome, _ = _theirs(name, case["horizon"])
    n_splits = case["result"]["n_splits"]
    tested = [
        split.test
        for split in purged_splits(outcome.size, n_splits, horizon=case["horizon"])
        if np.unique(outcome[split.train]).size == 2
    ]
    assert [len(test) for test in tested] == [len(p) for p in case["test_probabilities"]]
    return outcome[np.concatenate(tested)], np.concatenate(case["test_probabilities"])


def test_the_same_features_once_adx_has_warmed_up() -> None:
    for series in SERIES:
        bars = BARS[series["candles"]]
        ours = direction_features(bars["close"], bars["high"], bars["low"], bars["volume"])
        theirs = THEIR_FEATURES[series["candles"]]

        assert list(ours.columns) == list(theirs.columns)
        warm = ours["adx"].notna().to_numpy()
        assert (theirs["adx"].to_numpy()[~warm] == 0.0).all()  # ta's zeros
        assert ours.notna().all(axis=1).to_numpy().argmax() == 49
        assert np.allclose(ours[warm], theirs[warm], rtol=1e-12, atol=1e-12, equal_nan=True)


@pytest.mark.parametrize(("name", "case"), CASES, ids=IDS)
def test_the_same_rows_but_the_last_ones_whose_outcome_is_unknown(
    name: str, case: dict[str, Any]
) -> None:
    bars = BARS[name]
    horizon = case["horizon"]
    _, outcome, positions = _theirs(name, horizon)
    ours = direction_dataset(
        direction_features(bars["close"], bars["high"], bars["low"], bars["volume"]),
        bars["close"],
        horizon=horizon,
    )

    assert positions.size == case["result"]["n_train"]
    assert ours.positions.tolist() == positions[:-horizon].tolist()
    assert ours.targets.tolist() == outcome[:-horizon].tolist()
    assert positions[-1] == len(bars) - 1  # it trains on the last bar
    assert (outcome[-horizon:] == 0).all()  # whose future it does not know: "down"


@pytest.mark.parametrize(("name", "case"), CASES, ids=IDS)
def test_the_same_stretches_and_leakage(name: str, case: dict[str, Any]) -> None:
    n = case["result"]["n_train"]
    report = leakage_report(n, case["result"]["n_splits"], horizon=case["horizon"])
    theirs = case["result"]["purged_cv"]

    assert case["result"]["n_splits"] == max(3, min(6, n // 40))
    assert (report.splits, report.usable, report.horizon) == (
        theirs["n_splits_requested"],
        theirs["n_splits_usable"],
        theirs["horizon"],
    )
    assert (report.embargo_bars, report.gap, report.removed) == (
        theirs["embargo_bars"],
        theirs["gap_bars"],
        theirs["train_samples_removed"],
    )
    truth, answers = _judged(name, case)
    assert truth.size == answers.size == case["result"]["n_oos"]


@pytest.mark.parametrize(("name", "case"), CASES, ids=IDS)
def test_the_same_judgement_from_its_answers(name: str, case: dict[str, Any]) -> None:
    truth, answers = _judged(name, case)
    found = assess(truth, answers)
    theirs = case["result"]

    assert found.accuracy == pytest.approx(theirs["oos_accuracy"], abs=FOUR)
    assert found.baseline == pytest.approx(theirs["baseline_accuracy"], abs=FOUR)
    assert found.up_rate == pytest.approx(theirs["up_rate"], abs=FOUR)
    assert found.edge.edge == pytest.approx(theirs["edge"], abs=2 * FOUR)
    assert found.edge.edge_low == pytest.approx(theirs["edge_ci_low"], abs=2 * FOUR)
    assert found.edge.edge_high == pytest.approx(theirs["edge_ci_high"], abs=2 * FOUR)
    assert found.edge.significant is theirs["edge_significant"]
    assert found.auc == pytest.approx(theirs["auc"], abs=FOUR)
    assert found.precision_up == pytest.approx(theirs["precision_up"], abs=FOUR)
    assert found.recall_up == pytest.approx(theirs["recall_up"], abs=FOUR)
    assert found.f1_up == pytest.approx(theirs["f1_up"], abs=FOUR)
    assert found.brier == pytest.approx(theirs["brier_score"], abs=FOUR)
    assert found.brier_nested is theirs["brier_nested"]
    assert found.platt is not None
    assert theirs["calibrated"]
    assert float(found.platt(case["last_probability"])) == pytest.approx(
        theirs["prob_up"], abs=FOUR
    )
    assert found.verdict.name == theirs["verdict"]  # no EDGE there to need persistence


@pytest.mark.parametrize(("name", "case"), CASES, ids=IDS)
def test_the_same_conformal_threshold_and_coverage(name: str, case: dict[str, Any]) -> None:
    truth, answers = _judged(name, case)
    found = assess(truth, answers)
    theirs = case["result"]["conformal"]

    assert theirs["available"]
    assert found.threshold is not None
    assert found.threshold.q_hat == pytest.approx(theirs["q_hat"], abs=SIX)
    assert found.threshold.min_probability == pytest.approx(theirs["min_proba"], abs=SIX)
    assert found.threshold.calibration == theirs["n_calibration"]
    assert found.holdout is not None
    held = theirs["holdout_coverage"]
    assert found.holdout.observations == held["n"]
    assert 100 * found.holdout.covered == pytest.approx(held["covered_pct"], abs=0.005)
    assert 100 * found.holdout.both == pytest.approx(held["both_labels_pct"], abs=0.005)
    assert 100 * found.holdout.empty == pytest.approx(held["empty_pct"], abs=0.005)
    assert found.holdout.mean_size == pytest.approx(held["avg_set_size"], abs=0.005)


@pytest.mark.parametrize(("name", "case"), CASES, ids=IDS)
def test_the_set_reads_the_probability_its_threshold_was_calibrated_on(
    name: str, case: dict[str, Any]
) -> None:
    truth, answers = _judged(name, case)
    found = assess(truth, answers)
    theirs = case["result"]["conformal"]["prediction_set"]
    assert found.threshold is not None
    assert found.platt is not None
    calibrated = float(found.platt(case["last_probability"]))

    rule, call, chosen = decide(case["last_probability"], found.threshold)

    there = prediction_set(calibrated, found.threshold.q_hat)  # its rule: Platt's probability
    assert there.size == len(theirs["set"])
    assert (theirs["label"], theirs["status"]) == ("NEUTRAL", "AMBOS")
    assert rule is DecisionRule.CONFORMAL
    assert chosen is not None
    assert call is (Call.BOTH if chosen.size == 2 else Call.UP if chosen.up else Call.DOWN)


@pytest.mark.parametrize(("name", "case"), CASES, ids=IDS)
def test_the_same_importance_from_its_drops(name: str, case: dict[str, Any]) -> None:
    rows, _, _ = _theirs(name, case["horizon"])
    names = tuple(THEIR_FEATURES[name].columns)
    clusters = cluster_columns(rows)

    found = cluster_importance(names, clusters, case["drops"])[:8]
    theirs = case["result"]["features_importance"]

    assert len(found) == len(theirs)
    for row, expected in zip(found, theirs, strict=True):
        assert row.name == expected["feature"]
        assert list(row.columns) == expected["columns"]
        assert row.importance == pytest.approx(expected["importance"], abs=FIVE)
        assert row.std_error == pytest.approx(expected["std_error"], abs=FIVE)
        if expected["std_error"]:
            assert row.p_value == pytest.approx(expected["p_value"], abs=FIVE)
        else:
            assert row.p_value is None
        assert row.significant is expected["significant"]


class _Replay:
    """Its forest, as it answered: the last bar, then the bar with each feature at its median."""

    def __init__(self, answers: list[list[float]]) -> None:
        self.answers = iter(answers)

    def predict_proba(self, rows: np.ndarray) -> np.ndarray:
        up = np.array(next(self.answers))
        assert up.size == len(rows)
        return np.column_stack([1 - up, up])


@pytest.mark.parametrize(("name", "case"), CASES, ids=IDS)
def test_the_same_drivers_from_its_forest(name: str, case: dict[str, Any]) -> None:
    rows, _, _ = _theirs(name, case["horizon"])
    names = tuple(THEIR_FEATURES[name].columns)

    found = drivers(_Replay(case["forest"]), rows, rows[-1], names)
    theirs = case["result"]["drivers"]

    assert len(found) == len(theirs) == 6
    for driver, expected in zip(found, theirs, strict=True):
        assert driver.contribution == pytest.approx(expected["contribution"], abs=FOUR)
    assert {d.feature for d in found} == {d["feature"] for d in theirs}


@pytest.mark.parametrize(("name", "case"), CASES, ids=IDS)
def test_our_own_model_on_the_same_bars(name: str, case: dict[str, Any]) -> None:
    bars = BARS[name]

    found = fit_direction(
        bars["close"], bars["high"], bars["low"], bars["volume"], horizon=case["horizon"]
    )

    assert found.refusal is None
    assert found.rows == case["result"]["n_train"] - case["horizon"]
    assert found.assessment is not None
    assert found.walk is not None
    assert found.assessment.observations == found.walk.positions.size
    assert found.assessment.persistence is not None
    assert found.assessment.verdict is not Verdict.EDGE  # no edge there either
    assert found.call is not None
    assert found.rule is DecisionRule.CONFORMAL
