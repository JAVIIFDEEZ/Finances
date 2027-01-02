"""Bias detectors and the robustness verdict on SYNTHETIC inputs (ADR-0054)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from investinglab.analytics.validation import (
    CRYPTOWORLD,
    DEFAULT_POLICY,
    Component,
    Diagnostics,
    Finding,
    NearMiss,
    Obstacle,
    RobustnessVerdict,
    Verdict,
    VerdictPolicy,
    WalkForwardEfficiency,
    detect_lookahead,
    near_miss,
    recursive_drift,
)
from investinglab.analytics.validation import robustness_verdict as _verdict


def robustness_verdict(**diagnostics: object) -> RobustnessVerdict:
    """The verdict with CryptoWorld's weights and thresholds, whose arithmetic is checked."""
    return _verdict(**diagnostics, policy=CRYPTOWORLD)  # type: ignore[arg-type]


CLOSE = pd.Series(100.0 * np.cumprod(1 + np.random.default_rng(3).normal(0, 0.02, 200)))


def _causal(close: pd.Series) -> np.ndarray:
    return (close > close.rolling(5).mean()).to_numpy(dtype=float)


def _leaky(close: pd.Series) -> np.ndarray:
    return (close.shift(-1) > close).to_numpy(dtype=float)


def test_a_causal_signal_never_changes_once_later_bars_exist() -> None:
    found = detect_lookahead(lambda end: _causal(CLOSE.iloc[:end]), _causal(CLOSE))

    assert (found.checked, found.leaks, found.leaky, found.leak_ratio) == (40, (), False, 0.0)


def test_a_signal_that_reads_the_next_bar_leaks() -> None:
    found = detect_lookahead(lambda end: _leaky(CLOSE.iloc[:end]), _leaky(CLOSE), sample=200)

    assert found.checked == 180  # every position after the warm-up
    assert found.leaky
    assert found.leak_ratio == pytest.approx(len(found.leaks) / 180)
    assert all(_leaky(CLOSE)[i] == 1.0 for i in found.leaks)  # it was rising the next day


def test_a_history_too_short_to_check_clears_nothing() -> None:
    found = detect_lookahead(lambda end: _leaky(CLOSE.iloc[:end]), _leaky(CLOSE.iloc[:10]))

    assert (found.checked, found.leaky, found.leak_ratio) == (0, None, None)


def test_a_truncated_signal_that_falls_short_is_not_compared() -> None:
    found = detect_lookahead(lambda end: np.zeros(end - 1), np.zeros(50), warmup=10)

    assert (found.checked, found.leaky) == (0, None)


def test_a_window_average_never_drifts_and_a_short_recursive_one_does() -> None:
    def sma(offset: int) -> np.ndarray:
        return CLOSE.iloc[offset:].rolling(10).mean().to_numpy()

    def ema(offset: int) -> np.ndarray:
        return CLOSE.iloc[offset:].ewm(alpha=1 / 30, adjust=False).mean().to_numpy()

    window = recursive_drift(sma, sma(0))
    recursive = recursive_drift(ema, ema(0), warmup=3)

    assert window.max_drift == pytest.approx(0.0, abs=1e-12)  # only rounding
    assert window.unstable is False
    assert [o for o, _ in window.by_offset] == [30, 60, 90]
    assert recursive.max_drift is not None
    assert recursive.max_drift > 0.05
    assert recursive.unstable


def test_a_drift_near_zero_is_measured_against_the_level() -> None:
    centred = np.sin(np.arange(200) / 5.0)
    nudged = centred + 0.01

    def later(offset: int) -> np.ndarray:
        return nudged[offset:]

    by_value = recursive_drift(later, centred)
    by_level = recursive_drift(later, centred, relative_to="level")

    assert by_value.max_drift is not None
    assert by_value.max_drift > 0.05  # 0.01 next to a crossing of zero
    assert by_level.max_drift == pytest.approx(0.01 / np.abs(centred[60:100]).mean(), rel=0.2)
    assert not by_level.unstable


def test_a_history_too_short_for_any_start_says_nothing() -> None:
    found = recursive_drift(lambda o: np.zeros(50 - o), np.zeros(50))

    assert (found.by_offset, found.max_drift, found.unstable) == ((), None, None)
    nothing_known = recursive_drift(lambda o: np.full(200 - o, np.nan), np.full(200, np.nan))
    assert nothing_known.by_offset == ()


