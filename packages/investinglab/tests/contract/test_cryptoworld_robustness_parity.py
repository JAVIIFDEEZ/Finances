"""Parity with CryptoWorld: the same robustness of a selection (ADR-0053).

``fixtures/parity/cryptoworld_robustness.json`` holds what CryptoWorld's own
``backtest_robustness`` answered (``scripts/record_parity.py`` ran it):

* the expected maximum Sharpe ratio and its curve against the number of trials;
* the effective number of trials of a SYNTHETIC family with clusters and a constant trial;
* the deflated Sharpe ratio of a SYNTHETIC search, with and without a declared count;
* PBO by CSCV on SYNTHETIC families without edge and with one real edge;
* combinatorial paths over blocks of the recorded daily Binance cassette's returns;
* the bootstrap of SYNTHETIC trade results.

CryptoWorld rounds what it reports; each figure must agree within its rounding.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest

from investinglab.analytics.validation import (
    bootstrap_trades,
    combinatorial_paths,
    deflated_sharpe_ratio,
    effective_trials,
    expected_max_sharpe,
    expected_max_sharpe_curve,
    probability_of_backtest_overfitting,
)

FIXTURE = (
    Path(__file__).resolve().parents[1] / "fixtures" / "parity" / "cryptoworld_robustness.json"
)
PARITY: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))


def _rounded(digits: int) -> float:
    return 0.5 * 10.0**-digits + 1e-12


@pytest.mark.parametrize(
    "case", PARITY["expected_max_sharpe"], ids=lambda c: f"{c['variance']:g}-{c['trials']}"
)
def test_the_expected_maximum_sharpe_is_cryptoworlds(case: dict[str, Any]) -> None:
    found = expected_max_sharpe(case["variance"], case["trials"])

    assert found == pytest.approx(case["value"], rel=1e-12, abs=1e-15)


@pytest.mark.parametrize("case", PARITY["curves"], ids=lambda c: f"{c['variance']:g}-{c['trials']}")
def test_its_curve_is_cryptoworlds(case: dict[str, Any]) -> None:
    curve = expected_max_sharpe_curve(case["variance"], case["trials"])

    assert [n for n, _ in curve] == [p["trials"] for p in case["curve"]]
    for (_, value), point in zip(curve, case["curve"], strict=True):
        assert value == pytest.approx(point["expected_max_sharpe"], abs=_rounded(4))


@pytest.mark.parametrize(
    "case", PARITY["effective_trials"]["cases"], ids=lambda c: f"threshold-{c['threshold']:g}"
)
def test_the_effective_number_of_trials_is_cryptoworlds(case: dict[str, Any]) -> None:
    found = effective_trials(PARITY["effective_trials"]["trials"], threshold=case["threshold"])

    assert (found.trials, found.effective) == (case["n_trials"], case["effective_trials"])
    assert found.clustered == case["clustered"]


@pytest.mark.parametrize(
    "case", PARITY["deflated"]["cases"], ids=lambda c: f"trial-{c['selected']}-of-{c['trials']}"
)
def test_the_deflated_sharpe_ratio_is_cryptoworlds(case: dict[str, Any]) -> None:
    trials = PARITY["deflated"]["trials"]

    # CryptoWorld's comment counts a trial that never traded in N, but without a declared
    # count its code takes N from the trials that did. Ours does what the comment says:
    # given the trials that traded, it counts what CryptoWorld counted.
    traded = [t for t in trials if max(t) != min(t)]
    given = trials if case["trials"] else traded
    found = deflated_sharpe_ratio(trials[case["selected"]], given, trials=case["trials"])

    assert found is not None
    assert found.dsr == pytest.approx(case["dsr"], abs=_rounded(4))
    assert found.sharpe == pytest.approx(case["sr_per_period"], abs=_rounded(4))
    assert found.threshold == pytest.approx(case["sr0_threshold"], abs=_rounded(4))
    assert found.variance == pytest.approx(case["trial_sr_variance"], abs=_rounded(6))
    assert (found.trials, found.sampled) == (case["n_trials"], case["n_trials_sampled"])


def test_a_trial_that_never_traded_counts_in_the_search() -> None:
    trials = PARITY["deflated"]["trials"]
    sampled = PARITY["deflated"]["cases"][0]["n_trials_sampled"]

    found = deflated_sharpe_ratio(trials[30], trials)

    assert found is not None
    assert (found.trials, found.sampled) == (len(trials), sampled)
    assert len(trials) > sampled  # the family has one that never traded


@pytest.mark.parametrize(
    "case", PARITY["overfitting"]["cases"], ids=lambda c: f"{c['name']}-{c['partitions']}"
)
def test_the_probability_of_backtest_overfitting_is_cryptoworlds(case: dict[str, Any]) -> None:
    matrix = PARITY["overfitting"]["matrices"][case["name"]]

    found = probability_of_backtest_overfitting(matrix, partitions=case["partitions"])

    assert found is not None
    assert found.pbo == pytest.approx(case["pbo"], abs=_rounded(4))
    assert found.partitions == case["n_partitions"]
    assert found.combinations == case["n_combinations"]
    assert found.configurations == case["n_configs"]


@pytest.mark.parametrize(
    "case", PARITY["paths"]["cases"], ids=lambda c: f"k{c['k']}-max{c['max_paths']}"
)
def test_combinatorial_paths_are_cryptoworlds(case: dict[str, Any]) -> None:
    blocks = PARITY["paths"]["blocks"]

    found = combinatorial_paths(
        blocks, per_path=case["k"], periods_per_year=365.0, max_paths=case["max_paths"]
    )

    assert found is not None
    assert (found.paths, found.blocks, found.undefined) == (case["n_paths"], case["n_blocks"], 0)
    assert sum(found.sharpes) / found.paths == pytest.approx(case["sharpe_mean"], abs=_rounded(4))
    assert found.median == pytest.approx(case["sharpe_median"], abs=_rounded(4))
    for q in (5, 25, 75):
        assert found.percentile(q) == pytest.approx(case[f"sharpe_p{q}"], abs=_rounded(4))
    assert min(found.sharpes) == pytest.approx(case["sharpe_min"], abs=_rounded(4))
    assert max(found.sharpes) == pytest.approx(case["sharpe_max"], abs=_rounded(4))
    assert found.positive_share * 100 == pytest.approx(case["pct_paths_positive"], abs=_rounded(1))


def test_the_bootstrap_of_trades_is_cryptoworlds() -> None:
    case = PARITY["bootstrap"]

    found = bootstrap_trades([p / 100 for p in case["pnls"]], simulations=500, seed=42)

    assert found is not None
    assert found.simulations == case["n_sims"]
    ours = [round(r * 100, 3) for r in found.final_returns]
    assert ours == pytest.approx(case["return_distribution"], abs=2 * _rounded(3))
    for q in (5, 50, 95):
        assert found.return_percentile(q) * 100 == pytest.approx(
            case["return_pct"][f"p{q}"], abs=_rounded(2)
        )
        assert found.drawdown_percentile(q) * 100 == pytest.approx(
            case["max_drawdown_pct"][f"p{q}"], abs=_rounded(2)
        )
    assert found.profit_share * 100 == pytest.approx(case["prob_profit_pct"], abs=_rounded(2))
    assert not math.isnan(found.return_percentile(50))
