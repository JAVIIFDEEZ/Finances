"""Parity with CryptoWorld: the same bias detectors and the same verdict (ADR-0054).

``fixtures/parity/cryptoworld_verdict.json`` holds what CryptoWorld's own ``backtest_bias``
and ``backtest_report`` answered (``scripts/record_parity.py`` ran them):

* the look-ahead detector on SYNTHETIC closes, with a causal signal and two that read later
  bars (the next close, a centred average), over three samples;
* the recursive-instability detector on a window average and two recursive ones (an EMA,
  Wilder's), with three warm-ups;
* the score, the verdict, the findings and the components of a SYNTHETIC grid of
  diagnostics, each control measured or not, the thresholds themselves included.

CryptoWorld's findings are Spanish sentences; the recorder translates them into our codes.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.validation import (
    CRYPTOWORLD,
    WalkForwardEfficiency,
    detect_lookahead,
    recursive_drift,
    robustness_verdict,
)

if TYPE_CHECKING:
    from collections.abc import Callable

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "parity" / "cryptoworld_verdict.json"
PARITY: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
CLOSE = pd.Series(PARITY["closes"])

SIGNALS: dict[str, Callable[[pd.Series], pd.Series]] = {
    "above_sma": lambda c: (c > c.rolling(10).mean()).astype(float),
    "next_close": lambda c: (c.shift(-1) > c).astype(float),
    "centred_sma": lambda c: (c > c.rolling(9, center=True).mean()).astype(float),
}
INDICATORS: dict[str, Callable[[pd.Series], pd.Series]] = {
    "sma": lambda c: c.rolling(10).mean(),
    "ema": lambda c: c.ewm(span=10, adjust=False).mean(),
    "wilder": lambda c: c.ewm(alpha=1 / 14, adjust=False).mean(),
}


@pytest.mark.parametrize(
    "case",
    PARITY["lookahead"],
    ids=lambda c: f"{c['signal']}-{c['bars']}-{c['sample']}-{c['seed']}",
)
def test_the_lookahead_detector_is_cryptoworlds(case: dict[str, Any]) -> None:
    close = CLOSE.iloc[: case["bars"]]
    signal = SIGNALS[case["signal"]]

    found = detect_lookahead(
        lambda end: signal(close.iloc[:end]).to_numpy(),
        signal(close).to_numpy(),
        sample=case["sample"],
        warmup=case["warmup"],
        seed=case["seed"],
    )

    assert found.checked == case["checked"]
    assert len(found.leaks) == case["leaks"]
    assert list(found.leaks[:10]) == case["leaking_indices"]
    assert found.leaky is case["is_leaky"]
    assert found.leak_ratio == pytest.approx(case["leak_ratio"], abs=0.5e-4 + 1e-12)


@pytest.mark.parametrize(
    "case",
    PARITY["recursive"],
    ids=lambda c: f"{c['indicator']}-{c['warmup']}-{c['window']}",
)
def test_the_recursive_instability_detector_is_cryptoworlds(case: dict[str, Any]) -> None:
    indicator = INDICATORS[case["indicator"]]

    found = recursive_drift(
        lambda offset: indicator(CLOSE.iloc[offset:].reset_index(drop=True)).to_numpy(),
        indicator(CLOSE).to_numpy(),
        offsets=(30, 60, 90, 200),
        window=case["window"],
        warmup=case["warmup"],
    )

    assert [o for o, _ in found.by_offset] == [b["offset"] for b in case["by_offset"]]
    for (_, drift), theirs in zip(found.by_offset, case["by_offset"], strict=True):
        assert drift == pytest.approx(theirs["max_rel_drift"], abs=0.5e-6 + 1e-12)
    assert found.max_drift == pytest.approx(case["max_rel_drift"], abs=0.5e-6 + 1e-12)
    assert found.unstable is case["is_unstable"]


def _walks(diagnostics: dict[str, Any]) -> list[WalkForwardEfficiency]:
    walks = []
    for key in ("walk_forward_rolling", "walk_forward_anchored"):
        run = diagnostics.get(key, {})
        if run.get("efficiency") is not None and run.get("mean_oos_sharpe") is not None:
            walks.append(WalkForwardEfficiency(run["efficiency"], run["mean_oos_sharpe"]))
    return walks


@pytest.mark.parametrize("case", PARITY["verdicts"], ids=lambda c: f"{c['verdict']}-{c['score']}")
def test_the_verdict_is_cryptoworlds(case: dict[str, Any]) -> None:
    diagnostics = case["diagnostics"]
    profit = diagnostics.get("monte_carlo", {}).get("prob_profit_pct")

    found = robustness_verdict(
        pbo=diagnostics.get("pbo", {}).get("pbo"),
        dsr=diagnostics.get("deflated_sharpe", {}).get("dsr"),
        walk_forward=_walks(diagnostics),
        profit_share=None if profit is None else profit / 100,
        p_value=diagnostics.get("permutation", {}).get("p_value"),
        leaky=diagnostics.get("lookahead", {}).get("is_leaky"),
        unstable=diagnostics.get("recursive_instability", {}).get("is_unstable"),
        policy=CRYPTOWORLD,  # the parity is with CryptoWorld's weights, not the calibrated ones
    )

    assert (found.score, str(found.verdict)) == (case["score"], case["verdict"])
    assert [str(f) for f in found.weaknesses] == case["weaknesses"]
    assert [str(f) for f in found.strengths] == case["strengths"]
    assert {str(c): round(v * 100) for c, v in found.components.items()} == case["components"]


def test_every_finding_and_verdict_is_checked() -> None:
    findings = {f for c in PARITY["verdicts"] for f in c["weaknesses"] + c["strengths"]}
    verdicts = {c["verdict"] for c in PARITY["verdicts"]}

    assert len(findings) == 11
    assert verdicts == {"robust", "fragile", "overfit"}
    assert np.isfinite(CLOSE).all()