def test_every_control_passed_is_robust() -> None:
    found = robustness_verdict(
        pbo=0.1,
        dsr=0.95,
        walk_forward=[WalkForwardEfficiency(0.9, 1.2)],
        profit_share=0.9,
        p_value=0.01,
        leaky=False,
        unstable=False,
    )

    assert found.verdict is Verdict.ROBUST
    assert found.score == 91  # 0.3 x 0.9 + 0.2 x 0.95 + 0.2 x 0.9 + 0.1 x 0.9 + 0.2 x 0.9
    assert found.weaknesses == ()
    assert found.strengths == (
        Finding.LOW_PBO,
        Finding.SOLID_DSR,
        Finding.CONSISTENT_WALK_FORWARD,
        Finding.SIGNIFICANT,
    )
    assert set(found.components) == set(CRYPTOWORLD.weights)


def test_a_high_pbo_caps_the_score_whatever_the_rest_says() -> None:
    capped = robustness_verdict(pbo=0.6, dsr=1.0, p_value=0.0, profit_share=1.0)
    overfit = robustness_verdict(pbo=0.75, dsr=1.0, p_value=0.0, profit_share=1.0)

    assert (capped.score, capped.verdict) == (64, Verdict.FRAGILE)
    assert (overfit.score, overfit.verdict) == (44, Verdict.OVERFIT)
    assert overfit.weaknesses == (Finding.HIGH_PBO,)


def test_lookahead_makes_it_overfit_and_instability_costs_a_tenth() -> None:
    leaky = robustness_verdict(pbo=0.1, dsr=0.95, p_value=0.01, leaky=True)
    unstable = robustness_verdict(dsr=0.8, unstable=True)

    assert (leaky.score, leaky.verdict) == (15, Verdict.OVERFIT)
    assert leaky.weaknesses[0] is Finding.LOOKAHEAD
    assert unstable.score == 72  # 80 less a tenth
    assert unstable.weaknesses == (Finding.RECURSIVE_INSTABILITY,)


def test_what_was_not_measured_does_not_weigh() -> None:
    nothing = robustness_verdict()
    one = robustness_verdict(dsr=0.6)

    assert (nothing.score, nothing.verdict, dict(nothing.components)) == (0, Verdict.OVERFIT, {})
    assert (one.score, one.verdict) == (60, Verdict.FRAGILE)
    assert dict(one.components) == {Component.DSR: 0.6}
    assert one.weaknesses == one.strengths == ()


def test_a_walk_forward_that_loses_out_of_sample_scores_nothing() -> None:
    losing = WalkForwardEfficiency(efficiency=0.9, out_of_sample_sharpe=-0.3)
    found = robustness_verdict(walk_forward=[losing, WalkForwardEfficiency(1.4, 0.5)])

    assert losing.score == 0.0
    assert found.components[Component.WALK_FORWARD] == pytest.approx(0.5)
    assert found.weaknesses == ()  # half: neither weak nor consistent


def test_a_permutation_adds_nothing_from_its_alpha_and_bootstrap_counts_profit() -> None:
    found = robustness_verdict(p_value=0.12, profit_share=0.4)

    assert found.components[Component.PERMUTATION] == 0.0
    assert found.components[Component.BOOTSTRAP] == pytest.approx(0.4)
    assert found.weaknesses == (Finding.NOT_SIGNIFICANT, Finding.UNLIKELY_PROFIT)


