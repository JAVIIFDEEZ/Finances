"""Parity with CryptoWorld: the same retest cascade, run by run.

``fixtures/parity/cryptoworld_retests.json`` holds what CryptoWorld's own retests did
(``scripts/record_parity.py`` ran them, logging every backtest they made):

* whole cascades of seven strategies of the strategies fixture on the daily candles, with
  its default costs (10 bps of commission and 5 of slippage): the Sharpe ratio of each
  history with noise and the sums of its prices, of each later start and of each neighbour,
  the trades, the returns of each bar and the regimes, and every summary and check;
* its parts on SYNTHETIC inputs: trades missed at random, profits by period, and regimes of
  closes with calm and turbulent stretches.

Every figure must match within the rounding CryptoWorld publishes it with. Where they differ,
the difference is one of the platforms' rules, and the test says which:

* **A position open at the end** is closed with its costs here before the last return
  (ADR-0049); CryptoWorld's last return leaves them out. Those runs are compared by whether
  they traded, not by their Sharpe ratio.
* **A retest that could not measure** (fewer than five trades) does not pass here: it is
  ``None``, where CryptoWorld passes it.
* **A ratio without dispersion** (a regime the strategy spent out of the market) is
  ``None`` here, where CryptoWorld publishes a zero.
* **The first volatility** waits for real returns here, where CryptoWorld counts a first
  return of zero, and the bars before it have no regime here, where CryptoWorld calls them
  normal. Fed the same closes with the first one repeated, the volatilities are the same.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import pytest

from investinglab.analytics.backtest import CostModel
from investinglab.analytics.search import StrategySpec
from investinglab.analytics.validation import (
    Regime,
    noise_amplitude,
    noisy_bars,
    regime_performance,
    skipped_trades,
    temporal_stability,
    volatility_regimes,
)
from investinglab.domain.backtest import _tradeable_bars
from investinglab.domain.retests import (
    Retest,
    noise_test,
    parameter_sensitivity,
    retest_cascade,
    starting_bar_test,
)
from support.worlds import bitcoin_daily

if TYPE_CHECKING:
    from investinglab.domain.retests import RetestCascade
    from investinglab.domain.series import PriceSeries

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "parity"
PARITY: dict[str, Any] = json.loads(
    (FIXTURES / "cryptoworld_retests.json").read_text(encoding="utf-8")
)
STRATEGIES: list[dict[str, Any]] = json.loads(
    (FIXTURES / "cryptoworld_strategies.json").read_text(encoding="utf-8")
)["strategies"]
CASCADES = PARITY["cascades"]
COSTS = CostModel(commission_bps=10.0, slippage_bps=5.0)
"""CryptoWorld's default costs, those its retests ran with."""
CHECKS = {
    "noise": Retest.NOISE,
    "starting_bar": Retest.STARTING_BAR,
    "skip_trades": Retest.SKIPPED_TRADES,
    "parameter_sensitivity": Retest.PARAMETER_SENSITIVITY,
    "temporal_stability": Retest.TEMPORAL_STABILITY,
}
REGIME_SETTINGS = {
    "vol_window": "window",
    "calm_quantile": "calm",
    "turbulent_quantile": "turbulent",
    "hysteresis": "hysteresis",
}
EXACT = 1e-9


def _rounded(found: float | None, recorded: float, decimals: int) -> bool:
    """Whether ``found`` is what CryptoWorld published, rounded to ``decimals``."""
    return found is not None and abs(found - recorded) <= 0.5 * 10.0**-decimals + 1e-12


def _rounded_twice(found: float | None, recorded: float, decimals: int) -> bool:
    """Whether ``found`` is a figure CryptoWorld computed from values it had already rounded."""
    return found is not None and abs(found - recorded) <= 10.0**-decimals + 1e-12


def _spec(cascade: dict[str, Any]) -> StrategySpec:
    return StrategySpec.from_dict(STRATEGIES[cascade["strategy"]]["spec"])


@cache
def _series() -> PriceSeries:
    return bitcoin_daily()


@cache
def _cascade(position: int) -> RetestCascade:
    spec = StrategySpec.from_dict(STRATEGIES[position]["spec"])
    return retest_cascade(_series(), spec, costs=COSTS)


