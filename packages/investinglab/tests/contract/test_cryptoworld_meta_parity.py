"""Parity with CryptoWorld: the same meta-model around the same forest.

``fixtures/parity/cryptoworld_meta.json`` holds what CryptoWorld's own ``meta_model`` and the
features of its ``meta_sizing`` gave (``scripts/record_parity.py`` ran them, with its pinned
scikit-learn 1.5.1) on the daily and the hourly Binance cassettes: the market features, and
a meta-model trained on every bar and on every other bar as entries, with two barriers, with
its forest's probabilities on the trades it did not see.

* **The features**: the same, once the volatility has its window (CryptoWorld fills the
  first bars with a later one; ADR-0065).
* **The training**, fed its own trades: the same trades kept, the same split, the same
  purge, the same first test bar and the same baseline.
* **The evaluation** from its forest's probabilities: the same accuracy, precision, edge and
  share taken, and its own rule for "usable".

Where they differ, it is on purpose (ADR-0066), and the test says which:

* **The trees.** scikit-learn 1.9 changed how weights (the classes' and the trades') enter a
  forest's bootstrap; from the same seed a newer one grows other trees. Without weights the
  forests are the same. So the evaluation is checked on its probabilities, not on ours.
* **Usable means beyond luck** here: on its own probabilities, none of the three models it
  calls usable beats the baseline at 5 % once their overlapping trades are counted by their
  uniqueness (p = 0.72, 0.48 and 0.09: three, four and thirty-three points of precision on
  65, 39 and 7 trades).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.metamodel import (
    MetaEvaluation,
    MetaModelConfig,
    fit_meta_model,
    market_features,
)
from support.cassettes import load_cassette

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "parity" / "cryptoworld_meta.json"
PARITY: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
SERIES: list[dict[str, Any]] = PARITY["series"]
RELATIVE = 1e-12
"""Floating-point noise only."""
CONFIG = MetaModelConfig()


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


def _case_id(item: tuple[str, dict[str, Any]]) -> str:
    name, case = item
    return f"{name.split('_')[2]}-{'-'.join(str(v) for v in case['barriers'])}-{case['stride']}"


def _rows(name: str, case: dict[str, Any]) -> tuple[np.ndarray, ...]:
    """Its trades with every feature known: what its ``_prepare`` keeps."""
    t0 = np.array(case["t0"])
    known = THEIR_FEATURES[name].iloc[t0].notna().all(axis=1).to_numpy()
    return (
        t0[known],
        np.array(case["t1"])[known],
        np.array(case["y"])[known],
        np.array(case["weights"])[known],
    )


def _evaluation(name: str, case: dict[str, Any]) -> MetaEvaluation:
    """The evaluation of its forest, from its probabilities on its test trades."""
    _, _, hits, weights = _rows(name, case)
    split = int(hits.size * (1.0 - CONFIG.test_fraction))
    return MetaEvaluation(
        hits=hits[split:],
        probabilities=np.array(case["probabilities"]),
        weights=weights[split:],
        config=CONFIG,
    )


@pytest.mark.parametrize("name", list(BARS), ids=lambda n: n.split("_")[2])
def test_the_same_market_features(name: str) -> None:
    bars = BARS[name]
    found = market_features(bars["close"], bars["high"], bars["low"], bars["volume"])
    theirs = THEIR_FEATURES[name]
    assert list(found.columns) == list(theirs.columns)
    for column in theirs.columns:
        first = {"vol_20": 21, "vol_regime": 61}.get(column, 0)  # its volatility is filled
        np.testing.assert_allclose(
            found[column].to_numpy()[first:],
            theirs[column].to_numpy()[first:],
            rtol=RELATIVE,
            atol=1e-15,
            err_msg=column,
        )
        assert found[column].iloc[:first].isna().all()


@pytest.mark.parametrize("item", CASES, ids=_case_id)
def test_the_same_trades_split_and_purged_alike(item: tuple[str, dict[str, Any]]) -> None:
    name, case = item
    result = case["result"]
    t0, t1, hits, weights = _rows(name, case)
    model = fit_meta_model(THEIR_FEATURES[name], case["t0"], case["t1"], case["y"], case["weights"])
    assert model.refusal is None
    assert model.events == result["n_events"] == t0.size
    assert model.train == result["n_train"]
    assert model.test_start == result["test_start_bar"]
    assert model.test_entries.size == result["n_test"]
    assert model.evaluation is not None
    assert model.evaluation.baseline == pytest.approx(result["primary_hit_rate"], abs=5e-5)
    # the trees are another scikit-learn's: the same trades, not the same probabilities
    np.testing.assert_array_equal(model.evaluation.hits, hits[-result["n_test"] :])
    np.testing.assert_array_equal(model.evaluation.weights, weights[-result["n_test"] :])
    np.testing.assert_array_equal(model.test_entries, t0[-result["n_test"] :])
    assert t1.size == t0.size


@pytest.mark.parametrize("item", CASES, ids=_case_id)
def test_the_same_evaluation_of_its_forest(item: tuple[str, dict[str, Any]]) -> None:
    name, case = item
    result = case["result"]
    found = _evaluation(name, case)
    assert found.accuracy == pytest.approx(result["accuracy"], abs=5e-5)
    assert found.baseline == pytest.approx(result["primary_hit_rate"], abs=5e-5)
    assert found.taken_share * 100 == pytest.approx(result["signals_taken_pct"], abs=0.05)
    precision = 0.0 if found.precision is None else found.precision  # its zero: None here
    assert precision == pytest.approx(result["meta_precision"], abs=5e-5)
    edge = precision - found.baseline
    assert edge == pytest.approx(result["edge_over_primary"], abs=1e-4)
    their_rule = found.selected >= CONFIG.min_taken and edge >= CONFIG.min_edge
    assert their_rule == result["usable"]
    assert found.usable == (their_rule and (found.p_value or 1.0) <= CONFIG.alpha)


def test_what_it_calls_usable_here_is_within_luck() -> None:
    usable = [item for item in CASES if item[1]["result"]["usable"]]
    assert len(usable) == 3
    for item in usable:
        found = _evaluation(*item)
        assert found.p_value is not None
        assert found.p_value > CONFIG.alpha
        assert not found.usable
