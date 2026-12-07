"""Parity with CryptoWorld: the score its search ranks strategies by (ADR-0060).

``fixtures/parity/cryptoworld_fitness.json`` holds what CryptoWorld's own
``evaluate_fitness`` gave each of the 67 strategies of the grammar's parity on the daily
Binance cassette, with three and four cuts and its presets' parsimony: the score and every
term it was computed from. Fed those terms, :func:`fitness` must give CryptoWorld's score;
the strategies must have its complexity, and the cuts its trade targets.

The terms themselves are measured here with InvestingLab's walk-forward, whose tests trade
with their indicators warmed on the bars before (ADR-0055), so they are not compared.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from investinglab.analytics.search import StrategySpec
from investinglab.analytics.search.fitness import complexity, fitness, trade_targets

PARITY_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "parity"
PARITY: dict[str, Any] = json.loads(
    (PARITY_DIR / "cryptoworld_fitness.json").read_text(encoding="utf-8")
)
STRATEGIES = [
    StrategySpec.from_dict(case["spec"])
    for case in json.loads((PARITY_DIR / PARITY["strategies"]).read_text(encoding="utf-8"))[
        "strategies"
    ]
]
ROUNDING = 1.5e-4
"""CryptoWorld rounds the Sharpe ratios and the score to four decimals."""


@pytest.mark.parametrize(
    "case",
    PARITY["cases"],
    ids=[f"{case['strategy']:02d}-{case['splits']}-cuts" for case in PARITY["cases"]],
)
def test_the_score_is_cryptoworlds_from_its_terms(case: dict[str, Any]) -> None:
    least, target = trade_targets(case["splits"])

    found = fitness(
        out_of_sample=case["mean_oos_sharpe"],
        in_sample=case["mean_is_sharpe"],
        trades=case["n_trades"],
        turnover=case["turnover"],
        complexity=case["complexity"],
        min_trades=least,
        target_trades=target,
        parsimony=PARITY["parsimony"],
    )

    assert found.value == pytest.approx(case["fitness"], abs=ROUNDING)
    assert found.overfit_gap == pytest.approx(case["overfit_gap"], abs=ROUNDING)
    assert complexity(STRATEGIES[case["strategy"]]) == case["complexity"]


def test_the_trade_targets_are_cryptoworlds() -> None:
    assert {str(s): list(trade_targets(s)) for s in range(1, 7)} == PARITY["targets"]


def test_the_cases_charge_every_term() -> None:
    cases = PARITY["cases"]

    assert {case["splits"] for case in cases} == {3, 4}
    assert any(case["overfit_gap"] > 0 for case in cases)
    assert any(case["turnover"] > 30 for case in cases)
    assert any(case["complexity"] > 3 for case in cases)
    assert any(case["n_trades"] < trade_targets(case["splits"])[0] for case in cases)
    assert any(case["n_trades"] >= trade_targets(case["splits"])[1] for case in cases)