def test_the_diagnostics_give_the_verdict_again_with_any_policy() -> None:
    measured = Diagnostics(
        pbo=0.2,
        dsr=0.8,
        walk_forward=(WalkForwardEfficiency(0.7, 0.9),),
        profit_share=0.7,
        p_value=0.03,
        leaky=False,
        unstable=False,
    )
    strict = VerdictPolicy(
        name="strict",
        weights=dict.fromkeys(Component, 0.2),
        robust_from=95,
        fragile_from=60,
        cap_not_robust=94,
        cap_overfit=59,
    )

    assert measured.verdict(CRYPTOWORLD) == robustness_verdict(
        pbo=0.2,
        dsr=0.8,
        walk_forward=[WalkForwardEfficiency(0.7, 0.9)],
        profit_share=0.7,
        p_value=0.03,
        leaky=False,
        unstable=False,
    )
    assert measured.verdict(strict).verdict is Verdict.FRAGILE
    assert measured.verdict(strict).strengths == measured.verdict(CRYPTOWORLD).strengths
    assert measured.verdict() == _verdict(
        pbo=0.2,
        dsr=0.8,
        walk_forward=[WalkForwardEfficiency(0.7, 0.9)],
        profit_share=0.7,
        p_value=0.03,
        leaky=False,
        unstable=False,
        policy=DEFAULT_POLICY,
    )


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"weights": {Component.PBO: 1.0}}, "every control"),
        ({"weights": dict.fromkeys(Component, 0.3)}, "add up to one"),
        ({"robust_from": 40}, "fragile_from < robust_from"),
        ({"cap_not_robust": 70}, "below the verdicts they deny"),
        ({"cap_overfit": 45}, "below the verdicts they deny"),
    ],
)
def test_a_policy_that_cannot_be_read_is_refused(changes: dict[str, object], message: str) -> None:
    fields: dict[str, object] = {
        "name": "cryptoworld",
        "weights": dict(CRYPTOWORLD.weights),
        "robust_from": 70,
        "fragile_from": 45,
        **changes,
    }

    with pytest.raises(ValueError, match=message):
        VerdictPolicy(**fields)  # type: ignore[arg-type]


# --- near misses (ADR-0078) ---------------------------------------------------------------


def test_a_score_short_of_robust_is_a_near_miss_by_its_points() -> None:
    # Calibrated: all the weight on the permutation; p = 0.03 scores 70 of the 76 it needs.
    found = near_miss(Diagnostics(p_value=0.03, pbo=0.2))

    assert found == NearMiss(Obstacle.SCORE, observed=70.0, required=76.0)
    assert found.gap == 6.0
    assert found.gap_ratio == pytest.approx(6 / 76)


def test_a_robust_strategy_is_no_near_miss() -> None:
    assert near_miss(Diagnostics(p_value=0.01, pbo=0.2)) is None


def test_a_pbo_that_caps_a_robust_score_is_its_only_obstacle() -> None:
    found = near_miss(Diagnostics(p_value=0.01, pbo=0.6))

    assert found is not None
    assert (found.obstacle, found.observed, found.required) == (Obstacle.OVERFITTING, 0.6, 0.5)
    assert found.gap == pytest.approx(0.1)
    assert found.gap_ratio == pytest.approx(0.2)


def test_instability_that_alone_takes_it_below_robust_has_no_scale() -> None:
    # p = 0.02 scores 80; instability leaves 72, short of 76. At p = 0.01 it leaves 81.
    found = near_miss(Diagnostics(p_value=0.02, unstable=True))

    assert found == NearMiss(Obstacle.INSTABILITY)
    assert found.gap is None
    assert found.gap_ratio is None
    assert near_miss(Diagnostics(p_value=0.01, unstable=True)) is None


@pytest.mark.parametrize(
    "diagnostics",
    [
        pytest.param(Diagnostics(p_value=0.03, pbo=0.6), id="score-and-pbo"),
        pytest.param(Diagnostics(p_value=0.03, unstable=True), id="score-and-instability"),
        pytest.param(Diagnostics(p_value=0.02, pbo=0.6, unstable=True), id="pbo-and-instability"),
    ],
)
def test_two_obstacles_leave_no_single_cause(diagnostics: Diagnostics) -> None:
    assert near_miss(diagnostics) is None


def test_look_ahead_disqualifies_rather_than_falling_short() -> None:
    assert near_miss(Diagnostics(p_value=0.03, leaky=True)) is None


def test_nothing_measured_that_weighs_falls_short_by_no_amount() -> None:
    # Calibrated weighs the permutation only: without it, the PBO alone sets no margin.
    assert near_miss(Diagnostics(pbo=0.2, dsr=0.9)) is None


def test_the_near_miss_follows_the_policy_the_verdict_was_given_with() -> None:
    diagnostics = Diagnostics(pbo=0.2, dsr=0.6, p_value=0.05, profit_share=0.7)
    given = diagnostics.verdict(CRYPTOWORLD)

    found = diagnostics.near_miss(CRYPTOWORLD)

    assert given.verdict is not Verdict.ROBUST
    assert found == NearMiss(Obstacle.SCORE, observed=float(given.score), required=70.0)
    assert diagnostics.near_miss() == near_miss(diagnostics, DEFAULT_POLICY)