def _runs(found: tuple[float | None, ...], calls: list[dict[str, Any]]) -> int:
    """Compare each run's Sharpe ratio with CryptoWorld's; return how many were compared."""
    assert len(found) == len(calls)
    compared = 0
    for sharpe, call in zip(found, calls, strict=True):
        if call["trades"] == 0:
            assert sharpe is None  # it never traded: no Sharpe ratio, not a zero
        elif call["end_of_data"]:
            assert sharpe is not None  # its last return pays the close here (ADR-0049)
        else:
            assert sharpe == pytest.approx(call["sharpe"], rel=EXACT, abs=EXACT)
            compared += 1
    return compared


# ── The SYNTHETIC parts ──────────────────────────────────────────────────


@pytest.mark.parametrize("case", PARITY["skipped"], ids=lambda c: f"{c['trades']}-trades")
def test_skipped_trades_are_cryptoworlds(case: dict[str, Any]) -> None:
    recorded = case["result"]
    settings = {"skip_pct": "skip", "n_runs": "runs", "seed": "seed"}

    found = skipped_trades(
        case["pnls"], **{name: case[key] for key, name in settings.items() if key in case}
    )

    if recorded["n_runs"] == 0:
        assert found is None
        return
    assert found is not None
    assert len(found.totals) == recorded["n_runs"]
    assert (found.trades, found.kept) == (recorded["trades_total"], recorded["trades_kept"])
    assert _rounded(found.total, recorded["full_pnl_pct"], 2)
    assert _rounded(found.median, recorded["pnl_median_pct"], 2)
    assert _rounded(found.p5, recorded["pnl_p5_pct"], 2)
    assert _rounded(found.profitable * 100, recorded["pct_runs_profitable"], 1)


@pytest.mark.parametrize("case", PARITY["stability"], ids=lambda c: f"{c['bars']}-bars")
def test_temporal_stability_is_cryptoworlds(case: dict[str, Any]) -> None:
    recorded = case["result"]

    found = temporal_stability(case["returns"], case.get("n_buckets", 10))

    if recorded["n_buckets"] == 0:
        assert found is None
        return
    assert found is not None
    assert len(found.profits) == recorded["n_buckets"]
    for profit, published in zip(found.profits, recorded["bucket_returns_pct"], strict=True):
        assert _rounded(profit * 100, published, 2)
    assert found.positive == recorded["positive_buckets"]
    assert _rounded(found.positive_share * 100, recorded["pct_buckets_positive"], 1)
    assert _rounded(found.concentration or 0.0, recorded["concentration"], 4)
    assert (found.best + 1, found.worst + 1) == (recorded["best_bucket"], recorded["worst_bucket"])
    assert found.stable is recorded["stable"]


@pytest.mark.parametrize("case", PARITY["regimes"], ids=lambda c: f"{c['bars']}-bars")
def test_volatility_regimes_are_cryptoworlds(case: dict[str, Any]) -> None:
    recorded = case["result"]
    settings = {name: case[key] for key, name in REGIME_SETTINGS.items() if key in case}
    closes = case["closes"]

    if recorded["n"] == 0:
        assert volatility_regimes(closes, **settings) is None
        return
    # CryptoWorld's first return is a zero it does not have: repeating the first close gives
    # it here as a real one, and every volatility then falls one bar later.
    found = volatility_regimes([closes[0], *closes], **settings)

    assert found is not None
    labels = found.labels[1:]
    warm_up = sum(1 for label in labels if label is None)
    assert all(label == "normal" for label in recorded["labels"][:warm_up])
    assert [str(label) for label in labels[warm_up:]] == recorded["labels"][warm_up:]
    assert _rounded(found.calm_below, recorded["thresholds"]["calm_below"], 6)
    assert _rounded(found.turbulent_above, recorded["thresholds"]["turbulent_above"], 6)
    counts = {str(regime): found.count(regime) for regime in Regime}
    counts["normal"] += warm_up  # CryptoWorld calls the warm-up normal
    assert counts == recorded["counts"]
    first = labels[warm_up]
    assert found.switches + (first is not Regime.NORMAL) == recorded["switches"]
    assert str(found.current) == recorded["current"]


def test_the_synthetic_cases_reach_every_branch() -> None:
    skipped = [case["result"] for case in PARITY["skipped"]]
    stability = [case["result"] for case in PARITY["stability"]]
    regimes = [case["result"] for case in PARITY["regimes"]]

    assert any(r["n_runs"] == 0 for r in skipped)
    assert any(r.get("pct_runs_profitable", 100) < 60 for r in skipped)
    assert any(r["n_buckets"] == 0 for r in stability)
    assert {r.get("stable") for r in stability} >= {True, False}
    assert any(r["n"] == 0 for r in regimes)
    assert all(set(r["counts"]) == {"calm", "normal", "turbulent"} for r in regimes if r["n"])


