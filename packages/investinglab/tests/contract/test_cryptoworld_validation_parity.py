"""Parity with CryptoWorld: the same uncertainty, significance and splits (ADR-0052).

``fixtures/parity/cryptoworld_validation.json`` holds what CryptoWorld's own code answered
(``scripts/record_parity.py`` ran its ``significance`` and ``purged_cv``):

* the Sharpe ratio's standard error, interval, probabilistic Sharpe ratio and minimum track
  record on cuts of the two recorded Binance cassettes and on SYNTHETIC returns (normal,
  negatively skewed, fat-tailed, losing, constant, too short), with two benchmarks;
* Wilson intervals, edge tests, Benjamini-Hochberg families and McNemar pairs (SYNTHETIC);
* purged walk-forward splits with their leakage report.

CryptoWorld rounds what it reports; each figure must agree within its rounding.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest

from investinglab.analytics.validation import (
    benjamini_hochberg,
    edge_test,
    leakage_report,
    mcnemar,
    min_track_record_length,
    probabilistic_sharpe_ratio,
    purged_splits,
    sharpe_confidence_interval,
    sharpe_standard_error,
    wilson_interval,
)

FIXTURE = (
    Path(__file__).resolve().parents[1] / "fixtures" / "parity" / "cryptoworld_validation.json"
)
PARITY: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))


def _rounded(digits: int) -> float:
    """Tolerance of a figure CryptoWorld rounds to ``digits`` decimals."""
    return 0.5 * 10.0**-digits + 1e-12


@pytest.mark.parametrize(
    "case",
    PARITY["sharpe"],
    ids=[f"{c['name']}-{c['ppy']:g}-{c['benchmark']:g}" for c in PARITY["sharpe"]],
)
def test_the_sharpe_ratios_uncertainty_is_cryptoworlds(case: dict[str, Any]) -> None:
    returns, ppy, benchmark = case["returns"], case["ppy"], case["benchmark"]

    error = sharpe_standard_error(returns)
    interval = sharpe_confidence_interval(returns, periods_per_year=ppy)
    psr = probabilistic_sharpe_ratio(returns, periods_per_year=ppy, benchmark=benchmark)
    track = min_track_record_length(returns, periods_per_year=ppy, benchmark=benchmark)

    theirs = case["interval"]
    if case["standard_error"] is None:
        assert math.isnan(error)
        assert interval is None
        assert math.isnan(psr)
        assert theirs["sharpe"] is None
        return
    assert error == pytest.approx(case["standard_error"], rel=1e-12)
    assert interval is not None
    assert interval.point == pytest.approx(theirs["sharpe"], abs=_rounded(3))
    assert interval.low == pytest.approx(theirs["ci_lower"], abs=_rounded(3))
    assert interval.high == pytest.approx(theirs["ci_upper"], abs=_rounded(3))
    assert interval.observations == theirs["observations"]
    assert interval.excludes_zero == theirs["excludes_zero"]
    assert error * math.sqrt(ppy) == pytest.approx(theirs["standard_error"], abs=_rounded(4))
    assert psr == pytest.approx(case["psr"]["psr"], abs=_rounded(4))
    expected = case["psr"]["min_track_record_length"]
    assert track == (math.inf if expected is None else expected)


@pytest.mark.parametrize("case", PARITY["wilson"], ids=lambda c: f"{c['successes']}-of-{c['n']}")
def test_wilson_intervals_are_cryptoworlds(case: dict[str, Any]) -> None:
    interval = wilson_interval(case["successes"], case["n"])

    if case["point"] is None:
        assert interval is None
        return
    assert interval is not None
    assert interval.point == pytest.approx(case["point"], abs=_rounded(4))
    assert interval.low == pytest.approx(case["low"], abs=_rounded(4))
    assert interval.high == pytest.approx(case["high"], abs=_rounded(4))


@pytest.mark.parametrize("case", PARITY["edges"], ids=lambda c: f"{c['correct']}-of-{c['n']}")
def test_edge_tests_are_cryptoworlds(case: dict[str, Any]) -> None:
    test = edge_test(case["correct"], case["n"], baseline=case["baseline"])

    if case["edge"] is None:
        assert test is None
        return
    assert test is not None
    assert test.edge == pytest.approx(case["edge"], abs=_rounded(4))
    assert test.edge_low == pytest.approx(case["edge_low"], abs=2 * _rounded(4))
    assert test.edge_high == pytest.approx(case["edge_high"], abs=2 * _rounded(4))
    assert test.significant == case["significant"]


@pytest.mark.parametrize(
    "case", PARITY["benjamini_hochberg"], ids=lambda c: f"{len(c['p_values'])}"
)
def test_benjamini_hochberg_is_cryptoworlds(case: dict[str, Any]) -> None:
    found = benjamini_hochberg(case["p_values"])

    assert list(found.significant) == [r["significant"] for r in case["results"]]
    assert found.discoveries == case["n_significant"]
    assert found.threshold == pytest.approx(case["threshold"] or 0.0, abs=_rounded(6))


@pytest.mark.parametrize("case", PARITY["mcnemar"], ids=lambda c: f"{c['n']}-rows")
def test_mcnemar_is_cryptoworlds(case: dict[str, Any]) -> None:
    found = mcnemar(case["a"], case["b"])

    assert found is not None
    assert (found.b_only, found.a_only) == (case["b_only"], case["a_only"])
    assert found.p_value == pytest.approx(case["p_value"], abs=_rounded(6))
    assert found.better() == case["better"]
    if "accuracy_delta" in case:
        assert found.accuracy_delta == pytest.approx(case["accuracy_delta"], abs=_rounded(5))


@pytest.mark.parametrize(
    "case", PARITY["purged"], ids=lambda c: f"{c['n']}-{c['splits']}-{c['horizon']}"
)
def test_purged_splits_are_cryptoworlds(case: dict[str, Any]) -> None:
    splits = purged_splits(
        case["n"], case["splits"], horizon=case["horizon"], embargo=case["embargo"]
    )
    report = leakage_report(
        case["n"], case["splits"], horizon=case["horizon"], embargo=case["embargo"]
    )

    assert [
        {"train_end": int(s.train[-1]) + 1, "test": [int(s.test[0]), int(s.test[-1]) + 1]}
        for s in splits
    ] == case["folds"]
    theirs = case["report"]
    assert report.usable == theirs["n_splits_usable"]
    assert report.gap == theirs["gap_bars"]
    assert report.embargo_bars == theirs["embargo_bars"]
    assert report.removed == theirs["train_samples_removed"]
