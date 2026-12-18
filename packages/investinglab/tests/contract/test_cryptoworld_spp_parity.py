"""Parity with CryptoWorld: the same System Parameter Permutation, combination by combination.

``fixtures/parity/cryptoworld_spp.json`` holds what CryptoWorld's own
``system_parameter_permutation`` did (``scripts/record_parity.py`` ran it, logging every
backtest it made) on its five classic strategies with a parameter space, on the daily candles,
with its robustness suite's costs (10 bps of commission and 5 of slippage): three grids of
each (its suite's, one subsampled and its function's default cap), the parameters and the
Sharpe ratio of each combination, and its summary.

* **The grid:** the same combinations in the same order, from the ranges it declares, with
  its regular stride through a grid larger than its cap (here the default draws them at
  random: its stride moves the deeper parameters in lockstep).
* **The summary** from its own Sharpe ratios: the same median, quartile, 5th percentile,
  share positive, best and gap, within the rounding it publishes them with.
* **Each combination backtested here**, each classic written in the grammar with its
  parameters as axes (:func:`parameter_axes`, which ties its readings as CryptoWorld's spaces
  do): the same Sharpe ratio.

Where they differ, the difference is one of the platforms' rules, and the test says which:

* **A position open at the end** is closed with its costs here before the last return
  (ADR-0049); CryptoWorld's last return leaves them out. Those combinations are compared by
  whether they traded, not by their Sharpe ratio.
* **A combination that never traded** has no Sharpe ratio here (``None``): it counts and is
  not positive, but it is not a zero in the median, where CryptoWorld counts one. Where none
  of the combinations did either, the whole summary is CryptoWorld's.
"""

from __future__ import annotations

import dataclasses
import json
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from investinglab.analytics.backtest import CostModel
from investinglab.analytics.search import (
    Block,
    Compare,
    Cross,
    Leg,
    Operator,
    StrategySpec,
    Threshold,
)
from investinglab.analytics.validation import (
    GridAxis,
    Subsample,
    parameter_grid,
    parameter_spread,
)
from investinglab.domain.parameter_space import (
    ParameterPermutation,
    SpecAxis,
    parameter_axes,
    parameter_permutation,
)
from support.worlds import bitcoin_daily

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "parity"
PARITY: dict[str, Any] = json.loads((FIXTURES / "cryptoworld_spp.json").read_text("utf-8"))
CASES: list[dict[str, Any]] = PARITY["cases"]
COSTS = CostModel(commission_bps=PARITY["costs"][0], slippage_bps=PARITY["costs"][1])
PRICE = Leg("PRICE")
REGULAR = Subsample.REGULAR
"""CryptoWorld's way to subsample a grid larger than its cap (here the draw is random)."""
CASE_IDS = [f"{c['strategy']}-{c['points']}x{c['max_combos']}" for c in CASES]


def _one(condition: Threshold | Cross | Compare) -> Block:
    return Block((condition,))


def _crossing(a: Leg, b: Leg) -> StrategySpec:
    return StrategySpec(
        entry=_one(Cross(a, b, Operator.CROSS_ABOVE)),
        exit=_one(Cross(a, b, Operator.CROSS_BELOW)),
    )


def _strategy(name: str) -> StrategySpec:
    """CryptoWorld's classic as its ``_generate_signals`` trades it, in the grammar."""
    if name == "rsi_reversal":
        rsi = Leg("RSI", {"window": 14})
        return StrategySpec(
            entry=_one(Threshold(rsi, Operator.LT, 30)),
            exit=_one(Threshold(rsi, Operator.GT, 70)),
        )
    if name == "macd_crossover":
        macd = {"fast": 12, "slow": 26, "signal": 9}
        return _crossing(Leg("MACD_LINE", macd), Leg("MACD_SIGNAL", macd))
    if name == "bollinger_bounce":  # it touches the band: a comparison, not a cross
        bands = {"window": 20, "dev": 2.0}
        return StrategySpec(
            entry=_one(Compare(PRICE, Leg("BB_LOWER", bands), Operator.BELOW)),
            exit=_one(Compare(PRICE, Leg("BB_UPPER", bands), Operator.ABOVE)),
        )
    if name == "sma_crossover":
        return _crossing(Leg("SMA", {"window": 20}), Leg("SMA", {"window": 50}))
    assert name == "ema_trend"
    return _crossing(PRICE, Leg("EMA", {"window": 26}))


def _axis(declared: dict[str, Any]) -> GridAxis:
    integer = declared["type"] == "int"
    return GridAxis(declared["name"], declared["low"], declared["high"], integer)