# ── Whole cascades on the daily candles ─────────────────────────────────


@pytest.mark.parametrize("cascade", CASCADES, ids=lambda c: f"strategy-{c['strategy']}")
def test_the_noise_test_is_cryptoworlds(cascade: dict[str, Any]) -> None:
    recorded, calls = cascade["noise"], cascade["noise_calls"]
    series = _series()
    prices = _tradeable_bars(series)
    amplitude = noise_amplitude(prices["high"], prices["low"], prices["close"])
    assert amplitude is not None
    rng = np.random.default_rng(42)
    for call in calls[1:]:  # the first is the history as it happened
        noisy = noisy_bars(prices, amplitude, rng)
        sums = [float(noisy[name].sum()) for name in ("open", "high", "low", "close")]
        assert sums == pytest.approx(call["sums"], rel=1e-12)

    found = noise_test(series, _spec(cascade), costs=COSTS)

    assert found is not None
    assert found.observed == pytest.approx(calls[0]["sharpe"], rel=EXACT)
    assert _rounded(found.observed, recorded["base_sharpe"], 3)
    _runs(found.sharpes, calls[1:])
    assert _rounded(found.positive * 100, recorded["pct_runs_positive"], 1)


@pytest.mark.parametrize("cascade", CASCADES, ids=lambda c: f"strategy-{c['strategy']}")
def test_the_starting_bar_test_is_cryptoworlds(cascade: dict[str, Any]) -> None:
    recorded, calls = cascade["starting_bar"], cascade["starting_calls"]

    found = starting_bar_test(_series(), _spec(cascade), costs=COSTS)

    assert found is not None
    assert list(found.offsets) == [r["offset"] for r in recorded["results"]]
    assert [len(_series().bars) - offset for offset in found.offsets] == [
        call["bars"] for call in calls
    ]
    _runs(found.sharpes, calls)
    for sharpe, published in zip(found.sharpes, recorded["results"], strict=True):
        assert _rounded(sharpe, published["sharpe"], 3)
    assert _rounded(found.positive * 100, recorded["pct_offsets_positive"], 1)
    # CryptoWorld summarises the ratios it has already rounded to three decimals
    assert _rounded_twice(found.mean, recorded["sharpe_mean"], 3)
    assert _rounded(found.worst, recorded["sharpe_min"], 3)


@pytest.mark.parametrize("cascade", CASCADES, ids=lambda c: f"strategy-{c['strategy']}")
def test_the_parameter_sensitivity_is_cryptoworlds(cascade: dict[str, Any]) -> None:
    recorded, calls = cascade["parameter_sensitivity"], cascade["sensitivity_calls"]

    found = parameter_sensitivity(_series(), _spec(cascade), costs=COSTS)

    assert found is not None
    assert found.rejected == 0
    assert len(found.sharpes) == recorded["n_neighbors"]
    assert found.observed == pytest.approx(calls[0]["sharpe"], rel=EXACT)
    _runs(found.sharpes, calls[1:])
    assert _rounded(found.positive * 100, recorded["pct_neighbors_positive"], 1)


