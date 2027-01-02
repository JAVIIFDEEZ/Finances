"""Parity with CryptoWorld: the same groups of features and what the model owes each.

``fixtures/parity/cryptoworld_importance.json`` holds what CryptoWorld's own
``feature_importance`` gave (``scripts/record_parity.py`` ran it) on SYNTHETIC features,
recorded with them: a signal with a near copy and a loose one, a second signal and its
inverse, a third, noise with gaps and a constant. The model is a fixed linear rule, recorded
too, so that no library's model decides the result. Four stretches, two thresholds.

The correlations, the groups and the drops of each stretch are the same; so are the mean, the
standard error, the p-value and the significance of each group, within the five decimals
CryptoWorld publishes. Two differences are on purpose (ADR-0068):

* A column that correlates with two groups formed before it (two uncorrelated columns and
  their sum, recorded too) joins the first one in CryptoWorld, which leaves it split from the
  second although they correlate above the threshold; put between them, the same column joins
  all three. Here the three are one group in either order.
* A group whose drop cannot be tested (one stretch, or stretches that agree exactly) has no
  p-value here; CryptoWorld gives it a 1. Neither is significant.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from investinglab.analytics.importance import (
    CLUSTER_THRESHOLD,
    DEFAULT_FDR,
    DEFAULT_PERMUTATIONS,
    ClusterImportance,
    absolute_correlations,
    cluster_columns,
    cluster_importance,
    permutation_drops,
)

FIXTURE = (
    Path(__file__).resolve().parents[1] / "fixtures" / "parity" / "cryptoworld_importance.json"
)
PARITY: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
ROWS = np.array([[np.nan if v is None else v for v in row] for row in PARITY["rows"]])
TARGETS = np.array(PARITY["targets"])
FOLDS = [np.array(fold) for fold in PARITY["folds"]]
NAMES: list[str] = PARITY["names"]
CASES: list[dict[str, Any]] = PARITY["cases"]
IDS = [f"threshold-{case['threshold']}" for case in CASES]
ROUNDED = 5e-6 + 1e-12
"""CryptoWorld rounds an importance, its error and its p-value to five decimals."""


class Rule:
    """The recorded model: up when the weighted sum of the features (gaps as zero) is positive."""

    def __init__(self) -> None:
        self.weights = np.array(PARITY["weights"])

    def predict(self, rows: np.ndarray, /) -> np.ndarray:
        found: np.ndarray = (np.nan_to_num(rows) @ self.weights > 0).astype(int)
        return found


def _drops(clusters: tuple[tuple[int, ...], ...]) -> np.ndarray:
    return np.array(
        [
            permutation_drops(
                Rule(), ROWS[fold], TARGETS[fold], clusters, rng=np.random.default_rng(42)
            )
            for fold in FOLDS
        ]
    )


def _same(found: ClusterImportance, expected: dict[str, Any]) -> None:
    assert found.name == expected["feature"]
    assert list(found.columns) == expected["columns"]
    assert found.importance == pytest.approx(expected["importance"], abs=ROUNDED)
    if expected["std_error"] is None:
        assert found.std_error is None
    else:
        assert found.std_error == pytest.approx(expected["std_error"], abs=ROUNDED)


def test_the_defaults_are_cryptoworlds() -> None:
    assert PARITY["defaults"] == {
        "threshold": CLUSTER_THRESHOLD,
        "permutations": DEFAULT_PERMUTATIONS,
        "fdr": DEFAULT_FDR,
    }


def test_the_same_correlations_on_the_rows_each_pair_knows() -> None:
    assert np.isnan(ROWS).any()
    assert np.allclose(absolute_correlations(ROWS), PARITY["correlations"], rtol=0, atol=1e-12)
    assert cluster_columns(ROWS[:, :1]) == tuple(map(tuple, PARITY["single_column"]))


@pytest.mark.parametrize("bridge", PARITY["bridges"], ids=lambda bridge: str(bridge["order"]))
def test_a_column_that_links_two_groups_joins_them_in_any_order(bridge: dict[str, Any]) -> None:
    rows = np.array(PARITY["bridge_rows"])[:, bridge["order"]]
    linked = absolute_correlations(rows) >= CLUSTER_THRESHOLD
    theirs = [set(group) for group in bridge["clusters"]]

    assert cluster_columns(rows) == ((0, 1, 2),)
    split = [
        (i, j)
        for i, j in zip(*np.nonzero(np.triu(linked, 1)), strict=True)
        if not any({int(i), int(j)} <= group for group in theirs)
    ]
    assert split == ([] if bridge["order"] == [0, 2, 1] else [(1, 2)])


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_the_same_groups_and_drops(case: dict[str, Any]) -> None:
    clusters = cluster_columns(ROWS, threshold=case["threshold"])

    assert clusters == tuple(tuple(group) for group in case["clusters"])
    assert np.allclose(_drops(clusters), case["drops"], rtol=0, atol=1e-12)


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_the_same_importance_and_significance(case: dict[str, Any]) -> None:
    found = cluster_importance(NAMES, case["clusters"], case["drops"])

    assert len(found) == len(case["importance"])
    for row, expected in zip(found, case["importance"], strict=True):
        _same(row, expected)
        assert row.significant is expected["significant"]
        if expected["std_error"]:
            assert row.p_value == pytest.approx(expected["p_value"], abs=ROUNDED)
        else:  # agreeing stretches: untestable here, a 1 there
            assert row.p_value is None
            assert expected["p_value"] == 1.0
    assert any(row.significant for row in found)


@pytest.mark.parametrize("case", CASES, ids=IDS)
@pytest.mark.parametrize("stretches", ["one_stretch", "same_stretches"])
def test_what_cannot_be_tested_has_no_p_value(case: dict[str, Any], stretches: str) -> None:
    drops = case["drops"][:1] if stretches == "one_stretch" else [case["drops"][0]] * 2

    found = cluster_importance(NAMES, case["clusters"], drops)

    for row, expected in zip(found, case[stretches], strict=True):
        _same(row, expected)
        assert row.p_value is None
        assert expected["p_value"] == 1.0
        assert not row.significant
        assert not expected["significant"]