def _axes(case: dict[str, Any]) -> tuple[SpecAxis, ...]:
    """The strategy's own axes, with the ranges CryptoWorld declares for its parameters."""
    own = parameter_axes(_strategy(case["strategy"]))
    return tuple(
        dataclasses.replace(found, axis=_axis(declared))
        for found, declared in zip(own, case["space"], strict=True)
    )


@cache
def _permutation(position: int) -> ParameterPermutation:
    case = CASES[position]
    found = parameter_permutation(
        bitcoin_daily(),
        _strategy(case["strategy"]),
        costs=COSTS,
        axes=_axes(case),
        points=case["points"],
        max_combos=case["max_combos"],
        subsample=REGULAR,
    )
    assert found is not None
    return found


def _rounded(found: float, recorded: float, decimals: int) -> None:
    assert abs(found - recorded) <= 0.5 * 10**-decimals + 1e-12, (found, recorded)


def test_the_fixture_has_every_classic_and_grid() -> None:
    assert {c["strategy"] for c in CASES} == {
        "rsi_reversal",
        "macd_crossover",
        "bollinger_bounce",
        "sma_crossover",
        "ema_trend",
    }
    assert any(c["result"]["truncated"] for c in CASES)
    assert any(not c["result"]["truncated"] for c in CASES)


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_the_axes_of_a_classic_are_its_parameters(case: dict[str, Any]) -> None:
    axes = _axes(case)
    assert [a.axis.name for a in axes] == [p["name"] for p in case["space"]]
    assert [a.value for a in axes] == [p["default"] for p in case["space"]]


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_the_grid_is_cryptoworlds(case: dict[str, Any]) -> None:
    space = case["space"]
    grid = parameter_grid(
        [_axis(p) for p in space], case["points"], case["max_combos"], subsample=REGULAR
    )
    recorded = [tuple(call["params"][p["name"]] for p in space) for call in case["calls"]]
    assert list(grid.combos) == recorded
    assert len(grid.combos) == case["result"]["n_combos"]
    assert grid.truncated is case["result"]["truncated"]


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_the_summary_of_its_sharpe_ratios(case: dict[str, Any]) -> None:
    result = case["result"]
    spread = parameter_spread([call["sharpe"] for call in case["calls"]])
    assert spread is not None
    _rounded(spread.median, result["median_sharpe"], 3)
    _rounded(spread.p25, result["p25_sharpe"], 3)
    _rounded(spread.p5, result["p5_sharpe"], 3)
    _rounded(spread.positive_share * 100, result["pct_combos_positive"], 1)
    _rounded(spread.best, result["best_sharpe"], 3)
    _rounded(spread.gap, result["optimism_gap"], 3)
    assert spread.optimism is not None
    _rounded(spread.optimism * 100, result["optimism_pct"], 1)
    best = case["calls"][spread.best_index]["params"]
    assert best == result["best_params"]


@pytest.mark.parametrize("position", range(len(CASES)), ids=CASE_IDS)
def test_each_combination_backtested_here(position: int) -> None:
    case = CASES[position]
    found = _permutation(position)
    assert found.refused == 0
    assert len(found.sharpes) == len(case["calls"])
    for sharpe, call in zip(found.sharpes, case["calls"], strict=True):
        if call["trades"] == 0:  # no Sharpe ratio here, a zero there
            assert sharpe is None
        elif not call["end_of_data"]:
            assert sharpe is not None
            assert abs(sharpe - call["sharpe"]) <= 1e-9, (call, sharpe)
        else:  # closed with its costs here: it traded all the same
            assert sharpe is not None


def test_most_combinations_compare_one_by_one() -> None:
    calls = [call for case in CASES for call in case["calls"]]
    compared = [c for c in calls if c["trades"] and not c["end_of_data"]]
    assert len(compared) > len(calls) / 2  # 191 of 324 when recorded


@pytest.mark.parametrize(
    "position",
    [
        i
        for i, case in enumerate(CASES)
        if all(call["trades"] and not call["end_of_data"] for call in case["calls"])
    ],
    ids=lambda i: CASE_IDS[i],
)
def test_where_nothing_differs_the_whole_summary_is_cryptoworlds(position: int) -> None:
    result = CASES[position]["result"]
    spread = _permutation(position).spread
    assert spread is not None
    assert spread.untraded == 0
    _rounded(spread.median, result["median_sharpe"], 3)
    _rounded(spread.p25, result["p25_sharpe"], 3)
    _rounded(spread.p5, result["p5_sharpe"], 3)
    _rounded(spread.positive_share * 100, result["pct_combos_positive"], 1)
    _rounded(spread.best, result["best_sharpe"], 3)
    _rounded(spread.gap, result["optimism_gap"], 3)