@pytest.mark.parametrize("cascade", CASCADES, ids=lambda c: f"strategy-{c['strategy']}")
def test_the_summaries_of_cryptoworlds_runs_are_cryptoworlds(cascade: dict[str, Any]) -> None:
    from investinglab.domain.retests import (  # noqa: PLC0415 - the summaries alone
        NoiseTest,
        ParameterSensitivity,
        StartingBarTest,
    )

    def sharpes(calls: list[dict[str, Any]]) -> tuple[float, ...]:
        return tuple(call["sharpe"] for call in calls)

    noise = NoiseTest(
        observed=cascade["noise_calls"][0]["sharpe"],
        sharpes=sharpes(cascade["noise_calls"][1:]),
        amplitude=1.0,
    )
    starting = StartingBarTest(
        offsets=tuple(r["offset"] for r in cascade["starting_bar"]["results"]),
        sharpes=sharpes(cascade["starting_calls"]),
    )
    sensitivity = ParameterSensitivity(
        observed=cascade["sensitivity_calls"][0]["sharpe"],
        sharpes=sharpes(cascade["sensitivity_calls"][1:]),
    )

    recorded = cascade["noise"]
    assert _rounded(noise.mean, recorded["noisy_sharpe_mean"], 3)
    assert _rounded(noise.median, recorded["noisy_sharpe_median"], 3)
    assert _rounded(noise.p5, recorded["noisy_sharpe_p5"], 3)
    assert _rounded((noise.degradation or 0.0) * 100, recorded["degradation_pct"], 1)
    assert noise.passed() is cascade["checks"]["noise"]
    recorded = cascade["starting_bar"]
    assert _rounded_twice(starting.deviation, recorded["sharpe_std"], 3)
    assert starting.passed() is cascade["checks"]["starting_bar"]
    recorded = cascade["parameter_sensitivity"]
    assert _rounded(sensitivity.mean, recorded["neighbor_sharpe_mean"], 3)
    assert _rounded(sensitivity.deviation, recorded["neighbor_sharpe_std"], 3)
    assert _rounded(sensitivity.p5, recorded["neighbor_sharpe_p5"], 3)
    assert _rounded((sensitivity.degradation or 0.0) * 100, recorded["median_degradation_pct"], 1)
    assert sensitivity.passed() is cascade["checks"]["parameter_sensitivity"]


@pytest.mark.parametrize("cascade", CASCADES, ids=lambda c: f"strategy-{c['strategy']}")
def test_its_trades_returns_and_regimes_are_cryptoworlds(cascade: dict[str, Any]) -> None:
    pnls, returns = cascade["pnls"], cascade["bar_returns"]

    skipped = skipped_trades(pnls)
    stability = temporal_stability(returns)
    by_regime = regime_performance(returns, cascade["labels"])

    recorded = cascade["skip_trades"]
    if recorded["n_runs"] == 0:
        assert skipped is None
    else:
        assert skipped is not None
        assert _rounded(skipped.median, recorded["pnl_median_pct"], 2)
        assert _rounded(skipped.profitable * 100, recorded["pct_runs_profitable"], 1)
    recorded = cascade["temporal_stability"]
    assert stability is not None
    assert _rounded(stability.concentration or 0.0, recorded["concentration"], 4)
    assert stability.stable is recorded["stable"]
    assert by_regime is not None
    for found in by_regime:
        published = cascade["by_regime"][str(found.regime)]
        assert found.bars == published["bars"]
        assert _rounded(found.share * 100, published["share_pct"], 1)
        assert _rounded(found.mean, published["mean_return"], 6)
        assert _rounded(found.total and found.total * 100, published["total_return_pct"], 2)
        if found.sharpe is None:  # no dispersion (it was out of the market): no ratio, not a 0
            assert published["sharpe_per_period"] == 0.0
        else:
            assert _rounded(found.sharpe, published["sharpe_per_period"], 4)


@pytest.mark.parametrize("cascade", CASCADES, ids=lambda c: f"strategy-{c['strategy']}")
def test_the_cascade_checks_what_cryptoworld_checks(cascade: dict[str, Any]) -> None:
    found = _cascade(cascade["strategy"])

    assert found.backtest.returns.to_numpy() == pytest.approx(
        cascade["bar_returns"], rel=EXACT, abs=EXACT
    )
    assert [round(t.return_ * 100, 2) for t in found.backtest.trades if t.side > 0] == [
        pnl
        for pnl, t in zip(cascade["pnls"], found.backtest.trades, strict=True)
        if t.side > 0  # a short's pnl_pct leaves its opening commission out (ADR-0049)
    ]
    for name, passed in cascade["checks"].items():
        retest = CHECKS[name]
        if retest is Retest.SKIPPED_TRADES and cascade["skip_trades"]["n_runs"] == 0:
            assert found.checks[retest] is None  # too few trades: not measured, not passed
        else:
            assert found.checks[retest] is passed
    expected = False if not cascade["survived"] else (None if found.unmeasured else True)
    assert found.survived is expected


def test_most_runs_are_compared_one_by_one() -> None:
    compared = total = 0
    for cascade in CASCADES:
        noise = noise_test(_series(), _spec(cascade), costs=COSTS)
        assert noise is not None
        compared += _runs(noise.sharpes, cascade["noise_calls"][1:])
        total += len(noise.sharpes)

    assert compared >= total * 0.75
    assert any(call["end_of_data"] for c in CASCADES for call in c["noise_calls"])
    assert {c["survived"] for c in CASCADES} == {True, False}
